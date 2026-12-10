# -*- coding: utf-8 -*-
"""云端 provider 解耦层：把「特定厂商的端点/模型/私有参数」从引擎逻辑里抽出来。

设计原则（批次 2）：
- 引擎（mt/transcriber/tts）的业务逻辑（回声拦截、重翻、语言闸、子句切分）保持不变；
  只有「传输细节」（path、默认模型、厂商私有 body 参数）由这里的 ProviderSpec 提供。
- 默认 provider 与解耦前逐字节等价（dashscope），保证零行为回归。
- 换厂商 = 改配置里的 provider id + base_url/key，不动引擎代码。

当前已落地：MT（OpenAI 兼容协议，最易解耦，作样板）。
ASR/TTS 的私有协议适配器在后续批次按同一模式接入（此处先留接口与规格位）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class MTSpec:
    """翻译 provider 的传输规格。"""
    id: str
    path: str                      # chat/completions 端点路径
    default_model: str             # cfg.mt_model 为空时的兜底模型
    extra_body: dict = field(default_factory=dict)   # 厂商私有参数（合并进请求体）


# OpenAI 兼容协议是最大公约数：delta.content 流式、choices[0].message.content 非流式。
# dashscope 的 /compatible-mode 与标准 /v1 都走这套，差异只在 path 与 enable_thinking。
MT_PROVIDERS = {
    "dashscope": MTSpec(
        id="dashscope",
        path="/compatible-mode/v1/chat/completions",
        default_model="qwen3.6-flash",
        extra_body={"enable_thinking": False},
    ),
    "openai": MTSpec(
        id="openai",
        path="/v1/chat/completions",
        default_model="gpt-4o-mini",
        extra_body={},
    ),
}


def mt_spec(provider_id: str) -> MTSpec:
    """取翻译规格；未知 id 回落 dashscope（与解耦前默认一致）。"""
    return MT_PROVIDERS.get(str(provider_id or "dashscope"), MT_PROVIDERS["dashscope"])


@runtime_checkable
class MTProvider(Protocol):
    """翻译 provider 接口（Translator 即其实现）。后续厂商适配器遵循此协议。"""
    def translate(self, text: str, src: str = "auto", dst: str = "zh",
                  card: str = "natural", timeout: float = 10.0, custom=None) -> dict: ...
    def stream_clauses(self, text: str, src: str = "auto", dst: str = "zh",
                       card: str = "natural", timeout: float = 12.0,
                       want_rate: bool = False, ctx: str = "", custom=None): ...


@runtime_checkable
class ASRProvider(Protocol):
    """识别 provider 接口（占位，后续批次接入私有协议适配器）。"""
    def transcribe(self, pcm16, lang: str = "auto", timeout: float = 15.0) -> dict: ...


@runtime_checkable
class TTSProvider(Protocol):
    """合成 provider 接口（占位，后续批次接入私有协议适配器）。"""
    def synth(self, text: str, voice: str, lang: str, rate: float = 1.0) -> tuple: ...
    def stream(self, text: str, voice: str, lang: str, rate: float = 1.0): ...