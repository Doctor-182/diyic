# -*- coding: utf-8 -*-
"""TTS 异常结算与「代」作废的真值表：不碰声卡，只喂假合成流。"""
import sys, time, os, tempfile
# 隔离：临时 VRDUB_HOME，避免 Cfg() 写真实用户配置（必须在 import vrdub 前）。
os.environ["VRDUB_HOME"] = tempfile.mkdtemp(prefix="vrdub_test_home_")
sys.path.insert(0, '.')
from vrdub import cfg as cfgmod
from vrdub.pipeline import chains


class Bus:
    def __init__(self):
        self.ev = []

    def upd(self, seg, **kw):
        seg.update(kw)
        self.ev.append((seg.get("id"), dict(kw)))


class FakeTTS:
    def __init__(self, boom=False):
        self.boom = boom
        self.calls = 0

    def stream(self, text, voice, lang, rate=1.0):
        self.calls += 1
        yield b"\x00\x00" * 2400          # 先给 50 ms，模拟已经开念
        if self.boom:
            raise RuntimeError("模拟网络断流")


def make(boom=False, speak=True):
    c = cfgmod.Cfg()
    c.update({"out_on": True, "dst_lang": "ja", "voice": "", "mt_on": True})
    bus = Bus()
    tts = FakeTTS(boom)
    ch = chains.StreamChain("A", speak, c, bus, None, None, tts, player=None,
                            log=lambda *a, **k: None, src_key="mic")
    return c, bus, tts, ch


ok = bad = 0


def chk(name, cond):
    global ok, bad
    if cond:
        ok += 1
        print("PASS " + name)
    else:
        bad += 1
        print("FAIL " + name)


# 1) 合成半路报错：段标 err、待播计数清掉，不能永远卡在「说话中」
c, bus, tts, ch = make(boom=True)
seg = {"id": "s1", "state": "speak"}
ch._pend["s1"] = 1
ch._utter(chains.SpeakTask(seg, "これは失敗テストです", "ja", "", 1.0, gen=ch._gen))
chk("合成中断后段标 err", seg.get("state") == "err")
chk("合成中断后清掉待播计数", "s1" not in ch._pend)

# 2) 按停止（代自增）之后，旧代任务连合成都别花
c, bus, tts, ch = make(boom=False)
ch.cancel_all("测试停止")
old = chains.SpeakTask({"id": "s2"}, "古いタスク", "ja", "", 1.0, gen=ch._gen - 1)
ch._utter(old)
chk("旧代任务不合成", tts.calls == 0)
chk("取消后代号自增", ch._gen == 1)

# 3) 排队里的旧代任务被 cancel_all 丢掉，并在总线上留 drop 记录
c, bus, tts, ch = make(boom=False)
seg3 = {"id": "s3", "state": "speak"}
ch._speak_q.put(chains.SpeakTask(seg3, "まだ言ってない", "ja", "", 1.0, gen=ch._gen))
n = ch.cancel_all("链路已关")
chk("排队任务被作废", seg3.get("state") == "drop")
chk("作废计数大于 0", n >= 1)
chk("播放队列已空", ch._speak_q.empty())

print(f"\n{ok} 项通过 / {bad} 项失败")
sys.exit(1 if bad else 0)
