"""商情与蓝海信号源插件注册中心。"""

from __future__ import annotations

from app.core.errors import AppError, ErrorCode
from app.providers.signals.base import SignalProvider
from app.providers.signals.changedetection_provider import ChangedetectionSignalProvider
from app.providers.signals.competitor_spike_provider import CompetitorSpikeSignalProvider
from app.providers.signals.openalex_provider import OpenAlexSignalProvider
from app.providers.signals.rsshub_provider import RssHubSignalProvider
from app.providers.signals.searxng_provider import SearxngSignalProvider
from app.providers.signals.suggest_provider import SuggestSignalProvider

_SIGNAL_PROVIDERS: tuple[SignalProvider, ...] = (
    OpenAlexSignalProvider(),
    RssHubSignalProvider(),
    SearxngSignalProvider(),
    ChangedetectionSignalProvider(),
    SuggestSignalProvider(),
    CompetitorSpikeSignalProvider(),
)

_PROVIDER_MAP: dict[str, SignalProvider] = {
    provider.provider_key: provider for provider in _SIGNAL_PROVIDERS
}


def list_signal_providers() -> list[SignalProvider]:
    """按固定展示顺序返回全部已注册信号源插件。"""
    return list(_SIGNAL_PROVIDERS)


def get_signal_provider(provider_key: str) -> SignalProvider:
    """按标识获取单个信号源插件，不存在则抛出业务异常。"""
    provider = _PROVIDER_MAP.get(provider_key)
    if provider is None:
        available = ", ".join(sorted(_PROVIDER_MAP.keys()))
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"未知信号源 '{provider_key}'，可选信号源：{available}",
            http_status=400,
        )
    return provider


def resolve_selected_providers(provider_keys: list[str] | None) -> list[SignalProvider]:
    """解析用户勾选的信号源列表；未指定时默认返回全部已注册信号源。"""
    if not provider_keys:
        return list_signal_providers()
    selected: list[SignalProvider] = []
    seen: set[str] = set()
    for key in provider_keys:
        cleaned = str(key).strip()
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        selected.append(get_signal_provider(cleaned))
    return selected
