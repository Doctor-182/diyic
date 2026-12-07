# -*- coding: utf-8 -*-
r"""本地 TTS：Qwen3-TTS 1.7B（llama.cpp 的 llama-tts.exe，CUDA，精简参数）。

为什么是它：跨语种音色克隆（中文样本说日语）实测回听 CER 0%、声纹余弦最高 0.86，
1.7B-Q4_K_M + Q8 mmproj 权重只 1.24 GB。

★ 三条硬事实（别踩）：
  1. 默认参数慢到不能用（0.03× 实时）：vocoder 一项 8.8 s。必须带 -c 1024 -ub 128 -fa on，
     同一句 vocoder 0.35 s、整体 1.1–1.3× 实时。
  2. 「克隆音色」不走 CLI 也能跑：llama-server 的启动参数确实没有 --tts-speaker-file，
     但 POST /tts 支持按请求传 speaker_ref_b64 + speaker_ref_text（build 12835 实测）。
     所以默认路线是常驻服务：模型只载入一次，之后每句 1.15–3.43 s（TTFA≈整句，
     Qwen3-TTS 的 vocoder 在句末才跑，没有真流式收益）。
  3. CLI（llama-tts.exe）留作兜底：每句一个新进程，光载入约 4.6 s，冷读盘 28–34 s。

显存地板（nvidia-smi 实测净增）：精简参数 2587 MiB；把 vocoder 挪 CPU 1588 MiB（慢 3 倍）。
常驻服务自己占着这 2.6 GB，所以 status() 的「剩余显存」要把自己的那份加回去，否则服务一开
就把自己判成「装不下」——踩过一次。
"""
from __future__ import annotations

import array
import os
import shutil
import subprocess
import tempfile
import threading
import time
import wave

from ... import paths as _paths
from ... import util
from ... import vram

NEED_MB = 2600          # 精简参数实测 2587 MiB，留一点余量给驱动抖动
LEAN_CTX = 1024
LEAN_UB = 128
EXE_NAME = "llama-tts.exe"
MODEL_DIR = os.path.join("models", "tts")

_lock = threading.Lock()
_last = {}


def _root():
    return getattr(_paths, "ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def exe_path(cfg=None):
    """llama-tts.exe 在哪：配置 -> 环境变量 -> 项目内 tools/llama-tts -> PATH。"""
    c = cfg if hasattr(cfg, "get") else {}
    cands = []
    want = str(c.get("tts_local_exe") or "").strip()
    if want:
        cands.append(want)
    env = os.environ.get("VRDUB_TTS_EXE", "").strip()
    if env:
        cands.append(env)
    root = _root()
    cands += [os.path.join(root, "tools", "llama-tts", EXE_NAME),
              os.path.join(root, "tools", EXE_NAME),
              os.path.join(root, ".runtime", EXE_NAME)]
    for p in cands:
        if p and os.path.isfile(p):
            return p
    return shutil.which(EXE_NAME) or ""


def _ggufs(cfg=None):
    """(backbone, mmproj)：配置显式给就用，否则在 models/tts 下按目录挑。"""
    c = cfg if hasattr(cfg, "get") else {}
    m = str(c.get("tts_local_model") or "").strip()
    mm = str(c.get("tts_local_mmproj") or "").strip()
    if m and mm and os.path.isfile(m) and os.path.isfile(mm):
        return m, mm
    base = os.path.join(_root(), MODEL_DIR)
    if os.path.isdir(base):
        for sub in sorted(os.listdir(base)):
            d = os.path.join(base, sub)
            if not os.path.isdir(d):
                continue
            try:
                files = os.listdir(d)
            except OSError:
                continue
            bb = [f for f in files if f.lower().endswith(".gguf") and "mmproj" not in f.lower()]
            mp = [f for f in files if f.lower().endswith(".gguf") and "mmproj" in f.lower()]
            if bb and mp:
                return os.path.join(d, bb[0]), os.path.join(d, mp[0])
    return m, mm


def ref_pair(cfg=None):
    """(参考 wav, 参考文本)。克隆用；空字符串表示没配。"""
    c = cfg if hasattr(cfg, "get") else {}
    wav = str(c.get("tts_local_ref") or "").strip()
    txt = str(c.get("tts_local_reftext") or "").strip()
    if not wav:
        d = os.path.join(getattr(_paths, "CONFIG_DIR", _root()), "voice")
        p = os.path.join(d, "ref.wav")
        if os.path.isfile(p):
            wav = p
            t = os.path.join(d, "ref.txt")
            if not txt and os.path.isfile(t):
                try:
                    with open(t, "r", encoding="utf-8") as fh:
                        txt = fh.read().strip()
                except OSError:
                    txt = ""
    return wav, txt


def _secs(path):
    try:
        with wave.open(path, "rb") as w:
            return round(w.getnframes() / float(w.getframerate()), 2)
    except Exception:
        return 0.0


def status(cfg=None):
    """给前端/接口的一览：齐不齐、显存够不够、上次跑多快。"""
    c = cfg if hasattr(cfg, "get") else {}
    exe = exe_path(c)
    model, mmproj = _ggufs(c)
    ref, reftext = ref_pair(c)
    miss = []
    if not exe:
        miss.append("没有 llama-tts.exe：配置 tts_local_exe，或设环境变量 VRDUB_TTS_EXE")
    if not (model and os.path.isfile(model)):
        miss.append("没有 backbone gguf：放 models/tts/<目录>/ 或配置 tts_local_model")
    if not (mmproj and os.path.isfile(mmproj)):
        miss.append("没有 mmproj gguf（vocoder 那一半，缺了只能出噪声）")
    if not (ref and os.path.isfile(ref)):
        miss.append("没有参考音色样本：先在「音色」卡录一段，或 POST /api/tts_local 传 ref")
    elif not reftext:
        miss.append("参考样本还没配文本（tts_local_reftext）：不配克隆会跑偏")
    v = vram.probe()
    free = int(v.get("free_mb")) if v.get("ok") else -1
    keep = int(getattr(vram, "RESERVE_MB", 256))
    # 常驻服务自己已经占着这 2.6 GB：账要算回来，否则服务一开就「显存不够」把自己锁死。
    mine = NEED_MB if server_status(c)["up"] else 0
    room = (free + mine) if free >= 0 else free
    fits = (room < 0) or (room >= NEED_MB + keep)
    out = {"engine": str(c.get("tts_engine") or "cloud"),
           "ok": not miss, "miss": miss,
           "exe": exe, "model": model, "mmproj": mmproj,
           "ref": ref, "ref_secs": _secs(ref) if (ref and os.path.isfile(ref)) else 0.0,
           "reftext": reftext[:60],
           "need_mb": NEED_MB, "free_mb": free, "free_room_mb": room,
           "server_mb": mine, "fits": fits, "gpu_pct": int(v.get("util_pct", -1)),
           "vram": v, "last": dict(_last)}
    # GPU 正被别人吃（VRChat 在世界里就是 30–90%）：显存够也不等于快。
    # 实测同一句 3.5 s 音频：空闲 1.5 s（0.4×）、VRChat 满载 4.7–5.2 s（约 1.3×）。
    if out["gpu_pct"] >= 25:
        out["slow"] = ("GPU 正忙（%d%%）：本地合成会慢 2–3 倍，云端那档反而更快"
                       % out["gpu_pct"])
    if miss:
        out["why"] = miss[0]
    elif not fits:
        out["why"] = ("显存不够：要 %d MiB（另留 %d），现在只剩 %d MiB —— 把识别档切成 sv（0 显存），"
                      "或关掉 VRChat 再试" % (NEED_MB, keep, room))
    return out


def build_cmd(cfg, text, lang="ja", out=None):
    """拼命令行。精简参数就写在这里（-c 1024 -ub 128 -fa on），别在别处再写一遍。"""
    c = cfg if hasattr(cfg, "get") else {}
    exe = exe_path(c)
    model, mmproj = _ggufs(c)
    ref, reftext = ref_pair(c)
    ctx = int(c.get("tts_local_ctx") or LEAN_CTX)
    ub = int(c.get("tts_local_ub") or LEAN_UB)
    ngl = int(c.get("tts_local_ngl") or 99)
    cmd = [exe, "-m", model, "-mm", mmproj, "-ngl", str(ngl),
           "-c", str(ctx), "-ub", str(ub), "-fa", "on",
           "-p", text, "-o", out, "--tts-lang", (lang or "ja")[:5]]
    if ref:
        cmd += ["--tts-speaker-file", ref]
    if reftext:
        cmd += ["--tts-speaker-text", reftext]
    return cmd


def _floats(s, n=4):
    """从日志尾巴里按出现顺序抓最多 n 个浮点数（不做正则，省得转义打架）。"""
    out, cur = [], ""
    for ch in s or "":
        if ch.isdigit() or ch == ".":
            cur += ch
            continue
        if cur:
            try:
                out.append(float(cur))
            except ValueError:
                pass
            cur = ""
            if len(out) >= n:
                return out
    if cur and len(out) < n:
        try:
            out.append(float(cur))
        except ValueError:
            pass
    return out


def parse_timings(s):
    """llama-tts 收尾会打 'timings: prompt eval 0.12s + generation 0.69s + vocoder 0.27s = total 5.3s'。"""
    s = s or ""
    k = s.find("prompt eval ")
    if k < 0:
        return {}
    f = _floats(s[k + len("prompt eval "):], 4)
    if len(f) < 4:
        return {}
    return {"prompt_s": f[0], "gen_s": f[1], "vocoder_s": f[2], "synth_s": f[3]}


def _read_pcm(path):
    """wav -> (pcm bytes int16 mono, sr)。多声道下混，位深不是 16 就报错。"""
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        ch = w.getnchannels()
        sw = w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise RuntimeError("llama-tts 给了 %d bit 的 wav，只认 16 bit" % (sw * 8))
    if ch > 1:
        a = array.array("h")
        a.frombytes(raw)
        mono = array.array("h", [int(sum(a[i:i + ch]) / ch)
                                 for i in range(0, len(a) - ch + 1, ch)])
        raw = mono.tobytes()
    return raw, sr


SRV_PORT = 9933
_srv_lock = threading.Lock()
_srv = {"proc": None, "port": 0, "t0": 0.0, "load_ms": 0.0, "reqs": 0, "err": "", "warm": False}
# 「现在还该不该有服务」：载入要 3–33 s，用户在载入途中切回云端时，
# 光靠 proc 判生死会漏——那一刻 proc 可能还没建出来，于是服务在切回云端之后
# 才起来，谁也不会再去关它（2.6 GB 显存就这么被占着）。
_srv["want"] = False
_ref_cache = {}


def server_exe(cfg):
    """llama-server.exe：跟 llama-tts.exe 同目录（同一个 llama.cpp 构建）。"""
    c = cfg if hasattr(cfg, "get") else {}
    p = str(c.get("tts_local_server_exe") or "").strip()
    if p and os.path.isfile(p):
        return p
    tts = exe_path(c)
    if tts:
        cand = os.path.join(os.path.dirname(tts), "llama-server.exe")
        if os.path.isfile(cand):
            return cand
    return shutil.which("llama-server") or ""


def server_args(cfg, port=None):
    """常驻服务的启动参数。ctx 至少 2048：一句话的音频码比文本长得多。"""
    c = cfg if hasattr(cfg, "get") else {}
    exe = server_exe(c)
    model, mmproj = _ggufs(c)
    ctx = max(2048, int(c.get("tts_local_ctx") or LEAN_CTX))
    ub = int(c.get("tts_local_ub") or LEAN_UB)
    ngl = int(c.get("tts_local_ngl") or 99)
    port = int(port or c.get("tts_local_port") or SRV_PORT)
    return [exe, "-m", model, "-mm", mmproj, "-ngl", str(ngl), "-c", str(ctx),
            "-ub", str(ub), "-fa", "on", "--host", "127.0.0.1", "--port", str(port),
            "-np", "1", "--no-webui"]


def _http(port, method, path, payload=None, timeout=5.0):
    import http.client
    import json as _json
    body = None
    hdr = {}
    if payload is not None:
        body = _json.dumps(payload, ensure_ascii=False).encode("utf-8")
        hdr["Content-Type"] = "application/json"
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=timeout)
    conn.request(method, path, body=body, headers=hdr)
    return conn, conn.getresponse()


def _ref_b64(cfg):
    """参考样本的 base64（按 mtime 缓存：每句都读 300 KB 太浪费）。"""
    ref, reftext = ref_pair(cfg)
    if not ref or not os.path.isfile(ref):
        return "", ""
    st = os.stat(ref)
    key = (ref, int(st.st_mtime), st.st_size)
    hit = _ref_cache.get("k")
    if hit != key:
        import base64
        with open(ref, "rb") as fh:
            _ref_cache["b"] = base64.b64encode(fh.read()).decode("ascii")
        _ref_cache["k"] = key
    return _ref_cache["b"], reftext


def server_up(cfg, timeout=1.5):
    c = cfg if hasattr(cfg, "get") else {}
    port = int(c.get("tts_local_port") or SRV_PORT)
    try:
        conn, r = _http(port, "GET", "/health", None, timeout)
        body = r.read()
        conn.close()
        return r.status == 200 and b"ok" in body
    except Exception:
        return False


def server_status(cfg=None):
    """常驻服务活着吗。proc 不在手上（后端重启过、服务成了孤儿）就按端口探一次认领。"""
    c = cfg if hasattr(cfg, "get") else {}
    proc = _srv.get("proc")
    alive = bool(proc is not None and proc.poll() is None)
    adopted = False
    if not alive and server_up(c, timeout=0.3):
        alive = adopted = True           # 端口上真有服务：算活着，但 pid 不知道
    return {"up": alive, "port": int(_srv.get("port") or (c.get("tts_local_port") or SRV_PORT)),
            "load_ms": round(float(_srv.get("load_ms") or 0.0), 1),
            "reqs": int(_srv.get("reqs") or 0), "warm": bool(_srv.get("warm")),
            "pid": (proc.pid if (alive and proc is not None) else 0),
            "adopted": adopted, "err": str(_srv.get("err") or "")[:300]}


def server_start(cfg, log=None, wait=None):
    """拉起常驻 llama-server 并等它真能说话。载入只付这一次（实测 3.3–4.7 s）。"""
    import subprocess
    log = log or util.log
    c = cfg if hasattr(cfg, "get") else {}
    st = status(c)
    if not st["ok"]:
        raise RuntimeError(st.get("why") or "本地 TTS 还没配齐")
    if not st["fits"]:
        raise RuntimeError(st.get("why") or "显存不够")
    _srv["want"] = True                  # 从现在起「该有服务」，server_stop 会把它翻成 False
    with _srv_lock:
        if not _srv.get("want"):
            raise RuntimeError("引擎已切回云端，不起服务了")
        if server_up(c):
            return server_status(c)
        proc = _srv.get("proc")
        if proc is not None and proc.poll() is None:      # 上一条还活着但还没就绪
            pass
        else:
            dead = _srv_log_path()
            fh = open(dead, "ab")
            args = server_args(c)
            env = dict(os.environ)
            env["PATH"] = os.path.dirname(args[0]) + os.pathsep + env.get("PATH", "")
            flags = 0
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                flags = subprocess.CREATE_NO_WINDOW
            t0 = time.time()
            try:
                proc = subprocess.Popen(args, stdout=fh, stderr=subprocess.STDOUT, env=env,
                                        cwd=os.path.dirname(args[0]) or None,
                                        stdin=subprocess.DEVNULL, creationflags=flags)
            finally:
                fh.close()
            _srv.update({"proc": proc, "port": int(c.get("tts_local_port") or SRV_PORT),
                         "t0": t0, "load_ms": 0.0, "reqs": 0, "err": "", "warm": False})
        deadline = time.time() + float(wait or 120.0)
        while time.time() < deadline:
            if not _srv.get("want"):        # 载入途中被切回云端：当场撤掉，别留孤儿占显存
                try:
                    proc.kill()
                except Exception:           # noqa: BLE001
                    pass
                _srv.update({"proc": None, "warm": False, "load_ms": 0.0})
                log("本地 TTS 常驻服务已停（载入途中切回云端，显存还回去了）", "info", "tts")
                raise RuntimeError("引擎已切回云端，服务撤掉了")
            if proc.poll() is not None:
                _srv["err"] = "服务进程退出了（看 %s）" % os.path.basename(_srv_log_path())
                raise RuntimeError(_srv["err"])
            if server_up(c):
                _srv["load_ms"] = (time.time() - float(_srv.get("t0") or time.time())) * 1000.0
                break
            time.sleep(0.3)
        else:
            _srv["err"] = "服务 120 s 没就绪（看 %s）" % os.path.basename(_srv_log_path())
            raise RuntimeError(_srv["err"])
    if not _srv.get("want"):
        raise RuntimeError("引擎已切回云端，服务撤掉了")
    try:                                # 预热一次：把 mtmd 图与解码器建好（3.0 s），别让第一句背
        server_speak(c, "テスト。", "ja", timeout=120.0, warm=True)
        _srv["warm"] = True
    except Exception as e:              # noqa: BLE001
        _srv["err"] = "预热失败：" + str(e)[:200]
    log("本地 TTS 常驻服务就绪：端口 %s，载入 %.1f s" % (
        _srv.get("port"), float(_srv.get("load_ms") or 0) / 1000.0), "info", "tts")
    return server_status(c)


def _pid_on_port(port, text=None):
    """谁在听这个端口（netstat 解析）。后端重启过就会用到：服务成了孤儿，只能按端口找。"""
    if text is None:
        try:
            p = subprocess.run(["netstat", "-ano", "-p", "tcp"], capture_output=True,
                               timeout=8.0)
            text = (p.stdout or b"").decode("utf-8", "replace")
        except Exception:               # noqa: BLE001
            return 0
    want = ":%d" % int(port)
    for ln in text.splitlines():
        parts = ln.split()
        if len(parts) < 5 or parts[0].upper() != "TCP":
            continue
        if not parts[1].endswith(want) or parts[3].upper() != "LISTENING":
            continue
        try:
            return int(parts[4])
        except ValueError:
            continue
    return 0


def server_stop(log=None):
    """停掉常驻服务（切回云端时把 2.6 GB 显存还回去）。"""
    log = log or util.log
    _srv["want"] = False                 # 先表态：正在 server_start 里等就绪的线程会自己撤
    proc = _srv.get("proc")
    port = int(_srv.get("port") or SRV_PORT)
    _srv.update({"proc": None, "reqs": 0, "warm": False, "load_ms": 0.0})
    stopped = False
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=10)
            stopped = True
        except Exception:               # noqa: BLE001
            try:
                proc.kill()
                stopped = True
            except Exception:           # noqa: BLE001
                pass
    if not stopped:                     # 孤儿（后端重启过）：按端口找 pid 收掉
        pid = _pid_on_port(port)
        if pid:
            try:
                subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True,
                               timeout=10.0)
                stopped = True
            except Exception:           # noqa: BLE001
                pass
    if stopped:
        log("本地 TTS 常驻服务已停（显存还回去了）", "info", "tts")
    return {"up": False, "stopped": stopped}


def _srv_log_path():
    d = getattr(_paths, "LOG_DIR", None) or os.path.join(_paths.OUT, "logs")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:                   # noqa: BLE001
        pass
    return os.path.join(d, "tts-server.log")


def _even_pieces(read):
    r"""把任意分块的字节流切成「偶数长度」的段。

    踩过：HTTP/流式的分块边界会劈开一个 int16 采样，下游 np.frombuffer 立刻
    ValueError('buffer size must be a multiple of element size')，整句不出声。
    这里留 1 个字节到下段，落单的半个采样最后直接丢掉（听不出来）。
    """
    carry = b""
    while True:
        b = read()
        if not b:
            break
        piece = carry + b
        if len(piece) & 1:
            carry, piece = piece[-1:], piece[:-1]
        else:
            carry = b""
        if piece:
            yield piece


def server_speak(cfg, text, lang="ja", on_chunk=None, timeout=None, warm=False):
    """走常驻服务合成：pcm16 流式。返回 (pcm, info)，info 带首包 ttfa_s。"""
    c = cfg if hasattr(cfg, "get") else {}
    if not server_up(c):
        server_start(c)
    port = int(c.get("tts_local_port") or SRV_PORT)
    ref_b64, reftext = _ref_b64(c)
    payload = {"input": str(text), "lang": (lang or "ja")[:5], "response_format": "pcm16",
               "stream": True}
    if ref_b64:
        payload["speaker_ref_b64"] = ref_b64
        if reftext:
            payload["speaker_ref_text"] = reftext
    timeout = float(timeout or c.get("tts_local_timeout") or 90.0)
    t0 = time.time()
    conn, r = _http(port, "POST", "/tts", payload, timeout=timeout)
    if r.status != 200:
        msg = r.read()[:400].decode("utf-8", "replace")
        conn.close()
        raise RuntimeError("常驻服务合成失败 HTTP %s：%s" % (r.status, msg))
    sr = 24000
    ctype = r.getheader("Content-Type") or ""
    for part in ctype.split(";"):
        part = part.strip()
        if part.startswith("rate="):
            try:
                sr = int(part[5:])
            except ValueError:
                pass
    buf = bytearray()
    ttfa = None
    chunks = 0
    read = (lambda: r.read1(65536)) if hasattr(r, "read1") else (lambda: r.read(65536))
    for piece in _even_pieces(read):
        if ttfa is None:
            ttfa = time.time() - t0
        chunks += 1
        buf += piece
        if on_chunk is not None and not warm:
            try:
                on_chunk(piece)
            except Exception:           # noqa: BLE001
                pass
    conn.close()
    ms = (time.time() - t0) * 1000.0
    pcm = bytes(buf)
    if not warm:
        _srv["reqs"] = int(_srv.get("reqs") or 0) + 1
    info = {"ms": round(ms, 1), "audio_s": round(len(pcm) / 2.0 / sr, 2), "sr": sr,
            "engine": "local-server", "ttfa_s": round(ttfa, 3) if ttfa else None,
            "chunks": chunks, "ref": os.path.basename(ref_pair(c)[0] or "")}
    if warm:
        return pcm, info
    _last.clear()
    _last.update(info)
    return pcm, info


def speak_stream(cfg, text, lang="ja", timeout=None):
    """给 Synth.stream() 用：边到边吐 PCM 块（服务端其实整句算完才回，但接口留着不阻塞）。"""
    import queue
    q = queue.Queue()
    box = {}

    def worker():
        try:
            server_speak(cfg, text, lang, on_chunk=lambda b: q.put(b), timeout=timeout)
            q.put(None)
        except Exception as e:          # noqa: BLE001
            box["err"] = e
            q.put(None)

    th = threading.Thread(target=worker, name="tts-local-stream", daemon=True)
    th.start()
    while True:
        item = q.get()
        if item is None:
            break
        yield item
    if box.get("err") is not None:
        raise box["err"]

def synth(cfg, text, lang="ja", log=None, timeout=None):
    """整段合成。返回 (pcm int16 mono 24k, info)。含载入约 5 s，但一分钱不花。"""
    log = log or util.log
    c = cfg if hasattr(cfg, "get") else {}
    text = util.clean_translation(util.strip_anno(str(text or ""))).strip()
    if not text:
        raise ValueError("空文本不给合成")
    st = status(c)
    if not st["ok"]:
        raise RuntimeError(st.get("why") or "本地 TTS 还没配齐")
    if not st["fits"]:
        raise RuntimeError(st.get("why") or "显存不够")
    timeout = float(timeout or c.get("tts_local_timeout") or 90.0)
    if c.get("tts_local_server", True):          # 常驻服务：模型只载入一次（默认路线）
        try:
            pcm, info = server_speak(c, text, lang, timeout=timeout)
            info["ref"] = os.path.basename(st["ref"] or "")
            log("本地合成（常驻）%s：音频 %.2f s，全程 %.2f s（首包 %.2f s）" % (
                info["ref"] or "默认音色", info["audio_s"], info["ms"] / 1000.0,
                info.get("ttfa_s") or 0.0), "info", "tts")
            return pcm, info
        except Exception as e:                  # noqa: BLE001
            log("常驻服务没合成出来（%s），改用一次性进程" % str(e)[:160], "warn", "tts")
    if not _lock.acquire(timeout=0.2):
        raise RuntimeError("本地合成正在跑另一句：一次只能开一个进程（2.6 GB 显存）")
    tmp = tempfile.mkdtemp(prefix="vrdub-tts-")
    out = os.path.join(tmp, "out.wav")
    try:
        cmd = build_cmd(c, text, lang, out)
        env = dict(os.environ)
        env["PATH"] = os.path.dirname(cmd[0]) + os.pathsep + env.get("PATH", "")
        t0 = time.time()
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            raise RuntimeError("本地合成超时（%.0f s）：光载入就要 5 s，慢的话把 tts_local_timeout 调大" % timeout)
        ms = (time.time() - t0) * 1000.0
        tail = (p.stdout or b"").decode("utf-8", "replace") + (p.stderr or b"").decode("utf-8", "replace")
        if p.returncode != 0 or not os.path.isfile(out):
            lines = tail.strip().splitlines() or [""]
            raise RuntimeError("llama-tts 退出码 %s：%s" % (p.returncode, lines[-1][:200]))
        pcm, sr = _read_pcm(out)
        tm = parse_timings(tail)
        info = {"ms": round(ms, 1), "audio_s": round(len(pcm) / 2.0 / sr, 2), "sr": sr,
                "engine": "local", "ref": os.path.basename(st["ref"] or ""),
                "synth_s": tm.get("synth_s"), "gen_s": tm.get("gen_s"),
                "vocoder_s": tm.get("vocoder_s")}
        _last.clear()
        _last.update(info)
        log("本地合成 %s：音频 %.2f s，生成 %.2f s + vocoder %.2f s，全程 %.1f s" % (
            info["ref"] or "默认音色", info["audio_s"], info["gen_s"] or 0,
            info["vocoder_s"] or 0, ms / 1000.0), "info", "tts")
        return pcm, info
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        _lock.release()


def set_ref(cfg, path, text=""):
    """把一条样本装成克隆参考：复制进用户目录 config/voice/ref.wav（不动原文件）。"""
    src = str(path or "").strip()
    if not os.path.isfile(src):
        raise RuntimeError("样本不存在：" + src)
    if not src.lower().endswith(".wav"):
        raise RuntimeError("只收 16 bit wav（语料目录里那条就是）")
    secs = _secs(src)
    if secs < 3.0:
        raise RuntimeError("样本只有 %.1f s：克隆至少 3 s，10–20 s 最稳" % secs)
    d = os.path.join(getattr(_paths, "CONFIG_DIR", _root()), "voice")
    os.makedirs(d, exist_ok=True)
    dst = os.path.join(d, "ref.wav")
    shutil.copyfile(src, dst)
    txt = str(text or "").strip()
    if txt:
        with open(os.path.join(d, "ref.txt"), "w", encoding="utf-8") as fh:
            fh.write(txt)
    return {"ref": dst, "secs": secs, "text": txt}
