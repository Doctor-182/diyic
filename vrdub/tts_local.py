# -*- coding: utf-8 -*-
r"""本地 TTS：Qwen3-TTS 1.7B（llama.cpp 的 llama-tts.exe，CUDA，精简参数）。

为什么是它：跨语种音色克隆（中文样本说日语）实测回听 CER 0%、声纹余弦最高 0.86，
1.7B-Q4_K_M + Q8 mmproj 权重只 1.24 GB。

★ 两条硬事实（别踩）：
  1. 默认参数慢到不能用（0.03× 实时）：vocoder 一项 8.8 s。必须带 -c 1024 -ub 128 -fa on，
     同一句 vocoder 0.35 s、整体 1.1–1.3× 实时。
  2. llama-server 不支持 --tts-speaker-file（server 只有 --tts-voice），所以「克隆音色」
     只能走 CLI：每句一个新进程，载入约 5 s。A 链实时仍用云端，本地档适合打一句/预合成。

显存地板（nvidia-smi 实测净增）：精简参数 2587 MiB；把 vocoder 挪 CPU 1588 MiB（慢 3 倍）。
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

from . import paths as _paths
from . import util
from . import vram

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
    fits = (free < 0) or (free >= NEED_MB + keep)
    out = {"engine": str(c.get("tts_engine") or "cloud"),
           "ok": not miss, "miss": miss,
           "exe": exe, "model": model, "mmproj": mmproj,
           "ref": ref, "ref_secs": _secs(ref) if (ref and os.path.isfile(ref)) else 0.0,
           "reftext": reftext[:60],
           "need_mb": NEED_MB, "free_mb": free, "fits": fits,
           "vram": v, "last": dict(_last)}
    if miss:
        out["why"] = miss[0]
    elif not fits:
        out["why"] = ("显存不够：要 %d MiB（另留 %d），现在只剩 %d MiB —— 把识别档切成 sv（0 显存），"
                      "或关掉 VRChat 再试" % (NEED_MB, keep, free))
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
