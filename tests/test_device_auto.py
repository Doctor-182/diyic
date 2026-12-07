# -*- coding: utf-8 -*-
"""设备自动探测（-1 语义）与直通重采样的真值表：不碰声卡，只喂假设备表与假音频块。"""
import sys
sys.path.insert(0, '.')
import numpy as np
from vrdub.audio import io as A

FAKE = {
    "input": [{"i": 11, "name": "麦克风 (USB Audio)"}, {"i": 12, "name": "麦克风阵列"}],
    "output": [{"i": 21, "name": "CABLE Input"}, {"i": 22, "name": "扬声器 (Realtek)"}],
    "loop": [{"i": 31, "name": "扬声器 (Realtek) [Loopback]"}],
}

A.list_devices = lambda: FAKE                     # 不枚举真设备
A.pa_inst = lambda: (_ for _ in ()).throw(RuntimeError("no portaudio"))   # 号码校验一律失败

ok = 0
bad = 0


def chk(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
        print(f"PASS {name} -> {got}")
    else:
        bad += 1
        print(f"FAIL {name}: got {got} want {want}")


# -1 = 自动：跳过号码校验，直接按桶里第一个/偏好名挑
chk("in auto", A.resolve("in", -1), 11)
chk("out auto prefers CABLE Input", A.resolve("out", -1), 21)
chk("loop auto prefers Loopback", A.resolve("loop", -1), 31)
# 号码失效（这里所有号码都校验失败）也会回落到同一个地方，不返回 -1
chk("in stale index falls back", A.resolve("in", 99), 11)
# 自动 + 有名字：名字优先于号码
chk("named wins over auto", A.resolve_named("in", -1, "麦克风阵列"), 12)
chk("named miss keeps auto", A.resolve_named("in", -1, "不存在的麦"), 11)

# 直通重采样：16k 的块按 48k 播会变 3 倍速，必须先升采样到播放率
p = A.Player(0)
p.push_mic(np.ones(1600, dtype=np.float32), 16000)
chk("16k -> 48k x3 samples", p.mic.avail, 4800)
p2 = A.Player(0)
p2.push_mic(np.ones(4410, dtype=np.float32), 44100)
chk("44.1k -> 48k length", p2.mic.avail, round(4410 * 48000 / 44100))
p3 = A.Player(0)
p3.push_mic(np.ones(480, dtype=np.float32), 48000)
chk("48k untouched", p3.mic.avail, 480)

print(f"\n{ok} 项通过 / {bad} 项失败")
sys.exit(1 if bad else 0)
