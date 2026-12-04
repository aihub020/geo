"""AI 实测通道选择与免费/付费入口清单。

口径（你定的规则，代码不得擅自改变）：
- 免费入口：完全不发起任何 AI 接口调用，只读已经采到的官网/公开平台信息，费用恒为 0；
- 付费入口：才调用 AI。通道与模型一律取 config/channels.yaml 里你自己配的那一条，
  代码里不指定具体模型、不替换模型名、不改你的启停状态，也不只认某家供应商；
- 报价取通道配置里的 estimated_unit_cost_cny，不在代码里硬编码价格；
- 找不到付费通道或缺 Key 时如实说明缺什么，不降级冒充、不偷偷换通道。

为什么单独一个模块：诊断服务只管“跑”，选通道、算费用、报缺口原因归这里，避免巨石文件。
"""

from __future__ import annotations

from typing import Any

from app.core.config import REPO_ROOT, get_config_bundle
from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ

_DOTENV_LOADED = False


def _ensure_dotenv() -> None:
    """只读地把你自己 .env 里的 Key 载入进程环境（已存在的环境变量不覆盖）。

    为什么要单独兜一下：本模块可能在别的代码之前被调用，此时 .env 还没进环境，
    会把“Key 明明填了”误报成“未配置 Key”，让你以为我把你的 API 弄坏了。
    """
    global _DOTENV_LOADED
    if not _DOTENV_LOADED:
        load_dotenv_into_environ(REPO_ROOT / ".env")
        _DOTENV_LOADED = True

PROBE_MODE_FREE = "free"
PROBE_MODE_PAID = "paid"
PROBE_MODES = (PROBE_MODE_FREE, PROBE_MODE_PAID)


def channel_returns_citations(channel: Any) -> bool:
    """只有百炼原生 Generation 接口会回传 search_info.search_results（真实引用页）。"""
    if channel is None:
        return False
    endpoint = str(getattr(channel, "endpoint_url", "") or "")
    return str(getattr(channel, "provider", "")) == "dashscope" and "compatible-mode" not in endpoint


def _configured_api_channels() -> list[Any]:
    """按 channels.yaml 里的原始顺序取出你自己启用的 API 通道，不做任何白名单替换。"""
    channels = list(get_config_bundle().channels.channels)
    return [c for c in channels if getattr(c, "is_active", False) and getattr(c, "kind", "") == "api_proxy"]


def _billable_channels() -> list[Any]:
    """你自己在通道配置里标了单价的才算“付费通道”，零单价的是免费额度通道。"""
    channels = _configured_api_channels()
    billable = [c for c in channels if float(getattr(c, "estimated_unit_cost_cny", 0.0) or 0.0) > 0]
    return billable or channels


def resolve_probe_channel(mode: str = PROBE_MODE_FREE) -> Any:
    """免费入口不调用任何 AI，恒返回 None；付费入口按你的配置顺序取第一条付费通道。"""
    if mode != PROBE_MODE_PAID:
        return None
    channels = _billable_channels()
    for ch in channels:
        if channel_api_key_ready(ch):
            return ch
    return channels[0] if channels else None


def channel_api_key_ready(channel: Any) -> bool:
    _ensure_dotenv()
    return bool(get_real_api_key(getattr(channel, "api_key_env", None)))


def estimate_probe_cost(mode: str, question_count: int) -> float:
    """免费入口恒为 0；付费入口按你配置的单题单价 × 题数预估。"""
    if mode != PROBE_MODE_PAID:
        return 0.0
    channel = resolve_probe_channel(mode)
    if channel is None:
        return 0.0
    unit = float(getattr(channel, "estimated_unit_cost_cny", 0.0) or 0.0)
    return round(unit * max(1, int(question_count)), 4)


def probe_options(question_count: int = 3) -> dict[str, Any]:
    """两个实测入口的可用性、模型、单价与缺口原因，供界面选择与自查。"""
    count = max(1, int(question_count or 3))
    modes: list[dict[str, Any]] = [
        {
            "mode": PROBE_MODE_FREE,
            "label": "免费 · 不调用 AI（只读已采到的公开信息）",
            "available": True,
            "reason": "",
            "channel_key": "",
            "channel_name": "",
            "model_id": "",
            "unit_cost_cny": 0.0,
            "estimated_cost_cny": 0.0,
            "returns_citations": False,
            "api_key_ready": True,
            "ai_called": False,
        }
    ]

    channel = resolve_probe_channel(PROBE_MODE_PAID)
    channels = _configured_api_channels()
    candidates = [
        {
            "channel_key": str(c.channel_key),
            "channel_name": str(c.name),
            "model_id": str(c.model_id),
            "unit_cost_cny": float(getattr(c, "estimated_unit_cost_cny", 0.0) or 0.0),
            "billable": float(getattr(c, "estimated_unit_cost_cny", 0.0) or 0.0) > 0,
            "api_key_ready": channel_api_key_ready(c),
            "returns_citations": channel_returns_citations(c),
        }
        for c in channels
    ]
    paid: dict[str, Any] = {
        "mode": PROBE_MODE_PAID,
        "label": "付费 · 调用你配置的 AI 通道",
        "available": False,
        "reason": "你的通道配置里没有已启用的 API 通道",
        "channel_key": "",
        "channel_name": "",
        "model_id": "",
        "unit_cost_cny": 0.0,
        "estimated_cost_cny": 0.0,
        "returns_citations": False,
        "api_key_ready": False,
        "ai_called": True,
        "candidates": candidates,
    }
    if channel is not None:
        ready = channel_api_key_ready(channel)
        unit = float(getattr(channel, "estimated_unit_cost_cny", 0.0) or 0.0)
        paid.update(
            {
                "available": ready,
                "reason": "" if ready else f"通道「{channel.name}」缺少 {getattr(channel, 'api_key_env', '') or 'API Key'}",
                "channel_key": str(channel.channel_key),
                "channel_name": str(channel.name),
                "model_id": str(channel.model_id),
                "unit_cost_cny": unit,
                "estimated_cost_cny": estimate_probe_cost(PROBE_MODE_PAID, count),
                "returns_citations": channel_returns_citations(channel),
                "api_key_ready": ready,
            }
        )
    modes.append(paid)
    return {
        "modes": modes,
        "question_count": count,
        "default_mode": PROBE_MODE_FREE,
        "note": (
            "免费入口全程不发任何 AI 请求、不花钱，只读已经采到的官网与公开平台信息，"
            "AI 回答/引用区块会明确标为未实测；付费入口才调用你 channels.yaml 里的通道，"
            "按配置单价计费，发起前需你勾选确认。"
        ),
    }