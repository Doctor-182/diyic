# -*- coding: utf-8 -*-
r"""真值表：悬浮球「长按说话」（api_ptt）。

这条路只要**文字**，不翻译不出声不发框；它要能在 CapsLock 闭麦（mic_on=false）时照常录，
所以 mic_on 在下面每个用例里都是 False，能不能出字跟它无关。
麦克风与识别引擎全假掉：不碰声卡、不联网、不花钱。

跑法：python -m tests.test_ptt
"""
import collections
import time

import numpy as np

import vrdub.audio.io as audio
from vrdub.app import App


class FakeCfg(dict):
    def all(self):
        return dict(self)


class FakeASR:
    def __init__(self, out="今天有点晚了", engine="qwen17", ms=321.0, fail=False):
        self.calls = []
        self.out = out
        self.engine = engine
        self.ms = ms
        self.fail = fail

    def transcribe_fast(self, pcm16, lang="auto", e=None, **kw):
        dt = getattr(pcm16, "dtype", None)
        self.calls.append({"n": len(pcm16), "lang": lang, "e": e,
                           "dtype": None if dt is None else str(dt)})
        if self.fail:
            raise RuntimeError("asr boom")
        return self.out, self.engine, self.ms


class FakeChainA:
    def __init__(self, eng="qwen17"):
        self.eng = eng

    def engine(self):
        return self.eng


class FakeRec:
    """假 PttRec：pcm 是一段 48 kHz 正弦（默认 1.0 s），rms_db 可控。"""

    made = []

    def __init__(self, dev_in, log=None, blocksize=480):
        self.idx = dev_in
        self.started = False
        self.stopped = False
        self.secs = 1.0
        self.rate = 48000
        self.rms_db = -22.0
        self.err = None
        FakeRec.made.append(self)

    def start(self):
        if FakeRec.made and getattr(FakeRec.made[0], "boom", False):
            raise OSError("device busy")
        self.started = True

    def alive(self):
        return self.started and not self.stopped

    def stop(self):
        self.stopped = True
        n = int(self.rate * self.secs)
        t = np.arange(n, dtype=np.float32) / self.rate
        pcm = (0.2 * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32)
        return {"pcm": pcm, "rate": self.rate, "secs": self.secs,
                "peak": 0.2, "rms_db": self.rms_db, "err": self.err}


def build(cfg=None, asr=None, eng="qwen17"):
    a = App.__new__(App)
    a.cfg = FakeCfg({"ptt_on": True, "ptt_dev": 0, "mic_dev": 23,
                     "ptt_min": 0.35, "ptt_max": 30.0,
                     "mic_on": False,            # 闭麦状态下照样要能录
                     "asr_engine_a": "qwen17"})
    a.cfg.update(cfg or {})
    a.asr = asr or FakeASR()
    a.chain_a = FakeChainA(eng)
    a.ptt = None
    a._ui = {}
    a._win_seen = {}
    import threading
    a._ptt_lk = threading.Lock()
    a._ptt_at = 0.0
    a._ptt_n = 0
    return a


BAD = []


def ok(cond, msg):
    print(("  ok    " if cond else "  FAIL  ") + msg)
    if not cond:
        BAD.append(msg)


def main():
    global _orig, _orig_name
    _orig = audio.PttRec
    _orig_name = audio.name_of
    audio.PttRec = FakeRec
    audio.name_of = lambda kind, idx: "麦克风 (Rapoo Gaming Headset)"
    # 设备解析现在会真去枚举 WASAPI（名字优先、-1 自动），测试里固定成「号码即答案」
    audio.resolve_named = lambda kind, idx, name=None: idx
    try:
        print("[1] start：按 mic_dev 开一条独立流，mic_on=False 也不管")
        FakeRec.made = []
        a = build()
        r = a.api_ptt({"action": "start"})
        ok(r.get("ok") and r.get("rec"), "开录成功")
        ok(FakeRec.made and FakeRec.made[0].idx == 23, "设备跟 mic_dev")
        ok(a.cfg.get("mic_on") is False, "前提：麦克风是闭着的（CapsLock 闭麦）")
        ok(a.ptt is not None and a.ptt.started, "后端记着这条流")
        r2 = a.api_ptt({"action": "start"})
        ok(r2.get("ok") and r2.get("already"), "重复按下不新开第二条流")
        ok(len(FakeRec.made) == 1, "确实只有一条")

        print("[2] stop：出字、走 A 链的引擎、参数是 16 kHz 的 pcm16")
        a = build(asr=FakeASR(out="  今天有点晚了。 ", engine="qwen17", ms=180.0))
        FakeRec.made = []
        a.api_ptt({"action": "start"})
        r = a.api_ptt({"action": "stop"})
        ok(r.get("ok") and r.get("text") == "今天有点晚了。", "文字去空白后返回")
        ok(r.get("engine") == "qwen17" and r.get("asr_ms") == 180.0, "引擎与耗时透传")
        c = a.asr.calls[-1]
        ok(c["lang"] == "zh", "识别语言固定中文（A 链源语）")
        ok(c["e"] == "qwen17", "引擎跟 A 链的档走")
        ok(c["n"] == 16000, "48 kHz 的一段被重采样成 16 kHz（16000 个采样）")
        ok(c.get("dtype") == "int16", "交给识别的是 int16 数组，不是 bytes（bytes 会让 _fbank 抛 ValueError）")
        ok(a.ptt is None, "停完就放开，不会再被当成在录")
        ok(a._ptt_n == 1, "计数 +1")

        print("[3] 太短 / 静音 / 没在录 / 没听出字 / 识别炸")
        a = build()
        FakeRec.made = []
        a.api_ptt({"action": "start"})
        FakeRec.made[0].secs = 0.2
        r = a.api_ptt({"action": "stop"})
        ok(not r.get("ok") and "太短" in r.get("err", ""), "0.2 s 判误触")
        ok(not a.asr.calls, "误触不浪费识别")

        a = build()
        FakeRec.made = []
        a.api_ptt({"action": "start"})
        FakeRec.made[0].secs = 2.0
        FakeRec.made[0].rms_db = -78.0
        r = a.api_ptt({"action": "stop"})
        ok(not r.get("ok") and "静音" in r.get("err", ""), "数字静音直接拒，不送云端")
        ok(not a.asr.calls, "静音也不浪费识别")

        a = build()
        r = a.api_ptt({"action": "stop"})
        ok(not r.get("ok") and "没在录" in r.get("err", ""), "没按就松手：说清楚而不是崩")

        a = build(asr=FakeASR(out=""))
        FakeRec.made = []
        a.api_ptt({"action": "start"})
        r = a.api_ptt({"action": "stop"})
        ok(not r.get("ok") and "没听出字" in r.get("err", ""), "空结果给人话")
        ok(r.get("engine") == "qwen17", "空结果也报引擎，方便查是不是档选错了")

        a = build(asr=FakeASR(fail=True))
        FakeRec.made = []
        a.api_ptt({"action": "start"})
        r = a.api_ptt({"action": "stop"})
        ok(not r.get("ok") and "识别失败" in r.get("err", ""), "异常包成人话")
        ok(a.ptt is None, "异常也放开录音流")

        print("[4] 开关与设备覆盖")
        a = build(cfg={"ptt_on": False})
        FakeRec.made = []
        r = a.api_ptt({"action": "start"})
        ok(not r.get("ok") and "关着" in r.get("err", ""), "ptt_on=False 时不录")
        ok(not FakeRec.made, "确实没开流")

        a = build(cfg={"ptt_dev": 22})
        FakeRec.made = []
        a.api_ptt({"action": "start"})
        ok(FakeRec.made[0].idx == 22, "ptt_dev 能单独指一台麦克风")

        print("[5] status 不副作用")
        a = build()
        r = a.api_ptt({})
        ok(r.get("ok") and r.get("rec") is False and r.get("n") == 0, "空 body 当 status")

        print("[6] 整段静音时说清是哪台设备、以及是不是只有这条路是空的")
        # 6a：A 链同期有电平（-30 dBFS），而 PTT 这条读到全零 → 问题在这条流，不在设备
        a = build()
        a._env_mic = collections.deque([(time.time() - 0.5, -30.0)] * 4)
        FakeRec.made = []
        r = a.api_ptt({"action": "start"})
        ok(r.get("dev_name") == "麦克风 (Rapoo Gaming Headset)", "开录返回里带设备名")
        FakeRec.made[0].secs = 2.0
        FakeRec.made[0].rms_db = -92.0
        r = a.api_ptt({"action": "stop"})
        ok(not r.get("ok") and "静音" in r.get("err", ""), "静音还是拒")
        ok(r.get("mic_db") == -30.0, "顺带报出 A 链同期电平（-30）")
        ok("只有长按说话这条流" in r.get("err", ""), "判成「只有这条路空」")
        ok("麦克风 (Rapoo" in r.get("err", ""), "文案里点名是哪台设备")
        # 6b：两路都空 → 判成设备整体没拾音
        a = build()
        a._env_mic = collections.deque([(time.time() - 0.5, -78.0)] * 4)
        FakeRec.made = []
        a.api_ptt({"action": "start"})
        FakeRec.made[0].secs = 2.0
        FakeRec.made[0].rms_db = -95.0
        r = a.api_ptt({"action": "stop"})
        ok("设备整体没拾音" in r.get("err", ""), "判成设备整体没拾音")
        # 6c：没有 A 链电平可参考（闭麦很久）→ 只说静音，不瞎猜
        a = build()
        a._env_mic = collections.deque()
        FakeRec.made = []
        a.api_ptt({"action": "start"})
        FakeRec.made[0].secs = 2.0
        FakeRec.made[0].rms_db = -95.0
        r = a.api_ptt({"action": "stop"})
        ok(not r.get("ok") and "静音" in r.get("err", ""), "没参考电平时照样给人话")
        ok(r.get("mic_db") is None, "mic_db 报 None 而不是假值")

        print("[7] 小窗口报到：后端重启后还认得那个老窗口")
        import vrdub.child as childmod
        real = childmod.alive_pid
        # 先假装本机没有窗口在跑（跑测试时用户自己的球是活的，纸片会真返回 pid）
        childmod.alive_pid = lambda tag: 0
        try:
            a = build()
            st = a.ui_state("ball")
            ok(st["alive"] is False and st["pid"] == 0, "没报到也没进程 → not alive")
            a.note_win("ball", 4321)
            st = a.ui_state("ball")
            ok(st["alive"] and st["pid"] == 4321 and st["adopted"], "报到之后算活着（adopted）")
            a._win_seen["ball"] = (4321, time.time() - 30.0)
            ok(not a.ui_state("ball")["alive"], "报到过期（30 s 前）就不算了")
            # 纸片：窗口写的 pid 文件。收起面板时它不轮询，心跳会过期，但纸片还在。
            childmod.alive_pid = lambda tag: 777 if tag == "ball" else 0
            st = a.ui_state("ball")
            ok(st["alive"] and st["adopted"] and st["pid"] == 777 and st["paper"] == 777,
               "纸片在 → 认这个窗口（adopted）")
            a.note_win("nope", 111)
            ok("nope" not in a._win_seen, "只认 ball / spkui")
        finally:
            childmod.alive_pid = real
    finally:
        audio.PttRec = _orig
        audio.name_of = _orig_name

    print()
    if BAD:
        print("FAILED %d:" % len(BAD))
        for m in BAD:
            print("  -", m)
        return 1
    print("RESULT: ALL PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
