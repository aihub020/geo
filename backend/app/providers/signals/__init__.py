"""蓝海与商情信号源适配器包（OpenAlex / RSSHub / changedetection / 搜索联想词 / 竞品声量异动）。"""

from app.providers.signals.base import (
    CollectedSignal,
    FetchMode,
    ProviderFetchResult,
    SignalFetchContext,
    SignalProvider,
    SignalScope,
)
from app.providers.signals.registry import (
    get_signal_provider,
    list_signal_providers,
    resolve_selected_providers,
)

__all__ = [
    "CollectedSignal",
    "FetchMode",
    "ProviderFetchResult",
    "SignalFetchContext",
    "SignalProvider",
    "SignalScope",
    "get_signal_provider",
    "list_signal_providers",
    "resolve_selected_providers",
]
