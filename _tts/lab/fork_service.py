# -*- coding: utf-8 -*-
"""特调版 Qwen3-TTS 的常驻服务：载入一次模型，之后按句合成，供测试前端调用（必须用 _tts\\venv 里的 python 3.12 启动）"""
import base64, io, json, os, sys, threading, time, wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

FORK = r"D:\vrc无言势\_tts\src\Qwen3-TTS-GGUF-main"
MODEL_DIR = os.environ.get("FORK_MODEL", r"D:\vrc无言势\_tts\model-base")
PORT = int(os.environ.get("FORK_PORT", "8902"))
VDIR = r"C:\Users\Lenovo\AppData\Local\VRDub\config\voice"

sys.path.insert(0, FORK)
os.chdir(FORK)
from qwen3_tts_gguf.inference import TTSEngine, TTSConfig  # noqa: E402

LANG = {"zh": "chinese", "ja": "japanese", "en": "english", "ko": "korean"}
_lock = threading.Lock()
_srv = {}
_ref = {"path": os.path.join(VDIR, "ref.wav"), "text": ""}


def log(msg):
    print("[fork] " + str(msg), flush=True)


def _read_ref_text(path):
    t = os.path.splitext(path)[0] + ".txt"
    if os.path.isfile(t):
        try:
            return open(t, encoding="utf-8").read().strip()
        except OSError:
            return ""
    return ""


def boot():
    t0 = time.time()
    eng = TTSEngine(model_dir=MODEL_DIR, onnx_provider="DML")
    st = eng.create_stream()
    if os.path.isfile(_ref["path"]):
        _ref["text"] = _read_ref_text(_ref["path"])
        st.set_voice(_ref["path"], _ref["text"])
    _srv.update(engine=eng, stream=st, t_load=time.time() - t0)
    log("引擎就绪 %.1fs，参考音色=%s" % (_srv["t_load"], os.path.basename(_ref["path"])))
    try:
        cfg = TTSConfig(max_steps=64, temperature=0.6, sub_temperature=0.6, seed=42, sub_seed=45, streaming=True)
        t = time.time()
        st.clone(text="预热", language="chinese", zero_shot=False, config=cfg)
        log("预热完成 %.1fs" % (time.time() - t))
    except Exception as e:  # noqa: BLE001
        log("预热失败（不影响使用）%r" % (e,))


def synth(text, lang, voice, instruct, mode):
    st = _srv["stream"]
    lang_name = LANG.get((lang or "zh").lower(), "chinese")
    cfg = TTSConfig(max_steps=400, temperature=0.6, sub_temperature=0.6, seed=42, sub_seed=45, streaming=True)
    t0 = time.time()
    if mode == "custom":
        r = st.custom(text=text, speaker=voice or "vivian", language=lang_name, instruct=instruct or None, config=cfg)
    else:
        want = voice or _ref["path"]
        if want and want != _ref["path"] and os.path.isfile(want):
            st.set_voice(want, _read_ref_text(want))
            _ref["path"] = want
        r = st.clone(text=text, language=lang_name, zero_shot=False, config=cfg)
    wall = time.time() - t0
    if r is None:
        raise RuntimeError("合成返回空（看 fork 日志）")
    s = r.stats
    tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_last.wav")
    r.save_wav(tmp)
    with open(tmp, "rb") as fh:
        data = fh.read()
    os.remove(tmp)
    return dict(wav=data, first=s.first_audio_latency, total=wall,
                audio=s.audio_duration if hasattr(s, "audio_duration") else 0.0, rtf=r.rtf)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/status"):
            eng = _srv.get("engine")
            self._json({"ok": bool(eng), "model": MODEL_DIR, "t_load": round(_srv.get("t_load", 0), 1),
                        "ref": _ref["path"], "ref_text": _ref["text"][:60],
                        "providers": getattr(getattr(eng, "decoder", None), "active_provider", "")})
        else:
            self._json({"ok": False, "err": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._json({"ok": False, "err": "bad json"}, 400)
        if self.path.startswith("/ref"):
            p = body.get("path") or ""
            if p and os.path.isfile(p):
                with _lock:
                    _ref["path"] = p
                    _ref["text"] = _read_ref_text(p)
                    _srv["stream"].set_voice(p, _ref["text"])
                return self._json({"ok": True, "ref": p})
            return self._json({"ok": False, "err": "文件不存在 " + p}, 400)
        if self.path.startswith("/synth"):
            try:
                with _lock:
                    r = synth(body.get("text") or "", body.get("lang") or "zh",
                              body.get("voice") or "", body.get("instruct") or "",
                              body.get("mode") or "clone")
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "err": repr(e)[:300]}, 500)
            data = r["wav"]
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-First-Ms", "%.1f" % (r["first"] * 1000))
            self.send_header("X-Total-Ms", "%.1f" % (r["total"] * 1000))
            self.send_header("X-Audio-S", "%.2f" % r["audio"])
            self.send_header("X-Rtf", "%.2f" % r["rtf"])
            self.end_headers()
            self.wfile.write(data)
            return
        self._json({"ok": False, "err": "not found"}, 404)


if __name__ == "__main__":
    boot()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    log("HTTP 就绪 http://127.0.0.1:%d/" % PORT)
    srv.serve_forever()
