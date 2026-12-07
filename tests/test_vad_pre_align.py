# -*- coding: utf-8 -*-
r"""回归测试：预滚块的电平必须和音频一起进 buf_db，否则谷切会错位甚至越界。

现场事故（2026-12-08）：B 链连续说话到 max_speech_b=6 s 时走谷切，buf 里含 25 块
预滚音频而 buf_db 里没有对应电平，找谷的循环用 i 索引 buf_db 就会 IndexError，
回环回调每秒抛上百次、B 链整段没字幕，日志被灌满 4 万多行。
"""
import numpy as np

import vrdub.audio.vad as V
from vrdub.audio.vad import Segmenter


class Clock:
    def __init__(self, t0=1000000.0):
        self.t = t0

    def time(self):
        return self.t

    def tick(self, dt=0.01):
        self.t += dt


class C(dict):
    def get(self, k, d=None):
        return dict.get(self, k, d)


def blk(n, db, seed=0):
    rng = np.random.RandomState(seed)
    a = (rng.randn(n) * 0.3).astype(np.float32)
    a *= (10 ** (db / 20.0)) / (np.sqrt((a ** 2).mean()) + 1e-9)
    return a


BASE = {"mic_db": -45.0, "max_speech": 12.0, "max_speech_b": 6.0, "min_speech": 0.18,
        "end_silence": 0.5, "partial_every": 0, "mic_gate_db": 6.0, "valley_cut": True,
        "valley_win": 2.5, "valley_gap": 6.0, "pre_ms": 250}

ok = []


def run(plan, rate=48000):
    """plan = [(块数, dB)]；返回 (segmenter, 段列表, 异常)。"""
    segs, err = [], None
    clk = Clock()
    old = V.time
    V.time = clk
    n = int(rate * 0.01)
    try:
        s = Segmenter(C(BASE), segs.append, log=lambda *a, **k: None, name="B")
        s.thr = -45.0
        for k, (cnt, db) in enumerate(plan):
            for i in range(cnt):
                s.feed(blk(n, db, seed=k * 100 + i), rate=rate)
                clk.tick(0.01)
                if len(s.buf) != len(s.buf_db):          # 不变量：两表永远同长
                    raise AssertionError("buf=%d buf_db=%d（第 %d 块）"
                                         % (len(s.buf), len(s.buf_db), i))
    except Exception as e:                               # noqa: BLE001
        err = e
    finally:
        V.time = old
    return s, segs, err


# 1) 先静 0.4 s（攒满 25 块预滚）再连说 7 s 且中间有深谷 → 触发谷切，不该抛异常
s1, segs1, e1 = run([(40, -70), (300, -20), (15, -75), (400, -20), (80, -70)])
ok.append(("预滚后谷切不越界", e1 is None, repr(e1)))
ok.append(("确实切过（有段或仍在说话）", len(segs1) >= 1 or (s1.in_speech and s1.buf_n > 0),
           "segs=%d in_speech=%s" % (len(segs1), s1.in_speech)))
ok.append(("段时长不是整段 8 s（切在了谷附近）",
           all(x["dur"] <= 6.5 for x in segs1),
           "durs=%s" % [round(x["dur"], 2) for x in segs1]))

# 2) 一直响没有谷 → 硬切也不该越界（老代码在无谷时同样会踩到下标越界）
s2, segs2, e2 = run([(40, -70), (700, -20), (80, -70)])
ok.append(("无谷硬切不越界", e2 is None, repr(e2)))
ok.append(("硬切确实出了段", len(segs2) >= 1, "segs=%d" % len(segs2)))

# 3) 连续两轮说话：第二次开段时预滚又要重新记电平
s3, segs3, e3 = run([(40, -70), (200, -20), (80, -70), (40, -70), (400, -20), (80, -70)])
ok.append(("两轮说话都不越界", e3 is None, repr(e3)))
ok.append(("两轮都出了段", len(segs3) >= 2, "segs=%d" % len(segs3)))

bad = 0
for name, cond, msg in ok:
    print(("  PASS  " if cond else "  FAIL  ") + name + "  [" + msg + "]")
    bad += 0 if cond else 1
print("RESULT:", "ALL PASS" if bad == 0 else "%d FAILED" % bad)
raise SystemExit(1 if bad else 0)
