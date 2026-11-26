"""AI 采集通道统一抽象基类与通道指纹计算器。"""

from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from typing import Any

from pydantic import BaseModel, Field

from app.core.config import ChannelItemConfig


class AICitation(BaseModel):
    index: int | None = None
    title: str = ""
    url: str
    domain: str = ""


class AIProviderResponse(BaseModel):
    success: bool
    answer_text: str = ""
    citations: list[AICitation] = Field(default_factory=list)
    search_triggered: bool = False
    returned_model_version: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    cost_cny: float = 0.0
    latency_ms: int = 0
    truncated: bool = False
    request_payload: dict[str, Any] = Field(default_factory=dict)
    raw_response_json: dict[str, Any] = Field(default_factory=dict)
    response_sha256: str = ""
    error_message: str | None = None


def compute_channel_fingerprint(
    channel_cfg: ChannelItemConfig,
    system_prompt_version: str = "v1.0.0",
) -> str:
    """计算不可变通道指纹（防止模型静默升级或联网参数变更污染对比基线）。"""
    payload = {
        "provider": channel_cfg.provider,
        "model_id": channel_cfg.model_id,
        "kind": channel_cfg.kind,
        "enable_search": bool(channel_cfg.params.get("enable_search", False)),
        "params": channel_cfg.params,
        "system_prompt_version": system_prompt_version,
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class BaseAIProvider(ABC):
    """AI 采集通道插件接口（屏蔽不同大模型 API 差异）。"""

    def __init__(self, channel_cfg: ChannelItemConfig) -> None:
        self.channel_cfg = channel_cfg

    @abstractmethod
    def ask(
        self,
        question_text: str,
        question_id: str,
        question_intent: str,
        repeat_index: int,
    ) -> AIProviderResponse:
        """向目标通道发送单次提问并返回结构化原始存证响应。"""
