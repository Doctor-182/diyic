# -*- coding: utf-8 -*-
"""合成：qwen-audio-3.0-tts-plus 流式（SSE，base64 PCM 24 kHz mono int16）。

首包 0.7–1.4 s 是服务端固定开销，切短句救不回来 —— 所以策略是
「越早发出第一个请求越好」，而不是把句子切碎。首包一到就写进播放队列。
"""
from __future__ import annotations

import base64
import time

from ... import util
from ...cfg import VOICE_T3
from . import local as tts_local
from . import piper as tts_piper

PATH = "/api/v1/services/audio/tts/SpeechSynthesizer"
MODEL = "qwen-audio-3.0-tts-plus"


class Synth:
    def __init__(self, cfg, net, log=util.log):
        self.cfg = cfg
        self.net = net
        self.log = log

    def _body(self, text, voice, lang, rate=None, tags=None):
        # 最后一道闸：标注/情绪标签（(happy)…(end)、[笑]、*叹气*）一律不许进合成请求，
        # 否则 TTS 会把标签当正文念出来（实测念成 happy / end）。
        text = util.clean_translation(util.strip_anno(text or ""))
        if not text.strip():
            raise ValueError("空文本不给合成")
        # 音色兜底（第三道）：调用方传空串时不许把 {"voice": ""} 发出去，
        # 否则云端一律 400 InvalidParameter，整条链每句都失败。
        voice = (str(voice or "").strip()
                 or str(self.cfg.get("voice") or "").strip() or VOICE_T3)
        spoken = text if not tags else (" ".join(tags) + " " + text)
        inp = {"text": spoken, "voice": voice, "format": "pcm", "sample_rate": 24000,
               "language_hints": [lang]}
        if rate is not None:
            inp["rate"] = float(rate)
        return {"model": MODEL, "input": inp}

    def engine(self) -> str:
        """当前合成走哪边。cfg.tts_engine 只管这一处，别在调用方再判。

        cloud = 云端 qwen-audio-3.0-tts-plus（默认，音色像真人、要网络）
        local = 本地 llama-server + Qwen3-TTS GGUF（要显存、首音=整句）
        piper = 本地 Piper ONNX（CPU、零显存、中/日固定音色、秒回）
        """
        v = str(self.cfg.get("tts_engine") or "cloud").strip().lower()
        if v == "local":
            return "local"
        if v == "piper":
            return "piper"
        return "cloud"

    def _piper(self):
        p = getattr(self, "_piper_obj", None)
        if p is None:
            p = self._piper_obj = tts_piper.PiperTTS(self.cfg, self.log)
        return p

    def _warn_once(self, key, msg):
        """同一种失败只提醒一次：Piper 没有英语模型时，每句都写一条 warn
        会把日志刷满（实测一段英语对话刷了几十条），用户反而看不到真问题。"""
        s = getattr(self, "_warned", None)
        if s is None:
            s = self._warned = set()
        if key in s:
            return
        s.add(key)
        self.log(msg, "warn", "tts")

    def _local_try(self, text, lang, timeout):
        """本地档试一次：成功返回 pcm(bytes)，失败返回 None（原因已写日志）。

        失败要往云端退——本地挂了不该让这句话彻底不出声。
        """
        try:
            pcm, _info = tts_local.synth(self.cfg, text, lang, log=self.log,
                                         timeout=max(float(timeout or 0), 120.0))
            return pcm or None
        except Exception as e:                            # noqa: BLE001
            self.log("本地合成失败（%s），这一句改走云端" % str(e)[:160], "warn", "tts")
            return None

    def stream(self, text: str, voice: str, lang: str = "ja", rate=None, tags=None,
               timeout: float = 25.0):
        """yield PCM bytes（24k int16 mono）。云端首个 chunk 到达即 yield。

        本地档没有流式（llama-tts 写完整个 wav 才落盘），所以整段一次 yield，
        首包 = 总耗时 ≈ 5 s 载入 + 合成。
        """
        if self.engine() == "piper":
            # 本地 Piper：先试它，出不了声（没模型/依赖缺）这一句再走云端
            got = False
            try:
                for ch in self._piper().stream(text, voice, lang, rate, tags):
                    got = True
                    yield ch
            except Exception as e:                        # noqa: BLE001
                self._warn_once("piper:" + str(lang),
                                "本地 Piper 合成失败（%s），这一句改走云端（同语种只提醒这一次）"
                                % str(e)[:160])
            if got:
                return
        if self.engine() == "local":
            if bool(self.cfg.get("tts_local_server", True)):
                got = False
                try:
                    for ch in tts_local.speak_stream(self.cfg, text, lang,
                                                     timeout=max(float(timeout or 0), 120.0)):
                        got = True
                        yield ch
                    if got:
                        return
                except Exception as e:                    # noqa: BLE001
                    self.log("本地常驻服务合成失败（%s），这一句改走云端" % str(e)[:160], "warn", "tts")
                    if got:
                        return
            pcm = self._local_try(text, lang, timeout)
            if pcm:
                yield pcm
                return
        body = self._body(text, voice, lang, rate, tags)
        buf = b""
        for ch in self.net.stream(PATH, body, timeout=timeout,
                                  extra={"X-DashScope-SSE": "enable",
                                         "Accept": "text/event-stream"}):
            buf += ch
            while True:
                k = buf.find(b"\n")
                if k < 0:
                    break
                line, buf = buf[:k], buf[k + 1:]
                s = line.decode("utf-8", "replace").strip()
                if not s.startswith("data:"):
                    continue
                s = s[5:].strip()
                if not s or s == "[DONE]":
                    continue
                try:
                    import json
                    j = json.loads(s)
                except Exception:
                    continue
                a = (j.get("output") or {}).get("audio") or {}
                b64 = a.get("data")
                if b64:
                    yield base64.b64decode(b64)

    def synth(self, text: str, voice: str, lang: str = "ja", rate=None, tags=None,
              timeout: float = 30.0):
        """整段合成，返回 (pcm_bytes, 首包ms, 总ms)。试听/评测用。"""
        t0 = time.time()
        first = None
        out = bytearray()
        for b in self.stream(text, voice, lang, rate, tags, timeout):
            if first is None:
                first = (time.time() - t0) * 1000.0
            out += b
        return bytes(out), (first or (time.time() - t0) * 1000.0), (time.time() - t0) * 1000.0
