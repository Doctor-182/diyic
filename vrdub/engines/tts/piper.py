# -*- coding: utf-8 -*-
"""本地 Piper 合成（CPU·ONNX）：不联网、不占显存、一句几十到几百毫秒出声的保底档

定位：网断了 / 云端 TTS 排队 / 显存被 VRChat 与本地 ASR 吃满时，仍要有日语或中文的声音出去。
实测（RTX 5060 本机，热态）：中文 107–153 ms 合成 2–3 s 音频（RTF 0.04–0.05），
日语 690–1559 ms（RTF 0.29–0.69）；冷启首句日语要 9.7 s，所以起后端时后台先 warm 一遍。
模型放 models/tts/piper/{ja,zh}.onnx（+ 同名 .json），音色固定，不支持克隆。
"""
from __future__ import annotations

import os
import threading
import time

from ... import paths, util

# 语种 → 模型文件（扩别的语种就往这里加，模型名对齐 piper 官方命名即可）
MODELS = {"ja": "ja.onnx", "zh": "zh.onnx"}

_VOICES = {}          # (路径, mtime) → PiperVoice，进程内复用（载入一次约 0.5–1 s）
_LOAD_LK = threading.Lock()
_ESPEAK = {"dir": ""}  # 缓存 espeak-ng 数据目录（必须纯 ASCII，见 espeak_dir()）


def espeak_dir() -> str:
    r"""espeak-ng 数据目录的纯 ASCII 副本。

    中文语音（phoneme_type=espeak + voice=cmn）要靠 espeak-ng 的音素表，而它的 C 库
    只吃 ANSI 路径：项目在 D:\vrc无言势 下，直接把包里的目录递过去会被解成乱码，
    报 "Illegal byte sequence" / 回落到编译期路径找不到 phontab，进程随后直接退出。
    所以拷一份到 %LOCALAPPDATA%\VRDub\espeak-ng-data（全 ASCII）再交给它。
    """
    if _ESPEAK["dir"]:
        return _ESPEAK["dir"]
    import shutil
    import piper as _p
    src = os.path.join(os.path.dirname(os.path.abspath(_p.__file__)), "espeak-ng-data")
    dst = paths.ascii_dir("espeak-ng-data")   # 保证纯 ASCII（中文用户名机器 HOME 也非 ASCII）
    try:
        need = (not os.path.isfile(os.path.join(dst, "phontab")))
        if not need:
            try:
                need = len(os.listdir(src)) > len(os.listdir(dst))
            except Exception:                             # noqa: BLE001
                need = True
        if need:
            os.makedirs(dst, exist_ok=True)
            if os.path.isdir(dst):
                shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst)
            util.log("espeak-ng 音素表已拷到纯英文路径 %s（中文 Piper 需要）" % dst, "info", "tts")
    except Exception as e:                                # noqa: BLE001
        util.log("espeak-ng 数据目录准备失败（%s），中文念不出来" % str(e)[:160], "warn", "tts")
        _ESPEAK["dir"] = src
        return src
    _ESPEAK["dir"] = dst
    return dst


def norm_lang(lang) -> str:
    """把 ja / ja-JP / Japanese 之类统一成 ja、zh；认不出返回空串。"""
    s = str(lang or "").strip().lower().replace("_", "-")
    if s.startswith("ja") or s.startswith("jp"):
        return "ja"
    if s.startswith("zh") or s.startswith("cmn") or s.startswith("cn"):
        return "zh"
    return ""


def model_dir(cfg) -> str:
    d = str((cfg or {}).get("tts_piper_dir") or "").strip()
    return d or os.path.join(paths.ROOT, "models", "tts", "piper")


def model_path(cfg, lang: str) -> str:
    return os.path.join(model_dir(cfg), MODELS.get(norm_lang(lang), ""))


def available(cfg, lang: str) -> bool:
    """这个语种的模型在不在（不在就让调用方走云端，别硬试）。"""
    lang = norm_lang(lang)
    p = model_path(cfg, lang) if lang else ""
    return bool(p) and os.path.isfile(p)


def _load(cfg, lang: str):
    """载入（并缓存）某个语种的 PiperVoice；失败抛异常，调用方负责回落云端。"""
    lang = norm_lang(lang)
    if not lang:
        raise RuntimeError("Piper 没有这个语种的模型（只有中文、日语）")
    p = model_path(cfg, lang)
    if not os.path.isfile(p):
        raise RuntimeError("Piper 模型不存在：%s" % p)
    key = (p, os.path.getmtime(p))
    with _LOAD_LK:
        v = _VOICES.get(key)
        if v is not None:
            return v
        from piper import PiperVoice                     # 延迟导入：不选 Piper 就完全不加载
        t0 = time.time()
        v = PiperVoice.load(p, use_cuda=False, espeak_data_dir=espeak_dir())
        _VOICES[key] = v
        while len(_VOICES) > 3:                          # 中/日两份常驻（各 60–80 MB），别无限长
            _VOICES.pop(next(iter(_VOICES)))
        util.log("Piper 已载入 %s（%d Hz，%d ms）"
                 % (os.path.basename(p), int(getattr(v.config, "sample_rate", 22050)),
                    int((time.time() - t0) * 1000)), "info", "tts")
        return v


class PiperTTS:
    """本地 Piper 档：和 cloud.Synth.stream 同形状，yield 24 kHz int16 PCM。"""

    def __init__(self, cfg, log=util.log):
        self.cfg = cfg
        self.log = log
        self._lk = {}                    # lang → Lock（同一个 ONNX 会话不并发跑）

    def engine(self) -> str:
        return "piper"

    def warm(self, lang="ja") -> bool:
        """后台预载，把冷启的 0.5–9.7 s 挪到用户还没说话的时候。"""
        try:
            _load(self.cfg, lang)
            return True
        except Exception as e:                            # noqa: BLE001
            self.log("Piper 预载失败（%s）" % str(e)[:160], "warn", "tts")
            return False

    def stream(self, text: str, voice: str = "", lang: str = "ja", rate=None, tags=None):
        """逐句 yield PCM（24 kHz int16 mono）。Piper 一句只出一块，没有句内流式。"""
        import numpy as np

        text = util.clean_translation(util.strip_anno(text or "")).strip()
        if not text:
            return
        v = _load(self.cfg, lang)                         # 失败直接抛给上层回落云端
        from piper import SynthesisConfig

        # rate>1 = 说得更快 ⇒ length_scale 要小于 1（Piper 是“音素时长倍率”）
        cfg_syn = SynthesisConfig()
        if rate:
            try:
                cfg_syn.length_scale = max(0.6, min(1.6, 1.0 / float(rate)))
            except Exception:                             # noqa: BLE001
                pass
        if int(getattr(v.config, "num_speakers", 1) or 1) > 1:
            cfg_syn.speaker_id = int(self.cfg.get("tts_piper_spk") or 0)
        lk = self._lk.setdefault(norm_lang(lang), threading.Lock())
        t0 = time.time()
        n = 0
        with lk:
            for chunk in v.synthesize(text, cfg_syn):
                raw = chunk.audio_int16_bytes
                if not raw:
                    continue
                sr = int(getattr(chunk, "sample_rate", 0) or getattr(v.config, "sample_rate", 22050))
                a = np.frombuffer(raw, dtype=np.int16)
                if sr != 24000 and a.size:
                    a = util.resample(a.astype(np.float32), sr, 24000)
                    a = np.clip(a, -32768, 32767).astype(np.int16)
                yield a.tobytes()
                n += 1
        self.log("Piper 合成 %d 字 → %d 块 / %d ms（%s）"
                 % (len(text), n, int((time.time() - t0) * 1000), norm_lang(lang)), "debug", "tts")
