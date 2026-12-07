# -*- coding: utf-8 -*-
"""量 piper 的首块延迟（TTFA）：从调用 synthesize 到拿到第一段 PCM 的毫秒数，以及整句耗时与音频时长；纯 CPU，不碰显存与正在跑的后端"""
import json, time, sys

from piper import PiperVoice
from piper.config import SynthesisConfig

CASES = [
    ("zh", "D:/asr-lab/tts/piper/zh.onnx", None, "今天要去哪个世界玩？"),
    ("zh", "D:/asr-lab/tts/piper/zh.onnx", None, "不好意思，刚才没听清，你能再说一遍吗？"),
    ("ja", "D:/asr-lab/tts/piper/ja.onnx", 0, "今日はどのワールドに行く？"),
    ("ja", "D:/asr-lab/tts/piper/ja.onnx", 0, "ごめん、ちょっと聞こえなかった、もう一回言ってくれる？"),
]
cache = {}
rows = []
for lang, mpath, sid, text in CASES:
    if mpath not in cache:
        t0 = time.perf_counter()
        cache[mpath] = PiperVoice.load(mpath)
        print(json.dumps({"event": "load", "path": mpath, "ms": round((time.perf_counter()-t0)*1000)}, ensure_ascii=False))
    v = cache[mpath]
    cfg = SynthesisConfig(speaker_id=sid) if sid is not None else SynthesisConfig()
    t0 = time.perf_counter(); first = None; pcm = b""; sr = 22050; n = 0
    for ch in v.synthesize(text, cfg):
        if first is None:
            first = (time.perf_counter() - t0) * 1000
        pcm += ch.audio_int16_bytes; sr = ch.sample_rate; n += 1
    ms = (time.perf_counter() - t0) * 1000
    dur = len(pcm) / 2 / sr
    r = {"lang": lang, "text": text, "ttfa_ms": round(first or 0), "total_ms": round(ms),
         "audio_s": round(dur, 2), "rtf": round(ms/1000/max(dur,1e-6), 3), "chunks": n}
    rows.append(r); print(json.dumps(r, ensure_ascii=False))
print("SUMMARY", json.dumps({"ttfa_mean": round(sum(r["ttfa_ms"] for r in rows)/len(rows)), "rtf_mean": round(sum(r["rtf"] for r in rows)/len(rows),3)}, ensure_ascii=False))
