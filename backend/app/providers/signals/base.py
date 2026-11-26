"""商情与蓝海信号源插件抽象基类与公共辅助工具。"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.core.config import AppConfigBundle, IndustryPackConfig, resolve_project_path

SignalScope = Literal["public", "workspace"]
FetchMode = Literal["mock", "live"]
ProviderStatus = Literal["ok", "degraded", "skipped"]


@dataclass(slots=True)
class CollectedSignal:
    """单个信号源输出的标准商情条目。"""

    provider: str
    signal_type: str
    title: str
    url: str | None
    published_at: str | None
    summary: str
    raw_payload: dict[str, Any] = field(default_factory=dict)
    scope: SignalScope = "public"


@dataclass(slots=True)
class ProviderFetchResult:
    """单个信号源单次拉取结果与降级状态。"""

    provider: str
    display_name: str
    signal_type: str
    scope: SignalScope
    status: ProviderStatus
    message: str
    items: list[CollectedSignal] = field(default_factory=list)


@dataclass(slots=True)
class SignalFetchContext:
    """信号源执行上下文（仅传递配置、行业包与可选工作区会话）。"""

    bundle: AppConfigBundle
    industry_pack_id: str
    pack: IndustryPackConfig
    mode: FetchMode = "mock"
    workspace_id: str | None = None
    db: Session | None = None


class SignalProvider(ABC):
    """插件化信号源基类（新增 V2 信号源只需继承并注册，主业务零改动）。"""

    provider_key: str
    display_name: str
    signal_type: str
    scope: SignalScope
    description: str
    requires_workspace: bool = False

    def meta(self, bundle: AppConfigBundle) -> dict[str, Any]:
        """返回信号源元信息与当前非敏感配置摘要。"""
        return {
            "provider": self.provider_key,
            "display_name": self.display_name,
            "signal_type": self.signal_type,
            "scope": self.scope,
            "requires_workspace": self.requires_workspace,
            "description": self.description,
            "config_summary": self.describe_config(bundle),
        }

    def describe_config(self, bundle: AppConfigBundle) -> str:
        """子类可覆盖以展示外部地址或阈值摘要。"""
        return ""

    @abstractmethod
    def fetch(self, context: SignalFetchContext) -> ProviderFetchResult:
        """执行信号采集（支持 mock 离线演练与 live 联网实时采集）。"""


def load_signal_fixtures(
    bundle: AppConfigBundle,
    industry_pack_id: str,
    provider_key: str,
) -> list[dict[str, Any]]:
    """从配置指定的脱敏 fixture 文件加载演练信号样本。"""
    fixture_file = resolve_project_path(bundle.settings.signals.fixture_path)
    if not fixture_file.exists():
        return []
    raw = json.loads(fixture_file.read_text(encoding="utf-8"))
    pack_data = raw.get(industry_pack_id, {})
    items = pack_data.get(provider_key, [])
    return [dict(item) for item in items if isinstance(item, dict)]


def parse_datetime_safe(raw: str | int | float | None) -> datetime:
    """兼容 ISO 8601、RFC 2822 邮件时间与 Unix 时间戳，异常时回退为当前 UTC。"""
    if raw is None or raw == "":
        return datetime.now(timezone.utc)
    if isinstance(raw, (int, float)):
        if raw > 0:
            return datetime.fromtimestamp(float(raw), tz=timezone.utc)
        return datetime.now(timezone.utc)

    text = str(raw).strip()
    if not text:
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        pass

    try:
        parsed_rfc = parsedate_to_datetime(text)
        if parsed_rfc.tzinfo is None:
            return parsed_rfc.replace(tzinfo=timezone.utc)
        return parsed_rfc.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return datetime.now(timezone.utc)
