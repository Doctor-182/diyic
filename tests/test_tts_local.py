# -*- coding: utf-8 -*-
r"""离线验证本地 TTS 档（vrdub/engines/tts/local.py + vrdub/engines/tts/cloud.py 的分流）。

不碰显卡、不载模型、不花钱：subprocess.run / vram / 路径全换成假的。

  1. build_cmd 必须带精简参数（-c 1024 -ub 128 -fa on）与克隆参考
  2. parse_timings 能从日志尾巴里读出 prompt/gen/vocoder/total
  3. _read_pcm：多声道下混、非 16 bit 直接拒
  4. status：缺 exe / 缺模型 / 缺参考样本 各报各的
  5. status：显存不够时说清楚要多少、还剩多少
  6. synth：跑通一次 → 拿到 pcm 与耗时，锁自动放开（能连跑第二次）
  7. synth：没配齐就拒，一个进程都不起
  8. Synth.stream：本地档一次吐整段；本地失败自动退回云端
  9. set_ref：<3 s 的样本拒收；正常样本复制进 config/voice/ref.wav
 10. 常驻服务：合成走服务、边到边吐块、服务挂了退回一次性进程（不哑）
 11. 流式分块劈开采样：_even_pieces 对齐 + pcm16_to_float 容奇数长度
 12. 载入途中切回云端：想启动的那个线程自己把刚拉起的进程撤掉（不留孤儿占显存）

用法：python -m tests.test_tts_local
"""
import os
import sys
import tempfile
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import vrdub.engines.tts.cloud as ttsmod
import vrdub.engines.tts.local as tl

RES = []
TMP = tempfile.mkdtemp(prefix="vrdub-tl-test-")


def ok(name, cond, extra=""):
    RES.append(bool(cond))
    print(("  ok  " if cond else "  FAIL") + "  " + name + (("  " + str(extra)) if extra else ""))


def say(text):
    open(os.path.join(TMP, "ref.txt"), "w", encoding="utf-8").write(text)
    return os.path.join(TMP, "ref.txt")


def make_wav(path, secs=4.0, sr=16000, ch=1, sw=2):
    with wave.open(path, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(sw)
        w.setframerate(sr)
        w.writeframes(b"\x00\x00" * int(sr * secs) * ch)
    return path


class FakeCfg(dict):
    def all(self):
        return dict(self)


TOUCHED = []


def patch(exe=None, model=None, mmproj=None, ref=None, reftext="", free=6000, miss_vram=False):
    """把探路的四个函数换成假的，并记下改动以便复原。"""
    def _exe(cfg=None):
        return exe if exe is not None else ""

    def _gg(cfg=None):
        return (model or "", mmproj or "")

    def _ref(cfg=None):
        return (ref or "", reftext)

    TOUCHED.append(("exe_path", tl.exe_path))
    TOUCHED.append(("_ggufs", tl._ggufs))
    TOUCHED.append(("ref_pair", tl.ref_pair))
    TOUCHED.append(("vram.probe", tl.vram.probe))
    TOUCHED.append(("server_up", tl.server_up))       # 默认「服务没起」，别受本机真服务影响
    tl.exe_path = _exe
    tl._ggufs = _gg
    tl.ref_pair = _ref
    tl.server_up = lambda cfg=None, timeout=1.5: False
    tl.vram.probe = lambda: ({"ok": False, "err": "no nvidia-smi"} if miss_vram
                             else {"ok": True, "total_mb": 8151, "used_mb": 8151 - free, "free_mb": free})


def unpatch():
    while TOUCHED:
        name, fn = TOUCHED.pop()
        if "." in name:
            obj, attr = name.split(".")
            setattr(getattr(tl, obj), attr, fn)
        else:
            setattr(tl, name, fn)


REF = make_wav(os.path.join(TMP, "ref.wav"), 4.0)
SHORT = make_wav(os.path.join(TMP, "short.wav"), 1.2)
MODEL = os.path.join(TMP, "bb.gguf")
MMPROJ = os.path.join(TMP, "mmproj.gguf")
for p in (MODEL, MMPROJ):
    open(p, "wb").write(b"x")
EXE = make_wav(os.path.join(TMP, "llama-tts.exe"), 0.1)   # 只要是个存在的文件
say("这是参考样本说的话")

# ---------------------------------------------------------------- 1
patch(EXE, MODEL, MMPROJ, REF, "这是参考样本说的话")
cfg = FakeCfg({"tts_engine": "local", "tts_local_ctx": 1024, "tts_local_ub": 128,
               "tts_local_ngl": 99, "tts_local_server": False})   # 常驻服务另在 §10 单独测
cmd = tl.build_cmd(cfg, "こんにちは", "ja", os.path.join(TMP, "o.wav"))
ok("build_cmd 带精简参数", "-c" in cmd and cmd[cmd.index("-c") + 1] == "1024"
   and cmd[cmd.index("-ub") + 1] == "128" and cmd[cmd.index("-fa") + 1] == "on")
ok("build_cmd 带克隆参考", "--tts-speaker-file" in cmd
   and cmd[cmd.index("--tts-speaker-file") + 1] == REF)
ok("build_cmd 带参考文本与语种", "--tts-speaker-text" in cmd
   and cmd[cmd.index("--tts-lang") + 1] == "ja")

# ---------------------------------------------------------------- 2
tm = tl.parse_timings("... timings: prompt eval 0.12s + generation 0.69s + vocoder 0.27s = total 5.31s")
ok("parse_timings 读得出来", tm.get("gen_s") == 0.69 and tm.get("vocoder_s") == 0.27
   and tm.get("synth_s") == 5.31, tm)
ok("parse_timings 没这行就空", tl.parse_timings("nothing here") == {})

# ---------------------------------------------------------------- 3
stereo = make_wav(os.path.join(TMP, "st.wav"), 1.0, 24000, ch=2)
pcm, sr = tl._read_pcm(stereo)
ok("多声道下混成单声道", sr == 24000 and len(pcm) == 24000 * 2, (sr, len(pcm)))
deep = make_wav(os.path.join(TMP, "d8.wav"), 0.2, 24000, ch=1, sw=1)
try:
    tl._read_pcm(deep)
    ok("非 16 bit 要拒", False)
except RuntimeError as e:
    ok("非 16 bit 要拒", "16 bit" in str(e))

# ---------------------------------------------------------------- 4
st = tl.status(cfg)
ok("status 齐全就 ok", st["ok"] and st["fits"], st.get("why"))
patch("", MODEL, MMPROJ, REF, "x")
st = tl.status(cfg)
ok("status 缺 exe 要说出来", (not st["ok"]) and "llama-tts.exe" in st["why"], st.get("why"))
patch(EXE, MODEL, MMPROJ, "", "x")
st = tl.status(cfg)
ok("status 缺参考样本要说出来", (not st["ok"]) and "参考音色" in st["why"], st.get("why"))
patch(EXE, MODEL, MMPROJ, REF, "")
st = tl.status(cfg)
ok("status 缺参考文本要说出来", (not st["ok"]) and "reftext" in st["why"], st.get("why"))

# ---------------------------------------------------------------- 5
patch(EXE, MODEL, MMPROJ, REF, "这是参考样本说的话", free=900)
st = tl.status(cfg)
ok("status 显存不够要拒", st["ok"] and (not st["fits"]) and "MiB" in st["why"], st.get("why"))

# ---------------------------------------------------------------- 6
patch(EXE, MODEL, MMPROJ, REF, "这是参考样本说的话", free=6000)
RAN = []


class FakeRun:
    def __init__(self, rc=0, wav=True):
        self.rc = rc
        self.wav = wav
        self.n = 0

    def __call__(self, cmd, capture_output=True, timeout=None, env=None):
        self.n += 1
        RAN.append(list(cmd))
        if self.wav:
            out = cmd[cmd.index("-o") + 1]
            make_wav(out, 0.5, 24000)
        class P:
            returncode = self.rc
            stdout = b""
            stderr = ("llama: ... timings: prompt eval 0.10s + generation 0.40s "
                      "+ vocoder 0.20s = total 5.0s").encode()
        return P()


real_run = tl.subprocess.run
tl.subprocess.run = FakeRun()
pcm, info = tl.synth(cfg, "こんにちは", "ja")
ok("synth 跑通拿到 pcm", len(pcm) == 12000 * 2 and info["engine"] == "local", (len(pcm), info.get("ms")))
ok("synth 读出 timings", info["gen_s"] == 0.40 and info["vocoder_s"] == 0.20, info)
pcm2, info2 = tl.synth(cfg, "おはよう", "ja")
ok("锁放开后能连跑第二次", len(pcm2) > 0 and len(RAN) == 2)

tl.subprocess.run = FakeRun(rc=3, wav=False)
try:
    tl.synth(cfg, "だめ", "ja")
    ok("退出码非 0 要抛", False)
except RuntimeError as e:
    ok("退出码非 0 要抛", "退出码 3" in str(e), str(e)[:60])
tl.subprocess.run = real_run

# ---------------------------------------------------------------- 7
patch(EXE, MODEL, MMPROJ, "", "")
RAN.clear()
try:
    tl.synth(cfg, "こんにちは", "ja")
    ok("没配齐就拒", False)
except RuntimeError as e:
    ok("没配齐就拒且不起进程", "参考音色" in str(e) and not RAN, str(e)[:60])

# ---------------------------------------------------------------- 8
class FakeNet:
    def __init__(self):
        self.calls = 0

    def stream(self, path, body, timeout=None, extra=None):
        self.calls += 1
        import base64
        import json
        yield (b"data: " + json.dumps({"output": {"audio": {
            "data": base64.b64encode(b"\x01\x00" * 100).decode()}}}).encode() + b"\n")


patch(EXE, MODEL, MMPROJ, REF, "这是参考样本说的话", free=6000)
tl.subprocess.run = FakeRun()
syn = ttsmod.Synth(FakeCfg({"tts_engine": "local", "tts_local_server": False}), FakeNet())
ok("Synth.engine 认出本地档", syn.engine() == "local")
chunks = list(syn.stream("こんにちは", "t3", "ja"))
ok("本地档一次吐整段", len(chunks) == 1 and len(chunks[0]) == 12000 * 2, len(chunks))

real_synth = tl.synth


def boom(*a, **kw):
    raise RuntimeError("显存炸了")


tl.synth = boom
net = FakeNet()
syn2 = ttsmod.Synth(FakeCfg({"tts_engine": "local", "tts_local_server": False}), net)
chunks = list(syn2.stream("こんにちは", "t3", "ja"))
ok("本地失败自动退回云端", net.calls == 1 and chunks and chunks[0] == b"\x01\x00" * 100)
tl.synth = real_synth
tl.subprocess.run = real_run

# ---------------------------------------------------------------- 9
patch(EXE, MODEL, MMPROJ, REF, "这是参考样本说的话", free=6000)
import vrdub.paths as pathsmod
old_cfg_dir = tl._paths.CONFIG_DIR if hasattr(tl._paths, "CONFIG_DIR") else None
V = os.path.join(TMP, "user")
os.makedirs(os.path.join(V, "config"), exist_ok=True)
real_cd = tl._paths.CONFIG_DIR
tl._paths.CONFIG_DIR = os.path.join(V, "config")
try:
    r = tl.set_ref(cfg, REF, "这是参考样本说的话")
    ok("set_ref 复制进用户目录", os.path.isfile(r["ref"]) and r["ref"].endswith("ref.wav"), r["ref"])
    ok("set_ref 写了参考文本", open(os.path.join(V, "config", "voice", "ref.txt"),
                                    encoding="utf-8").read().strip() == "这是参考样本说的话")
    try:
        tl.set_ref(cfg, SHORT, "x")
        ok("过短的样本要拒", False)
    except RuntimeError as e:
        ok("过短的样本要拒", "3 s" in str(e), str(e)[:40])
finally:
    tl._paths.CONFIG_DIR = real_cd


# ---------------------------------------------------------------- 10 常驻服务（llama-server）
# 真机口径：启动载入 3.3–4.7 s 只付一次，之后 /tts 每句 1.15/2.86/3.43 s（见 docs 与 CHANGELOG）。
patch(EXE, MODEL, MMPROJ, REF, "这是参考样本说的话", free=6000)
srv_cfg = FakeCfg({"tts_engine": "local", "tts_local_server": True})
SEEN = []


def fake_speak(cfg, text, lang="ja", on_chunk=None, timeout=None, warm=False):
    SEEN.append({"text": text, "lang": lang, "warm": warm})
    pcm = b"\x02\x00" * 24000
    if on_chunk is not None and not warm:
        on_chunk(pcm[:24000])
        on_chunk(pcm[24000:])
    return pcm, {"ms": 1150.0, "audio_s": 1.0, "sr": 24000, "engine": "local-server",
                 "ttfa_s": 1.14, "chunks": 2, "ref": "ref.wav"}


RAN.clear()
real_speak, real_stream = tl.server_speak, tl.speak_stream
tl.server_speak = fake_speak
tl.speak_stream = lambda cfg, text, lang="ja", timeout=None: iter([b"\x02\x00" * 12000,
                                                                  b"\x02\x00" * 12000])

pcm, info = tl.synth(srv_cfg, "こんにちは", "ja")
ok("常驻合成走服务并标 engine", info.get("engine") == "local-server" and len(pcm) == 48000,
   (info.get("engine"), len(pcm)))
ok("常驻合成不建一次性进程", not RAN)
chunks = list(ttsmod.Synth(srv_cfg, FakeNet()).stream("こんにちは", "t3", "ja"))
ok("常驻档边到边吐块", len(chunks) == 2 and len(chunks[0]) == 24000, len(chunks))


def boom_speak(*a, **kw):
    raise RuntimeError("服务没起来")


tl.server_speak = boom_speak
tl.speak_stream = real_stream
RAN.clear()
tl.subprocess.run = FakeRun()          # 退回一次性进程时别再真起 exe
pcm, info = tl.synth(srv_cfg, "こんにちは", "ja")
ok("服务挂了退回一次性进程", info.get("engine") == "local" and len(RAN) == 1, info.get("engine"))

net2 = FakeNet()
chunks = list(ttsmod.Synth(srv_cfg, net2).stream("こんにちは", "t3", "ja"))
# 服务挂了先退回一次性进程（本地），本地也挂才走云端——这里本地能出，所以 net 不该被调。
ok("服务挂了 Synth.stream 也不哑", bool(chunks) and net2.calls == 0, (net2.calls, len(chunks)))
tl.server_speak = real_speak
tl.subprocess.run = real_run

# 状态行要能说出「没起」——前端靠这个提示每句会多 4.6 s
tl.server_up = lambda cfg=None, timeout=1.5: False
sst = tl.server_status(FakeCfg({}))
ok("server_status 没起时 up=False", sst["up"] is False and sst["port"] == tl.SRV_PORT, sst)
tl.server_up = lambda cfg=None, timeout=1.5: True
sst = tl.server_status(FakeCfg({"tts_local_port": 9933}))
ok("孤儿服务按端口认领", sst["up"] is True and sst["adopted"] is True, sst)
NETSTAT = """
  TCP    127.0.0.1:8899         0.0.0.0:0              LISTENING       4321
  TCP    127.0.0.1:9933         0.0.0.0:0              LISTENING       23548
  TCP    127.0.0.1:9933         127.0.0.1:52100        ESTABLISHED     23548
"""
ok("按端口找 pid", tl._pid_on_port(9933, NETSTAT) == 23548, tl._pid_on_port(9933, NETSTAT))
ok("不存在的端口返回 0", tl._pid_on_port(9934, NETSTAT) == 0)
ok("只认 LISTENING", tl._pid_on_port(52100, NETSTAT) == 0)


# ---------------------------------------------------------------- 11 流式分块会劈开采样（真机踩过）
import numpy as np
from vrdub import util as _util
odd = b"\x01\x00\x02"                       # 3 字节 = 一个半采样
f = _util.pcm16_to_float(odd)
ok("pcm16_to_float 容奇数长度", f.shape[0] == 1 and abs(float(f[0]) - 1 / 32768.0) < 1e-9, f)
ok("偶数长度照常", _util.pcm16_to_float(b"\x01\x00\x02\x00").shape[0] == 2)


def _reader_from(parts):
    it = iter(parts)
    return lambda: next(it, b"")


got = list(tl._even_pieces(_reader_from([b"\x01", b"\x00\x03", b"\x00\x05\x00"])))
ok("_even_pieces 每段都是偶数长", all(len(x) % 2 == 0 for x in got)
   and b"".join(got) == b"\x01\x00\x03\x00\x05\x00", got)
got2 = list(tl._even_pieces(_reader_from([b"\x01", b"\x00\x03"])))   # 总长 3 → 半个采样丢掉
ok("_even_pieces 丢掉落单的半采样", b"".join(got2) == b"\x01\x00", got2)


# ---------------------------------------------------------------- 12 载入途中切回云端：服务必须当场撤
import threading as _th

_fake = {"kill": 0, "poll": 0}


class _FakeProc(object):
    pid = 4242

    def poll(self):
        _fake["poll"] += 1
        return None                      # 一直活着，模拟载入中

    def kill(self):
        _fake["kill"] += 1

    def terminate(self):
        _fake["kill"] += 1

    def wait(self, timeout=None):
        return 0


patch(exe=os.path.join(TMP, "llama-tts.exe"), model=MODEL, mmproj=MMPROJ, ref=REF,
      reftext="テスト用の参照テキスト", free=6000)
_cfg = FakeCfg({"tts_local_port": 9933})
tl._srv.update({"proc": None, "want": False, "port": 9933, "t0": 0.0, "load_ms": 0.0})
_orig_popen = tl.subprocess.Popen
_orig_args = tl.server_args
_orig_sleep = tl.time.sleep
tl.subprocess.Popen = lambda *a, **k: _FakeProc()
tl.server_args = lambda cfg=None, port=None: ["x"]
tl.time.sleep = lambda s: None        # 别真睡 0.3 s
_err = []


def _run():
    try:
        tl.server_start(_cfg, log=lambda *a, **k: None, wait=6.0)
    except Exception as e:              # noqa: BLE001
        _err.append(str(e))


_t = _th.Thread(target=_run)
_t.start()
_th.Event().wait(0.15)
tl._srv["want"] = False               # 用户就在这一刻切回云端
_t.join(5.0)
tl.subprocess.Popen = _orig_popen
tl.server_args = _orig_args
tl.time.sleep = _orig_sleep
ok("载入途中切回云端 → 报错退出", bool(_err) and "切回云端" in _err[0], _err[:1])
ok("载入途中切回云端 → 进程被 kill", _fake["kill"] >= 1, _fake)
ok("载入途中切回云端 → _srv 不留 proc", tl._srv.get("proc") is None and tl._srv.get("want") is False)
ok("排队请求不会看到半死的服务", tl.server_status(_cfg)["up"] is False)
unpatch()

print("RESULT:", "ALL PASS" if all(RES) else "FAILED %d/%d" % (RES.count(False), len(RES)))
