# -*- coding: utf-8 -*-
"""HTTP + SSE 服务（标准库 http.server，只绑 127.0.0.1:8899）。

每个连接一个线程；SSE 连接各自从 bus 取有界队列，慢连接丢旧帧不拖累别人。
网页是纯静态文件，没有构建步骤 —— 现场改完刷新就能看。
"""
from __future__ import annotations

import json
import mimetypes
import os
import queue
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import util
from . import version

# 端口默认 8899；VRDUB_PORT 可覆盖——冒烟测试/多开时用它避开正在跑的那一份。
PORT = int(os.environ.get("VRDUB_PORT") or 8899)
from . import paths as _paths

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
OUT = _paths.OUT
_CT = {"html": "text/html; charset=utf-8", "js": "application/javascript; charset=utf-8",
       "css": "text/css; charset=utf-8", "svg": "image/svg+xml",
       "png": "image/png", "json": "application/json; charset=utf-8"}


def _safe_child(base: str, rel: str):
    """把相对路径限制在 base 目录内，越界（../ 穿越）返回 None。供 /shot/ 等用。"""
    name = os.path.normpath(rel).replace("\\", "/").lstrip("/")
    fp = os.path.join(base, name)
    b = os.path.abspath(base)
    if os.path.abspath(fp).startswith(b + os.sep):
        return fp
    return None


_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _host_allowed(host_header) -> bool:
    """Host 必须是本机回环（挡 DNS rebinding：恶意域名解析到 127.0.0.1）。"""
    h = (host_header or "").strip()
    if h.startswith("["):                      # [::1]:port
        h = h[1:h.find("]")] if "]" in h else h
    else:
        h = h.split(":")[0]
    return h.lower() in _LOCAL_HOSTS


def _origin_allowed(origin_header) -> bool:
    """POST 的 Origin 若存在必须是本机（挡跨站 CSRF）；无 Origin 的本机客户端放行
    （Host 校验已挡 rebinding，非浏览器本机进程视为可信）。"""
    if not origin_header:
        return True
    from urllib.parse import urlparse
    try:
        oh = (urlparse(origin_header).hostname or "").lower()
    except Exception:
        return False
    return oh in _LOCAL_HOSTS


class H(BaseHTTPRequestHandler):
    app = None
    protocol_version = "HTTP/1.1"
    server_version = "vrdub/1.0"

    # ---------------------------------------------------------------- 基础
    def log_message(self, fmt, *a):          # 静音：访问日志进控制台没意义
        pass

    def handle_one_request(self):
        """客户端断连（刷新网页、SSE 重连、pwsh 超时）不是错误，别往控制台喷 traceback。"""
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError, OSError):
            self.close_connection = True

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _raw(self, body: bytes, ctype="text/plain; charset=utf-8", code=200, cache=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if not cache:
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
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
        path = self.path.split("?")[0]
        if not _host_allowed(self.headers.get("Host")):
            return self._json({"ok": False, "err": "forbidden host"}, 403)
        try:
            if path == "/api/state":
                # 小窗口轮询时会带 ?win=ball&pid=1234：它自己报到，后端才知道它活着
                # （后端重启后内存里的 Popen 是空的，但老窗口还在跑）。
                if "?" in self.path:
                    kv = {}
                    for part in self.path.split("?", 1)[1].split("&"):
                        if "=" in part:
                            k, v = part.split("=", 1)
                            kv[k] = v
                    if kv.get("win") and kv.get("pid"):
                        self.app.note_win(kv["win"], kv["pid"])
                return self._json(self.app.state())
            if path == "/api/devices":
                # 网页点「刷新设备」走这里：换子进程重新枚举，刚插上的耳机/声卡能立刻看到
                return self._json(self.app.rescan_devices())
            if path == "/api/metrics":
                return self.app.api_metrics(self._json)
            if path == "/api/health":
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
                return self._json(self.app.api_env({}))
            if path == "/api/voice_clone":
                return self._json(self.app.api_voice_job({}))
            if path == "/api/tts_local":
                return self._json(self.app.api_tts_local({}))
            if path == "/api/spk":
                return self._json(self.app.api_spk({}))
            if path == "/api/win":
                # 小窗口心跳：/api/win?name=ball&pid=1234（收起面板时也发，成本比 /api/state 低得多）
                if "?" in self.path:
                    kv = {}
                    for part in self.path.split("?", 1)[1].split("&"):
                        if "=" in part:
                            k, v = part.split("=", 1)
                            kv[k] = v
                    if kv.get("name") and kv.get("pid"):
                        self.app.note_win(kv["name"], kv["pid"])
                return self._json(self.app.api_win({}))
            if path == "/api/ptt":
                return self._json(self.app.api_ptt({}))
            if path == "/api/stacks":
                return self._json(self.app.api_stacks({}))
            if path == "/api/events":
                return self._sse()
            if path.startswith("/api/ocr/crop") and self.app.last_crop:
                fp = self.app.last_crop
                if os.path.exists(fp):
                    with open(fp, "rb") as fh:
                        return self._raw(fh.read(), "image/png")
            if path in ("/", "/index.html"):
                # 记一句页面加载：出「界面不动」这类问题时，第一步就要知道用户到底刷新了没有、
                # 打开的是哪一版前端（页面自己还会再报一条 build）。只记首页，/static 不记。
                ua = str(self.headers.get("User-Agent") or "")
                util.log(f"页面加载（{ua[:70]}）", "info", "srv")
                return self._file("index.html")
            if path.startswith("/static/"):
                return self._file(path[len("/static/"):])
            if path.startswith("/shot/"):                 # 浮窗自截图
                fp = _safe_child(OUT, path[len("/shot/"):])   # 目录约束，禁 ../ 穿越
                if fp and os.path.exists(fp):
                    with open(fp, "rb") as fh:
                        return self._raw(fh.read(), "image/png")
            return self._json({"ok": False, "err": "not found"}, 404)
        except Exception as e:                        # noqa: BLE001
            util.log(f"GET {path} 出错：{e!r}", "err", "srv")
            try:
                return self._json({"ok": False, "err": repr(e)}, 500)
            except Exception:
                pass

    def _file(self, name):
        name = os.path.normpath(name).replace("\\", "/").lstrip("/")
        fp = os.path.join(WEB, name)
        if not os.path.abspath(fp).startswith(os.path.abspath(WEB)) or not os.path.exists(fp):
            return self._json({"ok": False, "err": "no file"}, 404)
        ext = fp.rsplit(".", 1)[-1].lower()
        with open(fp, "rb") as fh:
            data = fh.read()
        return self._raw(data, _CT.get(ext) or mimetypes.guess_type(fp)[0] or "text/plain")

    # ---------------------------------------------------------------- POST
    def do_POST(self):
        path = self.path.split("?")[0]
        if not _host_allowed(self.headers.get("Host")):
            return self._json({"ok": False, "err": "forbidden host"}, 403)
        if not _origin_allowed(self.headers.get("Origin")):
            return self._json({"ok": False, "err": "forbidden origin"}, 403)
        body = self._body()
        try:
            if path == "/api/cfg":
                return self._json(self.app.api_cfg(body))
            if path == "/api/env":
                return self._json(self.app.api_env(body))
            if path == "/api/tts_test":
                return self._json(self.app.api_tts_test(body))
            if path == "/api/tts_local":
                return self._json(self.app.api_tts_local(body))
            if path == "/api/voice_sample":
                return self._json(self.app.api_voice_sample(body))
            if path == "/api/voice_clone":
                return self._json(self.app.api_voice_clone(body))
            if path == "/api/voice_use":
                return self._json(self.app.api_voice_use(body))
            if path == "/api/voice_del":
                return self._json(self.app.api_voice_del(body))
            if path == "/api/dk_preview":
                return self._json(self.app.api_dk_preview(body))
            if path == "/api/spk":
                return self._json(self.app.api_spk(body))
            if path == "/api/inject":
                return self._json(self.app.api_inject(body))
            if path == "/api/text_send":
                return self._json(self.app.api_text_send(body))
            if path == "/api/ptt":
                # 停止时要等识别（本地 150–500 ms、云端 1–2 s），超时给足
                return self._json(self.app.api_ptt(body))
            if path == "/api/win":
                return self._json(self.app.api_win(body))
            if path == "/api/mic":
                return self._json(self.app.api_mic(body))
            if path == "/api/chains":
                return self._json(self.app.api_chains(body))
            if path == "/api/ocr/region":
                return self._json(self.app.api_ocr_region(body))
            if path == "/api/ocr/test":
                return self._json(self.app.api_ocr_test(body))
            if path == "/api/ocr/once":
                return self._json(self.app.api_ocr_once(body))
            if path == "/api/region/pick":
                return self._json(self.app.api_region_pick(body))
            if path == "/api/clear":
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
                return self._json(self.app.api_hud(body))
            if path == "/api/quit":
                threading.Thread(target=self.app.quit, daemon=True).start()
                return self._json({"ok": True})
            return self._json({"ok": False, "err": "not found"}, 404)
        except Exception as e:                        # noqa: BLE001
            util.log(f"POST {path} 出错：{e!r}", "err", "srv")
            return self._json({"ok": False, "err": repr(e)}, 500)

    # ---------------------------------------------------------------- SSE
    def _chunk(self, data: bytes):
        """HTTP/1.1 分块编码。**必须**这么发：只写裸 body 又不给 Content-Length，
        浏览器认为 1.1 响应缺少定界（Keep-Alive 又不是 close），直接判非法 →
        EventSource 报错 → 每 2 s 重连一次，页面就永远停在「重连中…」。
        实测：python 客户端照样能读（它读到关闭为止），所以这个问题只在浏览器里现形。"""
        self.wfile.write(b"%x\r\n" % len(data) + data + b"\r\n")
        self.wfile.flush()

    def _sse(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        # 这条连接是「只往对端写」的长连接：浏览器标签页被系统冻结（Edge 睡眠标签页 /
        # 效率模式）后不再读，写满内核缓冲就会永远阻塞在这条线程里 —— 页面看着「在线」，
        # 其实一个字节也收不到，还占着一条连接。给写操作 12 s 上限：超时就当对端死了，
        # 关掉连接（浏览器随后按 retry: 3000 原生重连），线程也跟着回收。
        try:
            self.connection.settimeout(12.0)
        except Exception:
            pass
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
            self.app.bus.unsub(sid)
            self.app.sse_n = max(0, int(getattr(self.app, "sse_n", 1)) - 1)
            util.log(f"事件通道关闭（剩 {self.app.sse_n} 条，端口 {self.client_address[1]}，{why}）",
                     "info", "srv")
            try:
                self.close_connection = True
            except Exception:
                pass

    def _ev(self, ev):
        data = ("data: " + json.dumps(ev, ensure_ascii=False) + "\n\n").encode("utf-8")
        self._chunk(data)


class _Httpd(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request, client_address):
        import sys
        et = sys.exc_info()[0]
        if et and issubclass(et, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class Server:
    def __init__(self, app, port=PORT, log=util.log):
        self.app = app
        self.log = log
        self.port = port
        self.httpd = None
        self.thr = None

    def start(self):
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
        self.log(f"控制台 http://127.0.0.1:{self.port}/", "info", "srv")
        return self.port

    def stop(self):
        try:
            if self.httpd is not None:
                self.httpd.shutdown()
                self.httpd.server_close()
        except Exception:
            pass