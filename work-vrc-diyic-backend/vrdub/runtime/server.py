# -*- coding: utf-8 -*-
"""后端 HTTP 服务：只提供 JSON API 和 SSE 实时事件，不托管网页。

这个文件相当于“后端对外的服务窗口”。它不处理语音、翻译、界面，只负责：

1. 接收前端发来的 HTTP 请求，按路径转给 `App` 对象里的 `api_*` 方法；
2. 用 Server-Sent Events（SSE）把后端事件持续推给浏览器；
3. 给浮窗截图、OCR 裁剪图提供只读文件下载；
4. 管理端口、线程、断连和退出。

为什么使用 Python 标准库的 `http.server`：
- 项目不想为了一个本机 API 再引入 `Flask`、`FastAPI` 这类框架；
- 所有访问都来自 `127.0.0.1`，没有公网、复杂鉴权、静态文件托管需求；
- `ThreadingHTTPServer` 每个请求开一个线程，足够支撑本机控制台和几条 SSE。

重要概念：
- `self.path` 是浏览器请求的原始路径，可能带 `?query`，所以先 `split("?")[0]`；
- `Content-Length` 是请求体字节数，`_body()` 只读这么多，避免粘包/阻塞；
- SSE 不是一次性响应，而是保持连接不断写 `data: ...\\n\\n`；
- HTTP/1.1 下若响应没有 `Content-Length`，就必须用 `Transfer-Encoding: chunked`
  明确分块，否则浏览器会认为响应非法并不断重连。

给不熟悉 Python 的读者的阅读路线：

1. 先看文件末尾的 `Server.start()` 和 `Server.stop()`：它们只负责“监听端口”和“关服务”；
2. 再看 `H.do_GET()` 和 `H.do_POST()`：它们只是长长的 `if path == ...` 路由表，
   每个分支实际只做两件事——从 `App` 拿数据，或者把请求体交给 `App.api_*`；
3. 然后看 `_json()`、`_raw()`、`_body()`：分别负责“发 JSON”“发二进制”“收 JSON”；
4. 最后看 `_sse()`、`_chunk()`、`_ev()`：它们维持一条不会结束的 HTTP 连接。

一次 `POST /api/mic` 的完整调用链（其他接口同理）：

```text
浏览器 fetch("/api/mic", {body: {"on": true}})
  → H.do_POST()
  → self._body() 解析 JSON
  → self.app.api_mic(body)
  → App.set_mic(True)
  → 写配置 + 更新总线 + 通知 HUD + 广播 st 事件
  → H._json(...) 把结果写回浏览器
```

阅读时可以只盯住这条链：`H.do_*` 永远只做“解析参数 → 调 App → 发响应”，
真正的业务都在 `App.api_*` 和更下层的 `pipeline/`、`asr/`、`tts/`、`vision/` 里。

本文件反复出现的 Python 写法：

- `class H(BaseHTTPRequestHandler):`：定义一个类，并继承 Python 标准库的请求处理器；
- `self`：指向“当前这次请求”的处理器对象，和 Java/C++ 的 `this` 类似；
- `def do_GET(self):`：父类规定的方法名；只要覆盖它，服务器收到 GET 就会调用这里；
- `self.path`、`self.headers`、`self.wfile`：分别代表请求路径、请求头、写响应用的字节流；
- `json.dumps(...).encode("utf-8")`：先把 Python 对象变成字符串，再变成 UTF-8 字节；
- `with open(路径, "rb") as fh:`：打开文件，缩进块结束后自动关闭，不用手写 `close()`；
- `try/except Exception:`：捕获异常，防止一个坏请求把整个服务线程打挂；
- `threading.Thread(..., daemon=True)`：后台线程；主进程退出时不必等它；
- `bytes` 前面的 `b"..."`：字节串，不是普通文本；网络发送必须用字节。
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from vrdub.core import util
from vrdub.core import version

# 端口默认 8899；VRDUB_PORT 可覆盖——冒烟测试/多开时用它避开正在跑的那一份。
PORT = int(os.environ.get("VRDUB_PORT") or 8899)
from vrdub.core import paths as _paths

OUT = _paths.OUT


class H(BaseHTTPRequestHandler):
    """单个 HTTP 请求的处理类；每个请求由 `ThreadingHTTPServer` 新建/复用一个实例。

    `app` 是类属性，由 `Server.start()` 统一注入，指向唯一的 `App` 实例。
    这样 handler 不需要自己创建业务对象，也不会在每次请求时重复初始化。
    """

    # `App` 实例由 Server.start() 在启动 HTTP 服务前赋值；所有请求共享同一个后端。
    app = None
    # 使用 HTTP/1.1 才能支持 Keep-Alive 和 SSE 长连接；HTTP/1.0 会频繁断开。
    protocol_version = "HTTP/1.1"
    server_version = "vrdub/1.0"

    # ---------------------------------------------------------------- 基础
    def log_message(self, fmt, *a):          # 静音：访问日志进控制台没意义
        """覆盖父类默认访问日志，避免每个请求都往 stderr 打一行。"""
        pass

    def handle_one_request(self):
        """执行一次请求；把“客户端主动断开”从异常降级为正常关闭。

        浏览器刷新、关闭标签、SSE 重连、命令行超时都会让 socket 报
        `ConnectionResetError`、`BrokenPipeError` 等。这些不是后端故障，
        不应打印 traceback 吓到使用者，只需要标记连接关闭。
        """
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            self.close_connection = True

    def _json(self, obj, code=200):
        """把 Python 对象序列化成 UTF-8 JSON，并写入完整 HTTP 响应。

        这里显式设置 `Content-Length`，因为 JSON 是一次性响应；
        设置 `Cache-Control: no-store`，避免浏览器缓存实时状态。
        """
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _raw(self, body: bytes, ctype="text/plain; charset=utf-8", code=200, cache=False):
        """发送原始字节（截图、OCR 裁剪图、纯文本等），不经过 JSON 编码。"""
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if not cache:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        """读取并解析请求体 JSON；没有请求体或 JSON 非法时返回空字典。

        返回 `{}` 而不是抛异常，是为了让所有 `api_*` 方法都能用统一方式
        处理“可选参数”，坏请求也不会把整个连接线程打挂。
        """
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        raw = self.rfile.read(n)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    # ---------------------------------------------------------------- GET
    def do_GET(self):
        """处理所有只读请求：状态查询、设备列表、健康检查、SSE、截图。

        GET 的约定是“不改变后端状态”（健康检查、事件流除外），
        真正的配置修改、按钮操作都走 `do_POST()`。
        """
        path = self.path.split("?")[0]
        try:
            # ---- 状态/设备/指标/健康检查 ----
            if path == "/api/state":
                # 首屏快照：前端一次拿到配置、设备、指标、窗口、日志、ASR 状态。
                return self._json(self.app.state())
            if path == "/api/devices":
                # 单独的设备列表；state 里也有，但设备面板可以只刷新这一项。
                return self._json({"ok": True, "devices": self.app.devices()})
            if path == "/api/metrics":
                # 三条链的延迟汇总 + 最近 50 条字幕，供“数据概览”页使用。
                return self.app.api_metrics(self._json)
            if path == "/api/health":
                # 健康检查：启动器/浏览器用它判断“后端还活着吗”。
                h = {"ok": True, "ts": time.time(), "sse": int(getattr(self.app, "sse_n", 0)),
                     "ver": version.short(), "ver_full": version.full(), "pid": os.getpid()}
                try:
                    j = self.app.asr.ja
                    h["asr"] = {"refine": str(self.app.cfg.get("asr_refine", "auto")),
                                "ja": (j.stat() if j is not None else {"device": "-"})}
                except Exception:                     # noqa: BLE001
                    pass
                return self._json(h)
            if path == "/api/env":
                # 只返回密钥是否存在、后 6 位、端点；绝不回显完整 Key。
                return self._json(self.app.api_env({}))
            if path == "/api/voice_clone":
                # 克隆任务的进度轮询；真正耗时的工作在后台线程里。
                return self._json(self.app.api_voice_job({}))
            if path == "/api/tts_local":
                # 本地 TTS 的自检状态；POST 才做装载/试听。
                return self._json(self.app.api_tts_local({}))
            if path == "/api/spk":
                # 分人名单；POST 才改名/忘记/重置。
                return self._json(self.app.api_spk({}))
            if path == "/api/win":
                # 悬浮球/说话人小窗口的开关和 PID。
                return self._json(self.app.api_win({}))
            if path == "/api/stacks":
                # 排障接口：把所有线程的调用栈写到 logs/stacks.txt。
                return self._json(self.app.api_stacks({}))
            # ---- SSE：浏览器 EventSource 长连接，不能按普通 JSON 返回 ----
            if path == "/api/events":
                # 注意：这里没有 return 普通 JSON，连接会一直保持到客户端断开。
                return self._sse()
            # ---- 只读图片：最近一次 OCR 裁剪图、浮窗自截图 ----
            if path.startswith("/api/ocr/crop") and self.app.last_crop:
                # OCR 框选后的裁剪图；路径来自 App.last_crop，不接受任意文件路径。
                fp = self.app.last_crop
                if os.path.exists(fp):
                    with open(fp, "rb") as fh:
                        return self._raw(fh.read(), "image/png")
            if path.startswith("/shot/"):                 # 浮窗自截图
                # 只允许读 OUT 目录下的截图，文件名来自 HUD 自己上报的 /shot/xxx。
                fp = os.path.join(OUT, path[len("/shot/"):])
                if os.path.exists(fp):
                    with open(fp, "rb") as fh:
                        return self._raw(fh.read(), "image/png")
            return self._json({"ok": False, "err": "not found"}, 404)
        except Exception as e:                        # noqa: BLE001
            util.log(f"GET {path} 出错：{e!r}", "err", "srv")
            try:
                return self._json({"ok": False, "err": repr(e)}, 500)
            except Exception:
                pass

    # ---------------------------------------------------------------- POST
    def do_POST(self):
        """处理所有写操作：改配置、开关链路、测试 TTS、注入文本、退出等。

        每个分支只做“解析参数 + 调 App 方法 + 返回 JSON”，
        业务细节放在 `App` 里，server 层保持薄。
        """
        path = self.path.split("?")[0]
        body = self._body()
        try:
            if path == "/api/cfg":
                # 改配置的总入口；App.api_cfg 负责过滤非法键、落盘、热更新。
                return self._json(self.app.api_cfg(body))
            if path == "/api/env":
                # 写密钥到本机 .env.local，并立刻用一次最小请求验活。
                return self._json(self.app.api_env(body))
            if path == "/api/tts_test":
                # 云端 TTS 试听：合成完默认从监听设备播放，不写配置文件。
                return self._json(self.app.api_tts_test(body))
            if path == "/api/tts_local":
                # 本地 TTS 的 set / server_start / server_stop / preview 四个动作。
                return self._json(self.app.api_tts_local(body))
            if path == "/api/voice_sample":
                # 录一段克隆样本，或重放上一次样本。
                return self._json(self.app.api_voice_sample(body))
            if path == "/api/voice_clone":
                # 启动克隆任务；立即返回 job，不等云端部署完成。
                return self._json(self.app.api_voice_clone(body))
            if path == "/api/voice_use":
                # 切换当前音色；只接受列表里存在的 id。
                return self._json(self.app.api_voice_use(body))
            if path == "/api/voice_del":
                # 删除自定义音色；云端删除失败也不阻止本地移除。
                return self._json(self.app.api_voice_del(body))
            if path == "/api/dk_preview":
                # 弹幕/浮窗的假数据试放；不合成、不出声、不花钱。
                return self._json(self.app.api_dk_preview(body))
            if path == "/api/spk":
                # 分人名单的写操作：改名、忘记某编号、整体重置。
                return self._json(self.app.api_spk(body))
            if path == "/api/inject":
                # 闭环自测：从文字直接走“翻译→合成→播放”，跳过 ASR。
                return self._json(self.app.api_inject(body))
            if path == "/api/text_send":
                # 悬浮球手打一句话：可按勾选决定是否合成、是否发 VRChat 聊天框。
                return self._json(self.app.api_text_send(body))
            if path == "/api/win":
                # 起停悬浮球/说话人窗口；具体由 App.ui_start/ui_stop 执行。
                return self._json(self.app.api_win(body))
            if path == "/api/mic":
                # 开麦/闭麦；body 不带 on 时表示“切换当前状态”。
                return self._json(self.app.api_mic(body))
            if path == "/api/chains":
                # 五个链总闸：out_on、in_on、ocr_on、asr_on、mt_on。
                return self._json(self.app.api_chains(body))
            if path == "/api/ocr/region":
                # 保存 OCR 框选区域，并立即截一张裁剪图给前端预览。
                return self._json(self.app.api_ocr_region(body))
            if path == "/api/ocr/test":
                # C 链完整自检：抓屏→识别→翻译，返回耗时和样例。
                return self._json(self.app.api_ocr_test(body))
            if path == "/api/ocr/once":
                # 单帧识别；快捷键 F6 和控制台按钮都走这里。
                return self._json(self.app.api_ocr_once(body))
            if path == "/api/region/pick":
                # 拉起全屏选区器，用户拖框并确认后写回 ocr_region。
                return self._json(self.app.api_region_pick(body))
            if path == "/api/clear":
                # 只清空事件总线里的字幕历史，不停链路。
                self.app.bus.clear()
                return self._json({"ok": True})
            if path == "/api/clientlog":
                # 浏览器出问题时报一句到后端日志里：网页「一直重连」这类故障，
                # 光看服务端只能看到连接开合，看不到浏览器给的真实原因（ERR_*）。
                msg = str((body or {}).get("msg") or "")[:300]
                extra = str((body or {}).get("extra") or "")[:400]
                util.log(f"[web] {msg} {extra}", "warn", "web")
                return self._json({"ok": True})
            if path == "/api/hud":
                # 浮窗参数和截图；参数最终仍走 App.api_cfg 的同一套热更新。
                return self._json(self.app.api_hud(body))
            if path == "/api/quit":
                # 退出不能在请求线程里同步做：先返回响应，再让后台线程收尾，
                # 否则浏览器可能看到连接被提前掐断而不是 {"ok": true}。
                threading.Thread(target=self.app.quit, daemon=True).start()
                return self._json({"ok": True})
            return self._json({"ok": False, "err": "not found"}, 404)
        except Exception as e:                        # noqa: BLE001
            util.log(f"POST {path} 出错：{e!r}", "err", "srv")
            return self._json({"ok": False, "err": repr(e)}, 500)

    # ---------------------------------------------------------------- SSE
    def _chunk(self, data: bytes):
        """发送一个 HTTP/1.1 chunk（分块）。

        **必须**这么发：只写裸 body 又不给 Content-Length，
        浏览器认为 1.1 响应缺少定界（Keep-Alive 又不是 close），直接判非法 →
        EventSource 报错 → 每 2 s 重连一次，页面就永远停在「重连中…」。
        实测：python 客户端照样能读（它读到关闭为止），所以这个问题只在浏览器里现形。
        """
        self.wfile.write(b"%x\r\n" % len(data) + data + b"\r\n")
        self.wfile.flush()

    def _sse(self):
        """建立一条 SSE 长连接，持续推送事件直到客户端断开或后端停止。

        SSE 线程模型：
        - `bus.sub()` 为当前连接注册一个有界队列，返回订阅号 `sid`；
        - 循环从队列取事件；取不到就等 0.1 秒，顺便发音量电平和心跳；
        - 客户端断开时 `wfile.write` 抛异常，进入 `finally` 注销订阅；
        - 每条连接独立线程、独立队列，慢客户端不会堵住其他连接。
        """
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        # 订阅事件总线；q 是只属于当前连接的队列，容量由 bus 控制。
        sid, q = self.app.bus.sub()
        # 事件通道开合都记一笔：网页「一直重连」时，看日志就知道是客户端在抽风
        # 还是服务端在关连接（一次打开一条，正常应该长时间不出现「关闭」）。
        self.app.sse_n = int(getattr(self.app, "sse_n", 0)) + 1
        ua = (self.headers.get("User-Agent") or "")[:40]
        util.log(f"事件通道打开（现 {self.app.sse_n} 条，端口 {self.client_address[1]}，"
                 f"{self.headers.get('Host') or '-'} {self.path}，{ua}）",
                 "info", "srv")
        last_hb = 0.0
        last_lv = 0.0
        try:
            # 告诉浏览器断线后 3 秒再重连；hello 让前端确认“已经连上”。
            self._chunk(b"retry: 3000\n\n")
            hello = {"k": "hello", "ts": time.time(), "pid": os.getpid()}
            self._ev(hello)
            while not self.app.stopping:
                try:
                    ev = q.get(timeout=0.1)
                except queue.Empty:
                    ev = None
                now = time.time()
                if ev is not None:
                    self._ev(ev)
                # 音量电平不需要每个事件都发，限制到约 10 Hz，降低带宽。
                if now - last_lv >= 0.1:
                    last_lv = now
                    lv = self.app.bus.levels
                    self._ev({"k": "level", "mic": lv.get("A", -90.0), "loop": lv.get("B", -90.0),
                              "gate": float(self.app.cfg.get("mic_db", -32))})
                if now - last_hb >= 15.0:
                    last_hb = now
                    self._ev({"k": "hb", "ts": time.time()})
            why = "服务端停"
        except (BrokenPipeError, ConnectionResetError, OSError) as e:
            why = "对端断开 " + type(e).__name__
        except Exception as e:                        # noqa: BLE001
            why = "异常 " + repr(e)
        finally:
            # 无论正常停止还是异常断开，都必须退订并减计数，否则 bus 会泄漏队列。
            self.app.bus.unsub(sid)
            self.app.sse_n = max(0, int(getattr(self.app, "sse_n", 1)) - 1)
            util.log(f"事件通道关闭（剩 {self.app.sse_n} 条，端口 {self.client_address[1]}，{why}）",
                     "info", "srv")
            try:
                self.close_connection = True
            except Exception:
                pass

    def _ev(self, ev):
        """把一条 Python 事件编码成 SSE 的 `data: ...\\n\\n` 格式。"""
        data = ("data: " + json.dumps(ev, ensure_ascii=False) + "\n\n").encode("utf-8")
        self._chunk(data)


class _Httpd(ThreadingHTTPServer):
    """带守护线程和地址复用的 HTTP 服务器。

    `daemon_threads=True`：主进程退出时不用等待每个请求线程；
    `allow_reuse_address=True`：快速重启时不被 TIME_WAIT 端口占用卡住；
    `handle_error` 过滤客户端断连，避免控制台出现无意义 traceback。
    """
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        import sys
        et = sys.exc_info()[0]
        if et and issubclass(et, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class Server:
    """HTTP 服务的生命周期封装：找端口、启动后台线程、停止服务。

    `App` 只关心业务；`Server` 负责把 `H` 类和 `App` 实例接起来。
    端口从 `port` 开始向后试 12 个，避免 8899 被旧进程占用时直接起不来。
    """

    def __init__(self, app, port=PORT, log=util.log):
        self.app = app
        self.log = log
        self.port = port
        self.httpd = None
        self.thr = None

    def start(self):
        """绑定端口并启动 `serve_forever` 后台线程，返回实际使用的端口。"""
        H.app = self.app
        ThreadingHTTPServer.allow_reuse_address = True
        ThreadingHTTPServer.daemon_threads = True
        for port in range(self.port, self.port + 12):
            try:
                self.httpd = _Httpd(("127.0.0.1", port), H)
                self.port = port
                break
            except OSError as e:
                self.log(f"端口 {port} 占用（{e}），换下一个", "warn", "srv")
        if self.httpd is None:
            raise RuntimeError("8899 起不来：端口全被占")
        self.thr = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.2},
                                    name="http", daemon=True)
        self.thr.start()
        self.log(f"API http://127.0.0.1:{self.port}/（前端请单独启动）", "info", "srv")
        return self.port

    def stop(self):
        """停止接收新请求并关闭监听 socket；已建立的请求线程由 daemon 机制回收。"""
        try:
            if self.httpd is not None:
                self.httpd.shutdown()
                self.httpd.server_close()
        except Exception:
            pass
