# -*- coding: utf-8 -*-
"""后端 HTTP 服务：基于 `FastAPI` 提供 JSON API 与 SSE 实时事件。

这个文件是“后端对外的服务窗口”，不处理语音、翻译、界面，只负责：

1. 把浏览器请求转给 `App` 里已有的 `api_*` 方法；
2. 用 Server-Sent Events（SSE）把事件总线里的消息持续推给浏览器；
3. 提供最近一次 OCR 裁剪图的只读下载；
4. 用 `Uvicorn` 在后台线程监听 `127.0.0.1:8899`，并管理启动、停止、端口占用。

阅读路线：

1. 先看 `_GET_METHODS`、`_POST_METHODS`：它们是路径到 `App.api_*` 的映射表；
2. 再看 `_invoke()`：统一做“在线程池里调用同步业务方法 + 捕获异常 + 返回 JSON”；
3. 然后看 `_sse()`：它不返回一次性 JSON，而是保持连接不断写 `data: ...`；
4. 最后看 `Server.start()` / `Server.stop()`：用 `Uvicorn` 绑定端口和在后台线程运行。

为什么用 `FastAPI`：

- 路由、请求体、响应、异常处理都有统一入口，`server.py` 不再手写长串
  `if path == ...`；
- `FastAPI` 自带 `Starlette` 的 `StreamingResponse`，SSE 不需要手动拼
  `Transfer-Encoding: chunked`；
- 业务方法本身仍是同步的，所以用 `run_in_threadpool` 调用，保留原来的并发行为。

重要约束：

- 只监听 `127.0.0.1`，不对外网开放；
- 所有接口路径、方法、请求体、响应结构必须和原来的 `http.server` 版本一致；
- 业务异常统一返回 `{"ok": False, "err": repr(e)}`，并写入 `util.log(..., "err", "srv")`；
- 未知路径和错误的 HTTP 方法都返回原来的 404 JSON，而不是 FastAPI 默认的
  `{"detail": ...}`。
"""
from __future__ import annotations

import asyncio
import json
import os
import queue
import socket
import threading
import time
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from vrdub.core import util
from vrdub.core import version

# 端口默认 8899；VRDUB_PORT 只用于测试/临时换端口，正常运行保持固定。
PORT = int(os.environ.get("VRDUB_PORT") or 8899)

# Swagger/ReDoc 页面关闭，但保留只读的 OpenAPI JSON：前端“接口调试”页
# 会读取它自动发现后端新增的路由，避免手写接口清单和后端脱节。
_api = FastAPI(
    title="VRDub API",
    docs_url=None,
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

# 业务对象由 Server.start() 注入；同一个进程只允许一个 App 实例。
_APP = None

# 请求没有 body 时用的哨兵，用来区分“GET 无 body”和“POST body 为空对象”。
_MISSING = object()

_NO_STORE = {"Cache-Control": "no-store"}


def _biz():
    """取当前业务对象；未启动就访问时给出明确错误。"""
    if _APP is None:
        raise RuntimeError("后端尚未启动：请先调用 Server.start()")
    return _APP


def _json(obj: Any, code: int = 200) -> JSONResponse:
    """返回 UTF-8 JSON；中文不转义，并禁止浏览器缓存实时状态。"""
    return JSONResponse(content=obj, status_code=code, headers=_NO_STORE)


async def _read_body(request: Request) -> Any:
    """读取并解析 JSON 请求体；没有 body 或 JSON 非法时返回空字典。

    旧版对所有写接口都使用同一套宽松解析：坏 JSON 不抛 422，而是当成 `{}`，
    让 `api_*` 内的默认值继续工作。这里保持这个行为。
    """
    try:
        raw = await request.body()
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))
    except Exception:  # noqa: BLE001 - 坏请求不应该打挂连接
        return {}


async def _invoke(request: Request, fn, body: Any = _MISSING):
    """统一调用同步业务方法，并把异常转换成旧版一致的 500 JSON。

    `fn` 可能是无参 lambda（GET），也可能是接收 body 的 lambda（POST）。
    业务方法内部会访问文件、音频、模型等同步资源，所以放到线程池执行，
    避免阻塞 FastAPI 的事件循环；不同请求之间仍然可以并发。
    """
    try:
        if body is _MISSING:
            result = await run_in_threadpool(fn)
        else:
            result = await run_in_threadpool(fn, body)
        if isinstance(result, Response):
            return result
        return _json(result)
    except Exception as e:  # noqa: BLE001 - 保持旧版“单请求失败不影响服务”
        util.log(f"{request.method} {request.url.path} 出错：{e!r}", "err", "srv")
        return _json({"ok": False, "err": repr(e)}, 500)


# ---------------------------------------------------------------- GET 映射
# 这些路径只调用无参业务方法；`api_metrics` 比较特殊，单独实现。
_GET_METHODS = {
    "/api/state": ("state", False),
    "/api/devices": ("devices", False),
    "/api/env": ("api_env", True),
    "/api/voice_clone": ("api_voice_job", True),
    "/api/tts_local": ("api_tts_local", True),
    "/api/spk": ("api_spk", True),
    "/api/stacks": ("api_stacks", True),
}


def _make_get(method_name: str, with_empty_body: bool):
    """生成一个 GET 路由函数；部分旧接口仍要求传一个空 body。"""

    async def endpoint(request: Request):
        if with_empty_body:
            return await _invoke(request, lambda: getattr(_biz(), method_name)({}))
        return await _invoke(request, lambda: getattr(_biz(), method_name)())

    endpoint.__name__ = f"get_{method_name}"
    return endpoint


for _path, (_method_name, _with_body) in _GET_METHODS.items():
    _api.add_api_route(_path, _make_get(_method_name, _with_body), methods=["GET"])


@_api.get("/api/metrics")
async def get_metrics(request: Request):
    """返回三条链的指标和最近 50 条字幕；原方法通过回调发送，这里收集成 dict。"""
    def collect():
        out = {}
        _biz().api_metrics(out.update)
        return out

    return await _invoke(request, collect)


@_api.get("/api/health")
async def get_health(request: Request):
    """健康检查：启动器/浏览器用它判断后端是否还活着。"""
    def build():
        h = {
            "ok": True,
            "ts": time.time(),
            "sse": int(getattr(_biz(), "sse_n", 0)),
            "ver": version.short(),
            "ver_full": version.full(),
            "pid": os.getpid(),
        }
        try:
            j = _biz().asr.ja
            h["asr"] = {
                "refine": str(_biz().cfg.get("asr_refine", "auto")),
                "ja": (j.stat() if j is not None else {"device": "-"}),
            }
        except Exception:  # noqa: BLE001 - 健康检查不因 ASR 状态失败
            pass
        return h

    return await _invoke(request, build)


@_api.get("/api/notes")
async def get_notes(request: Request):
    """聊天笔记列表；参数全部走 query string，避免 GET 也读 body。"""
    params = request.query_params

    def load():
        return _biz().api_notes({
            "q": params.get("q", ""),
            "from": params.get("from", ""),
            "to": params.get("to", ""),
            "tag": params.get("tag", ""),
            "trash": params.get("trash", "") in ("1", "true", "yes"),
            "limit": params.get("limit", "180"),
        })

    return await _invoke(request, load)


@_api.get("/api/notes/settings")
async def get_notes_settings(request: Request):
    """读取自动记录开关；默认关闭。"""
    return await _invoke(request, lambda: _biz().api_notes_settings({}))


@_api.get("/api/notes/{note_id}")
async def get_note(request: Request, note_id: int):
    """单篇笔记详情（消息、标签、备注、图片元数据）。"""
    return await _invoke(request, lambda: _biz().api_note(note_id))


@_api.get("/api/notes/image/{image_id}")
async def get_note_image(request: Request, image_id: int):
    """直接返回图片字节；图片存在 SQLite 里，所以不暴露任何磁盘路径。"""
    try:
        found = _biz().notes.image_bytes(image_id)
    except Exception as e:  # noqa: BLE001
        util.log(f"读取笔记图片出错：{e!r}", "err", "srv")
        return _json({"ok": False, "err": repr(e)}, 500)
    if found is None:
        return _json({"ok": False, "err": "not found"}, 404)
    data, mime, _name = found
    return Response(content=data, media_type=mime, headers=_NO_STORE)


@_api.get("/api/theme-media")
async def get_theme_media(request: Request):
    """返回图片/视频背景的元数据；BLOB 走下面的单文件路由，列表只给大小和时间。"""
    return await _invoke(request, lambda: _biz().api_theme_media({}))


def _parse_range(value: str, size: int) -> tuple[int, int] | None:
    """解析单段 `Range: bytes=start-end`；只支持浏览器视频需要的第一段。"""
    if not value.lower().startswith("bytes="):
        return None
    spec = value[6:].split(",", 1)[0].strip()
    if "-" not in spec:
        return None
    start_text, end_text = spec.split("-", 1)
    try:
        if not start_text:
            suffix = int(end_text)
            if suffix <= 0:
                return None
            return max(0, size - suffix), size - 1
        start = int(start_text)
        if start < 0 or start >= size:
            return None
        end = int(end_text) if end_text else size - 1
        if end < start:
            return None
        return start, min(end, size - 1)
    except (TypeError, ValueError):
        return None


@_api.get("/api/theme-media/{kind}")
async def get_theme_media_file(request: Request, kind: str):
    """按 `image` 或 `video` 返回背景字节，并支持 HTTP Range 分段读取。

    浏览器播放较大的 MP4 时会先发 `Range: bytes=0-`，再按需拉后面的片段；
    如果这里总是返回完整文件，浏览器会一直等到整个 `200` 响应下载完才播，
    看起来就像“视频没加载”。所以这里对 `Range` 返回 `206` 和 `Content-Range`。
    """
    if kind not in ("image", "video"):
        return _json({"ok": False, "err": "kind 只能是 image 或 video"}, 404)
    try:
        meta = _biz().theme_media.meta(kind)
    except Exception as e:  # noqa: BLE001
        util.log(f"读取主题媒体出错：{e!r}", "err", "srv")
        return _json({"ok": False, "err": repr(e)}, 500)
    if meta is None:
        return _json({"ok": False, "err": "not found"}, 404)
    mime, _filename, size = meta
    range_header = request.headers.get("range", "").strip()
    if range_header:
        parsed = _parse_range(range_header, size)
        if parsed is None:
            return Response(
                status_code=416,
                headers={
                    "Content-Range": f"bytes */{size}",
                    "Accept-Ranges": "bytes",
                    "Cache-Control": "no-store",
                },
            )
        start, end = parsed
        length = end - start + 1
        try:
            chunk = _biz().theme_media.read_range(kind, start, length)
        except Exception as e:  # noqa: BLE001
            util.log(f"分段读取主题媒体出错：{e!r}", "err", "srv")
            return _json({"ok": False, "err": repr(e)}, 500)
        if chunk is None:
            return Response(
                status_code=416,
                headers={
                    "Content-Range": f"bytes */{size}",
                    "Accept-Ranges": "bytes",
                    "Cache-Control": "no-store",
                },
            )
        return Response(
            content=chunk,
            status_code=206,
            media_type=mime,
            headers={
                "Content-Range": f"bytes {start}-{end}/{size}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(len(chunk)),
                "Cache-Control": "no-store",
            },
        )
    try:
        found = _biz().theme_media.read(kind)
    except Exception as e:  # noqa: BLE001
        util.log(f"读取主题媒体出错：{e!r}", "err", "srv")
        return _json({"ok": False, "err": repr(e)}, 500)
    if found is None:
        return _json({"ok": False, "err": "not found"}, 404)
    data, _mime, _filename = found
    return Response(
        content=data,
        media_type=mime,
        headers={"Accept-Ranges": "bytes", "Cache-Control": "no-store"},
    )


@_api.post("/api/theme-media")
async def post_theme_media(request: Request):
    """接收原始文件字节；`kind` 放 query，MIME 放 Content-Type，文件名放 X-Filename。

    不解析 multipart：前端上传的是单个文件，raw body 最省内存；Next.js 代理
    也已经在 `route.ts` 里把请求体缓冲成 ArrayBuffer，不会走流式兼容问题。
    """
    kind = str(request.query_params.get("kind") or "").strip().lower()
    mime = request.headers.get("content-type", "")
    filename = request.headers.get("x-filename", "")
    try:
        from urllib.parse import unquote

        filename = unquote(filename)
    except Exception:  # noqa: BLE001
        filename = ""
    raw = await request.body()

    def save():
        return _biz().api_theme_media_save(kind, mime, filename, raw)

    return await _invoke(request, save)


@_api.delete("/api/theme-media/{kind}")
async def delete_theme_media(request: Request, kind: str):
    """删除某一类背景；前端会同时把主题选择切回 `neutral`。"""
    return await _invoke(request, lambda: _biz().api_theme_media_delete({"kind": kind}))


def _crop_response():
    """读取最近一次 OCR 裁剪图；没有图时返回旧版一致的 404。"""
    fp = _biz().last_crop
    if not fp or not os.path.exists(fp):
        return _json({"ok": False, "err": "not found"}, 404)
    with open(fp, "rb") as fh:
        return Response(content=fh.read(), media_type="image/png", headers=_NO_STORE)


@_api.get("/api/ocr/crop")
async def get_ocr_crop(request: Request):
    """返回最近一次 OCR 裁剪图，不接收任意文件路径。"""
    return await _invoke(request, _crop_response)


@_api.get("/api/events")
async def get_events(request: Request):
    """SSE 长连接；这个返回值不是普通 JSON，连接会保持到客户端断开。"""
    return _sse(request)


# ---------------------------------------------------------------- POST 映射
# 所有普通写接口都接收一个 JSON body，并调用同名 `App.api_*` 方法。
_POST_METHODS = {
    "/api/cfg": "api_cfg",
    "/api/env": "api_env",
    "/api/tts_test": "api_tts_test",
    "/api/tts_local": "api_tts_local",
    "/api/voice_sample": "api_voice_sample",
    "/api/voice_clone": "api_voice_clone",
    "/api/voice_use": "api_voice_use",
    "/api/voice_del": "api_voice_del",
    "/api/spk": "api_spk",
    "/api/inject": "api_inject",
    "/api/text_send": "api_text_send",
    "/api/mic": "api_mic",
    "/api/chains": "api_chains",
    "/api/ocr/region": "api_ocr_region",
    "/api/ocr/test": "api_ocr_test",
    "/api/ocr/once": "api_ocr_once",
    "/api/notes/update": "api_notes_update",
    "/api/notes/delete": "api_notes_delete",
    "/api/notes/restore": "api_notes_restore",
    "/api/notes/purge": "api_notes_purge",
    "/api/notes/settings": "api_notes_settings",
    "/api/notes/image": "api_notes_image",
    "/api/notes/image_delete": "api_notes_image_delete",
}


def _make_post(method_name: str):
    """生成一个 POST 路由函数；解析 body 后交给对应的 `App.api_*`。"""

    async def endpoint(request: Request):
        body = await _read_body(request)
        return await _invoke(request, lambda b: getattr(_biz(), method_name)(b), body)

    endpoint.__name__ = f"post_{method_name}"
    return endpoint


for _path, _method_name in _POST_METHODS.items():
    _api.add_api_route(_path, _make_post(_method_name), methods=["POST"])


@_api.post("/api/clear")
async def post_clear(request: Request):
    """只清空事件总线里的字幕历史，不停链路。"""
    def clear():
        _biz().bus.clear()
        return {"ok": True}

    return await _invoke(request, clear)


@_api.post("/api/clientlog")
async def post_clientlog(request: Request):
    """接收浏览器端错误日志，截断后写入后端日志。"""
    body = await _read_body(request)

    def log_client():
        msg = str((body or {}).get("msg") or "")[:300]
        extra = str((body or {}).get("extra") or "")[:400]
        util.log(f"[web] {msg} {extra}", "warn", "web")
        return {"ok": True}

    return await _invoke(request, log_client)


@_api.post("/api/quit")
async def post_quit(request: Request):
    """先返回成功，再用后台线程收尾，避免浏览器看到连接被提前掐断。"""
    def schedule_quit():
        threading.Thread(target=_biz().quit, daemon=True).start()
        return {"ok": True}

    return await _invoke(request, schedule_quit)


# ---------------------------------------------------------------- 错误响应
@_api.exception_handler(StarletteHTTPException)
async def _http_exception(request: Request, exc: StarletteHTTPException):
    """把 404/405 都改成旧版的 `{"ok": false, "err": "not found"}`。"""
    if exc.status_code in (404, 405):
        return _json({"ok": False, "err": "not found"}, 404)
    return _json({"ok": False, "err": str(exc.detail)}, exc.status_code)


@_api.exception_handler(Exception)
async def _unhandled_exception(request: Request, exc: Exception):
    """兜底异常：记录日志并返回旧版 500 JSON，不把 traceback 暴露给前端。"""
    util.log(f"{request.method} {request.url.path} 未处理异常：{exc!r}", "err", "srv")
    return _json({"ok": False, "err": repr(exc)}, 500)


# ---------------------------------------------------------------- SSE
def _sse_data(event: Any) -> bytes:
    """把一条 Python 事件编码成 SSE 的 `data: ...\\n\\n` 字节。"""
    return ("data: " + json.dumps(event, ensure_ascii=False) + "\n\n").encode("utf-8")


def _sse(request: Request) -> StreamingResponse:
    """建立 SSE 长连接；用异步生成器持续 yield，客户端断开时自动退订。"""

    async def events():
        biz = _biz()
        sid, q = biz.bus.sub()
        biz.sse_n = int(getattr(biz, "sse_n", 0)) + 1

        ua = (request.headers.get("user-agent") or "")[:40]
        client_port = request.client.port if request.client else 0
        util.log(
            f"事件通道打开（现 {biz.sse_n} 条，端口 {client_port}，"
            f"{request.headers.get('host') or '-'} {request.url.path}，{ua}）",
            "info",
            "srv",
        )

        last_hb = 0.0
        last_lv = 0.0
        why = "服务端停"
        try:
            # 告诉浏览器断线后 3 秒再重连；hello 让前端确认“已经连上”。
            yield b"retry: 3000\n\n"
            yield _sse_data({"k": "hello", "ts": time.time(), "pid": os.getpid()})

            while not biz.stopping:
                try:
                    ev = q.get_nowait()
                except queue.Empty:
                    ev = None
                    # 不要在每个 SSE 连接上反复用 to_thread(q.get, 0.1)：
                    # 10 Hz 的阻塞等待会制造大量线程任务，多标签页时拖垮默认线程池。
                    # 这里用非阻塞取队列 + 异步睡眠，事件延迟仍然是同一个 100 ms 量级。
                    await asyncio.sleep(0.1)

                now = time.time()
                if ev is not None:
                    yield _sse_data(ev)

                # 音量电平不需要每个事件都发，限制到约 10 Hz，降低带宽。
                if now - last_lv >= 0.1:
                    last_lv = now
                    lv = biz.bus.levels
                    yield _sse_data({
                        "k": "level",
                        "mic": lv.get("A", -90.0),
                        "tts": lv.get("TTS", -90.0),
                        "loop": lv.get("B", -90.0),
                        "gate": float(biz.cfg.get("mic_db", -32)),
                    })

                if now - last_hb >= 15.0:
                    last_hb = now
                    yield _sse_data({"k": "hb", "ts": time.time()})

        except asyncio.CancelledError:
            # 浏览器关闭标签/刷新时，Starlette 会取消这个生成器。
            why = "对端断开 CancelledError"
            raise
        except (BrokenPipeError, ConnectionResetError, OSError) as e:
            why = "对端断开 " + type(e).__name__
        except Exception as e:  # noqa: BLE001
            why = "异常 " + repr(e)
        finally:
            # 无论正常停止还是异常断开，都必须退订并减计数，否则 bus 会泄漏队列。
            biz.bus.unsub(sid)
            biz.sse_n = max(0, int(getattr(biz, "sse_n", 1)) - 1)
            util.log(
                f"事件通道关闭（剩 {biz.sse_n} 条，端口 {client_port}，{why}）",
                "info",
                "srv",
            )

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------- 生命周期
class Server:
    """用 `Uvicorn` 在后台线程运行 FastAPI，保持原来的 `start()/stop()` 用法。"""

    def __init__(self, app, port=PORT, log=util.log):
        self.app = app
        self.log = log
        self.port = port
        self.httpd = None       # 兼容旧属性名；现在指向 uvicorn.Server
        self.thr = None

    def _check_port(self):
        """启动前先试绑一次端口，保留旧版“端口被占用时立即报错”的行为。"""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("127.0.0.1", self.port))
        except OSError as e:
            raise RuntimeError(
                f"端口 {self.port} 已被占用，后端可能已经在运行：{e}"
            ) from e
        finally:
            sock.close()

    def start(self):
        """绑定端口、启动 Uvicorn 线程，并等待它真正进入 started 状态。"""
        global _APP
        self._check_port()
        _APP = self.app

        config = uvicorn.Config(
            _api,
            host="127.0.0.1",
            port=self.port,
            log_level="warning",
            access_log=False,
            lifespan="off",
        )
        server = uvicorn.Server(config)
        self.httpd = server
        self.thr = threading.Thread(
            target=server.run,
            name="http",
            daemon=True,
        )
        self.thr.start()

        # Uvicorn 在子线程里启动，必须等 started 才能对外宣称可用。
        deadline = time.time() + 10.0
        while not server.started:
            if not self.thr.is_alive():
                raise RuntimeError(f"FastAPI 启动失败：端口 {self.port} 可能被占用")
            if time.time() > deadline:
                server.should_exit = True
                raise RuntimeError(f"FastAPI 启动超时：端口 {self.port}")
            time.sleep(0.05)

        self.log(f"API http://127.0.0.1:{self.port}/（前端请单独启动）", "info", "srv")
        return self.port

    def stop(self):
        """通知 Uvicorn 退出并等待后台线程收尾；重复调用是安全的。"""
        try:
            if self.httpd is not None:
                self.httpd.should_exit = True
            if self.thr is not None and self.thr.is_alive():
                self.thr.join(timeout=5.0)
        except Exception:  # noqa: BLE001 - 退出流程不能再抛异常
            pass
