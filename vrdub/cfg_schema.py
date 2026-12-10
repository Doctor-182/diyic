# -*- coding: utf-8 -*-
"""配置 schema（批次 2.4 渐进第一 slice：asr / tts / mt 三组）。

目标：把「类型 + 默认 + 范围/白名单」收敛成声明式单一真相源，逐步取代 clamp_cfg 里
手写的逐键夹取。本 slice 只覆盖规则清晰的 num/int/enum/str/bool 键；复杂结构键
（voices_custom / asr_gguf_vocab / asr_engine_map / voice / asr_local_engine 等）
暂留 clamp_cfg 手写，后续批次再迁。

等价性由 tests/test_char_schema.py 钉住：schema_clamp 与 clamp_cfg 对这些键逐条一致。
迁移步骤：先证明等价 → 再让 clamp_cfg 委托 schema_clamp（删手写行）→ 回归绿。
"""
from __future__ import annotations

from dataclasses import dataclass

from .engines import providers as _prov


@dataclass(frozen=True)
class Spec:
    key: str
    kind: str                       # float | int | enum | str | bool
    default: object
    lo: float = None
    hi: float = None
    choices: tuple = None
    cap: int = None
    or_default: bool = False        # 复现 `d.get(k, default) or default` 的 0/None 兜底
    lower: bool = False             # enum 前 strip().lower()
    fallback: object = None         # enum 非法回落（None → 用 default）


_ASR_ENGINES = ("hybrid", "local", "cloud", "sv", "qwen17", "qwen06", "fun")

# 与 DEFAULTS 对应键的默认值必须一致（test_char_schema 有漂移守卫）。
SCHEMA = {s.key: s for s in [
    # ---- mt ----
    Spec("mt_provider", "enum", "dashscope", choices=tuple(_prov.MT_PROVIDERS), fallback="dashscope"),
    Spec("mt_base", "str", "", cap=400),
    # ---- tts ----
    Spec("tts_engine", "enum", "cloud", choices=("cloud", "local", "piper"), lower=True, or_default=True),
    Spec("tts_local_server", "bool", True),
    Spec("tts_local_ctx", "int", 1024, lo=256, hi=4096, or_default=True),
    Spec("tts_local_ub", "int", 128, lo=32, hi=512, or_default=True),
    Spec("tts_local_ngl", "int", 99, lo=0, hi=999, or_default=True),
    Spec("tts_local_timeout", "float", 90.0, lo=15.0, hi=600.0, or_default=True),
    Spec("tts_local_port", "int", 9933, lo=1024, hi=65535, or_default=True),
    Spec("tts_local_exe", "str", "", cap=400),
    Spec("tts_local_model", "str", "", cap=400),
    Spec("tts_local_mmproj", "str", "", cap=400),
    Spec("tts_local_ref", "str", "", cap=400),
    Spec("voice_clone_endpoint", "enum", "auto", choices=("auto", "plan", "payg")),
    Spec("speed", "float", 1.0, lo=0.6, hi=1.6),
    # ---- asr ----
    Spec("asr_engine", "enum", "hybrid", choices=_ASR_ENGINES),
    Spec("asr_engine_a", "enum", "hybrid", choices=_ASR_ENGINES),
    Spec("asr_engine_b", "enum", "hybrid", choices=_ASR_ENGINES),
    Spec("asr_gguf_backend", "enum", "cuda", choices=("cuda", "vulkan", "cpu")),
    Spec("asr_gguf_hint", "enum", "auto", choices=("auto", "off")),
    Spec("asr_gguf_lid", "enum", "zh", choices=("off", "zh", "any")),
    Spec("asr_refine", "enum", "auto", choices=("auto", "whisper", "cloud", "off")),
    Spec("whisper_device", "enum", "auto", choices=("auto", "cuda", "cpu")),
    Spec("asr_gguf_dir", "str", "", cap=260),
    Spec("sv_dir", "str", "", cap=300),
    Spec("asr_spec_gap", "float", 1.5, lo=0.4, hi=8.0),
    Spec("asr_spec_timeout", "float", 6.0, lo=1.0, hi=20.0),
    Spec("refine_timeout", "float", 6.0, lo=2.0, hi=20.0),
    Spec("chatbox_budget", "float", 5.0, lo=0.5, hi=20.0),
    Spec("a_cloud_wait", "float", 1.0, lo=0.0, hi=5.0),
    Spec("whisper_vram_min_mb", "int", 1300, lo=400, hi=7000),
    Spec("whisper_beam", "int", 1, lo=1, hi=5),
    Spec("whisper_threads", "int", 6, lo=1, hi=32),
    Spec("whisper_slow_ms", "float", 2500.0, lo=300.0, hi=60000.0),
    Spec("whisper_idle_s", "float", 180.0, lo=15.0, hi=3600.0),
]}


def _apply(d: dict, s: Spec):
    cur = d.get(s.key, s.default)
    if s.kind == "float":
        v = (cur or s.default) if s.or_default else cur
        d[s.key] = max(s.lo, min(s.hi, float(v)))
    elif s.kind == "int":
        v = (cur or s.default) if s.or_default else cur
        d[s.key] = int(max(s.lo, min(s.hi, int(v))))
    elif s.kind == "bool":
        d[s.key] = bool(cur)
    elif s.kind == "str":
        v = str(cur or "").strip()
        d[s.key] = v[:s.cap] if s.cap else v
    elif s.kind == "enum":
        v = str(cur or s.default).strip().lower() if s.lower else cur
        if v not in s.choices:
            v = s.fallback if s.fallback is not None else s.default
        d[s.key] = v


def schema_clamp(d: dict) -> dict:
    """对 SCHEMA 覆盖的键做声明式夹取（与 clamp_cfg 对应键等价）。返回新 dict。"""
    d = dict(d)
    for s in SCHEMA.values():
        _apply(d, s)
    return d