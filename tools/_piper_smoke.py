# -*- coding: utf-8 -*-
"""Piper 冒烟：直接调 vrdub.engines.tts.piper，把中日各一句合成出来量首包与时长并落 wav"""
import os
import sys
import time
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from vrdub import util                                    # noqa: E402
from vrdub.engines.tts import piper as P                   # noqa: E402

CFG = {}
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "out")
os.makedirs(OUT, exist_ok=True)

for lang, text, nm in (("ja", "こんにちは、こっちの声はどう？今日はいい天気だね。", "ja"),
                       ("zh", "你好，能听见吗？今天天气不错，我们一起去吃饭吧。", "zh")):
    if not P.available(CFG, lang):
        print(lang, "缺模型"); continue
    t0 = time.time()
    p = P.PiperTTS(CFG, log=lambda m, lv="info", tag="": print("  [%s] %s" % (lv, m)))
    warm = p.warm(lang)
    tl = (time.time() - t0) * 1000
    t1 = time.time()
    pcm = b"".join(p.stream(text, "", lang))
    ms = (time.time() - t1) * 1000
    secs = len(pcm) / 2.0 / 24000.0
    path = os.path.join(OUT, "piper_%s.wav" % nm)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
        w.writeframes(pcm)
    print("%s load=%s %.0f ms | synth %.0f ms audio %.2f s RTF %.3f | %s"
          % (lang, warm, tl, ms, secs, (ms / 1000.0) / max(secs, 1e-6), path))
