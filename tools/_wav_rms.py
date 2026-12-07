# -*- coding: utf-8 -*-
"""量一下刚合成出来的 Piper wav 是否真有声：峰值与 RMS（防止重采样/静音 bug）"""
import wave, numpy as np, sys
for p in sys.argv[1:]:
    with wave.open(p, "rb") as w:
        n = w.getnframes(); sr = w.getframerate()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    print("%s sr=%d %.2fs peak=%.3f rms=%.4f" % (p, sr, n / sr, float(np.abs(x).max()), float(np.sqrt((x ** 2).mean()))))
