# -*- coding: utf-8 -*-
"""TTS 测试台后端（127.0.0.1:8901）：把云端 t3、本地 llama-tts、Piper、特调版四个引擎收在一个页面上，供本人试听对比"""
import http.client
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import wave

ROOT = r"D:\vrc无言势"
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
PORT = int(os.environ.get("LAB_PORT", "8901"))
FORK_PORT = int(os.environ.get("FORK_PORT", "8902"))
FORK_VENV = os.path.join(ROOT, "_tts", "venv", "Scripts", "python.exe")
FORK_SVC = os.path.join(ROOT, "_tts", "lab", "fork_service.py")

sys.path.insert(0, ROOT)
os.makedirs(OUT, exist_ok=True)

from vrdub import cfg as cfgmod          # noqa: E402
from vrdub import net as netmod          # noqa: E402
from vrdub.engines.tts import cloud as cloudmod   # noqa: E402
from vrdub.engines.tts import local as localmod   # noqa: E402
from vrdub.engines.tts import piper as pipermod   # noqa: E402

# 用配置的副本，避免测试台的开关写回真正的 settings.json
_real = os.path.join(os.environ.get("LOCALAPPDATA", ""), "VRDub", "config", "settings.json")
_cp = os.path.join(HERE, "settings_lab.json")
try:
    if os.path.isfile(_real):
        shutil.copy2(_real, _cp)
except OSError:
    pass
CFG = cfgmod.Cfg(path=_cp) if os.path.isfile(_cp) else cfgmod.Cfg()
NET = netmod.Net("ali", CFG.host, CFG.key, slots=4)
SYNTH = cloudmod.Synth(CFG, NET)
PIPER = None

LANGS = [{"id": "zh", "name": "中文"}, {"id": "ja", "name": "日语"}, {"id": "en", "name": "英语"}]


def log(msg):
    print(time.strftime("%H:%M:%S ") + str(msg), flush=True)


# 套餐里现成的四个音色（t3 是 cfg 里的默认那个，其余三个是内置音色 id）
VOICE_BUILTIN = [
    ("t3", "qwen-audio-3.0-tts-plus-t3-52873432237b464a9cb3f9439c5a80b6"),
    ("t1", "qwen-audio-3.0-tts-plus-t1-1428a6a4dbce42749749a4bce4536e0a"),
    ("t2", "qwen-audio-3.0-tts-plus-t2-1e83ca4b929847e7a930218c270f6afa"),
    ("t4", "qwen-audio-3.0-tts-plus-t4-514d483a0bc148009f5105c107061e83"),
]


def voices_cloud():
    out = []
    try:
        for k, vid in VOICE_BUILTIN:
            if vid:
                out.append({"id": vid, "name": ("t3 · 默认" if k == "t3" else k) + "（" + vid[-6:] + "）"})
        for v in (CFG.get("voices_custom") or [])[:12]:
            if isinstance(v, dict) and v.get("voice_id"):
                out.append({"id": v["voice_id"], "name": "克隆 · " + str(v.get("name") or v["voice_id"][-6:])})
    except Exception as e:  # noqa: BLE001
        log("列云端音色失败 %r" % (e,))
    return out


def fork_up():
    try:
        c = http.client.HTTPConnection("127.0.0.1", FORK_PORT, timeout=2)
        c.request("GET", "/status")
        r = c.getresponse()
        ok = r.status == 200
        c.close()
        return ok
    except Exception:
        return False


_fork_lock = threading.Lock()


def fork_start(wait=180.0):
    with _fork_lock:
        if fork_up():
            return True
        if not os.path.isfile(FORK_VENV):
            log("没有特调版解释器：" + FORK_VENV)
            return False
        log("拉起特调版服务…")
        flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        subprocess.Popen([FORK_VENV, FORK_SVC], cwd=HERE, creationflags=flags,
                         stdout=open(os.path.join(HERE, "fork_svc.log"), "ab"),
                         stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < wait:
            time.sleep(1.5)
            if fork_up():
                log("特调版服务就绪 %.1fs" % (time.time() - t0))
                return True
        return False


def wav_bytes(pcm, sr=24000):
    import io
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm)
    return buf.getvalue()


def synth_cloud(text, lang, voice):
    t0 = time.time()
    pcm, first, total = SYNTH.synth(text, voice or CFG.get("voice") or "", lang)
    return pcm, 24000, first, total or (time.time() - t0) * 1000.0


def synth_piper(text, lang, voice):
    global PIPER
    if PIPER is None:
        PIPER = pipermod.PiperTTS(CFG)
    t0 = time.time()
    first = None
    buf = bytearray()
    for ch in PIPER.stream(text, voice or "", lang):
        if first is None:
            first = (time.time() - t0) * 1000.0
        buf += ch
    return bytes(buf), 24000, first or (time.time() - t0) * 1000.0, (time.time() - t0) * 1000.0


def synth_local(text, lang, voice):
    pcm, info = localmod.server_speak(CFG, text, lang)
    return pcm, int(info.get("sr") or 24000), (info.get("ttfa_s") or 0) * 1000.0, info.get("ms") or 0.0


def synth_fork(text, lang, voice, instruct, mode):
    if not fork_start():
        raise RuntimeError("特调版服务起不来，看 _tts/lab/fork_svc.log")
    body = json.dumps({"text": text, "lang": lang, "voice": voice or "",
                       "instruct": instruct or "", "mode": mode or "clone"}).encode("utf-8")
    c = http.client.HTTPConnection("127.0.0.1", FORK_PORT, timeout=300)
    c.request("POST", "/synth", body=body, headers={"Content-Type": "application/json"})
    r = c.getresponse()
    data = r.read()
    if r.status != 200:
        raise RuntimeError("特调版合成失败：%s" % data[:300].decode("utf-8", "replace"))
    first = float(r.getheader("X-First-Ms") or 0)
    total = float(r.getheader("X-Total-Ms") or 0)
    c.close()
    return data, first, total


META = {
    "engines": [
        {"id": "cloud", "name": "云端 t3（阿里百炼）", "kind": "cloud",
         "voices": voices_cloud(), "note": "套餐端点，首包 0.4–0.9 s"},
        {"id": "local", "name": "本地 llama-tts（原版）", "kind": "local",
         "voices": [{"id": "", "name": "参考样本 ref.wav（克隆）"}], "note": "llama.cpp 上游，首音=整句"},
        {"id": "fork", "name": "特调版（流式）", "kind": "fork",
         "voices": [{"id": "", "name": "参考样本 ref.wav（克隆）"}], "note": "首音 0.43 s，RTF 0.42"},
        {"id": "piper", "name": "Piper（CPU 秒回）", "kind": "piper",
         "voices": [{"id": "", "name": "默认（按语种）"}], "note": "零显存，音色固定"},
    ],
    "langs": LANGS,
}


def _meta():
    META["engines"][0]["voices"] = voices_cloud()
    return META


from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            html = os.path.join(HERE, "lab.html")
            if os.path.isfile(html):
                return self._send(200, open(html, "rb").read(), "text/html; charset=utf-8")
            return self._send(404, "lab.html 丢了")
        if p == "/api/meta":
            return self._send(200, json.dumps(_meta(), ensure_ascii=False))
        if p == "/api/fork":
            return self._send(200, json.dumps({"up": fork_up()}, ensure_ascii=False))
        if p.startswith("/out/"):
            name = os.path.basename(p[5:])
            f = os.path.join(OUT, name)
            if os.path.isfile(f):
                return self._send(200, open(f, "rb").read(), "audio/wav")
            return self._send(404, "no file")
        return self._send(404, json.dumps({"ok": False, "err": "not found"}))

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            req = json.loads(self.rfile.read(n) or b"{}")
        except Exception:
            return self._send(400, json.dumps({"ok": False, "err": "bad json"}, ensure_ascii=False))
        p = self.path.split("?")[0]
        if p == "/api/fork/start":
            ok = fork_start()
            return self._send(200, json.dumps({"ok": ok}, ensure_ascii=False))
        if p != "/api/synth":
            return self._send(404, json.dumps({"ok": False, "err": "not found"}, ensure_ascii=False))
        engine = req.get("engine") or "cloud"
        text = (req.get("text") or "").strip()
        lang = req.get("lang") or "zh"
        voice = req.get("voice") or ""
        if not text:
            return self._send(400, json.dumps({"ok": False, "err": "文本是空的"}, ensure_ascii=False))
        tag = "%s-%d" % (engine, int(time.time() * 1000))
        try:
            t0 = time.time()
            if engine == "cloud":
                pcm, sr, first, total = synth_cloud(text, lang, voice)
                data = wav_bytes(pcm, sr)
            elif engine == "piper":
                pcm, sr, first, total = synth_piper(text, lang, voice)
                data = wav_bytes(pcm, sr)
            elif engine == "local":
                pcm, sr, first, total = synth_local(text, lang, voice)
                data = wav_bytes(pcm, sr)
            elif engine == "fork":
                data, first, total = synth_fork(text, lang, voice, req.get("instruct"), req.get("mode"))
            else:
                return self._send(400, json.dumps({"ok": False, "err": "未知引擎 " + engine}, ensure_ascii=False))
            name = tag + ".wav"
            with open(os.path.join(OUT, name), "wb") as fh:
                fh.write(data)
            dur = 0.0
            try:
                with wave.open(os.path.join(OUT, name), "rb") as w:
                    dur = w.getnframes() / float(w.getframerate())
            except Exception:
                pass
            el = (time.time() - t0) * 1000.0
            log("%s %s %d字 首包%.0fms 总%.0fms 音频%.2fs" % (engine, name, len(text), first, total or el, dur))
            return self._send(200, json.dumps({
                "ok": True, "url": "/out/" + name, "engine": engine, "chars": len(text),
                "first_ms": round(first, 1), "total_ms": round(total or el, 1),
                "audio_s": round(dur, 2), "rtf": round((total or el) / 1000.0 / dur, 2) if dur else 0,
                "lang": lang, "voice": voice}, ensure_ascii=False))
        except Exception as e:  # noqa: BLE001
            log("合成失败 %s %r" % (engine, e))
            return self._send(500, json.dumps({"ok": False, "err": str(e)[:400]}, ensure_ascii=False))


if __name__ == "__main__":
    log("测试台 http://127.0.0.1:%d/   引擎：云端 / 本地原版 / 特调版 / Piper" % PORT)
    threading.Thread(target=fork_start, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
