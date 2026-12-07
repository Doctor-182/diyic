# -*- coding: utf-8 -*-
"""piper 热态重复测量：同一模型跑两轮，取第二轮（排除首次初始化），分别记录音素化耗时与整句耗时"""
import json, time
from piper import PiperVoice
from piper.config import SynthesisConfig

CASES = [
    ("zh", "D:/asr-lab/tts/piper/zh.onnx", None, "今天要去哪个世界玩？"),
    ("zh", "D:/asr-lab/tts/piper/zh.onnx", None, "不好意思，刚才没听清，你能再说一遍吗？"),
    ("zh", "D:/asr-lab/tts/piper/zh.onnx", None, "这个地图好漂亮，是你自己做的吗？"),
    ("ja", "D:/asr-lab/tts/piper/ja.onnx", 0, "今日はどのワールドに行く？"),
    ("ja", "D:/asr-lab/tts/piper/ja.onnx", 0, "ごめん、ちょっと聞こえなかった"),
]
voices = {}
for lang, mpath, sid, text in CASES:
    if mpath not in voices:
        voices[mpath] = PiperVoice.load(mpath)
    v = voices[mpath]
    cfg = SynthesisConfig(speaker_id=sid) if sid is not None else SynthesisConfig()
    best = None
    for rnd in range(2):
        t0 = time.perf_counter(); phon = None
        try:
            t1 = time.perf_counter(); list(v.phonemize(text)); phon = (time.perf_counter()-t1)*1000
        except Exception as e:
            phon = -1.0
        t2 = time.perf_counter(); pcm = b""; sr = 22050; n = 0
        for ch in v.synthesize(text, cfg):
            pcm += ch.audio_int16_bytes; sr = ch.sample_rate; n += 1
        ms = (time.perf_counter()-t2)*1000
        dur = len(pcm)/2/sr
        best = {"lang": lang, "text": text, "phonemize_ms": round(phon if phon else 0),
                "synth_ms": round(ms), "audio_s": round(dur,2), "rtf": round(ms/1000/max(dur,1e-6),3), "chunks": n}
    print(json.dumps(best, ensure_ascii=False))
