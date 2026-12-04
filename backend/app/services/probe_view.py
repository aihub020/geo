"""实测记录的口径归一：把 ai_probe 里可能缺失/老格式的字段，统一成报告能直接用的样子。

单独拆出来，是因为块 1/块 2 与打印版都要用同一套判断，
不能一处按“能回传引用”渲染、另一处按“只回正文”解释，那样用户看到的自相矛盾。
"""

from __future__ import annotations

from typing import Any

from app.core.config import get_config_bundle
from app.services.probe_channels import channel_returns_citations

__all__ = ["probe_citation_capable", "probe_note"]


def probe_citation_capable(probe: dict[str, Any]) -> bool | None:
    """本轮通道到底能不能回传引用页：老记录没写能力时按 channel_key 回配置里查，查不到就说不知道。

    为什么要这样兜一下：之前几轮实测落库的 ai_probe 只存了 channel_key，没有 citation_capable，
    直接 `bool(None)` 会被当成“不支持”，于是付费通道也被写成“只回正文”，反过来误导用户。
    """
    raw = probe.get("citation_capable")
    if isinstance(raw, bool):
        return raw
    key = str(probe.get("channel_key") or "").strip()
    if not key:
        return None
    channel = next((c for c in get_config_bundle().channels.channels if c.channel_key == key), None)
    if channel is None:
        return None
    return channel_returns_citations(channel)


def probe_note(diag: dict[str, Any]) -> dict[str, Any]:
    probe = dict(diag.get("ai_probe") or {})
    capable = probe_citation_capable(probe)
    mode = str(probe.get("mode") or "").strip()
    if not mode and capable is not None:
        mode = "paid" if capable else "free"
    return {
        "ran": bool(probe.get("ran")),
        "status": str(probe.get("status") or "skipped"),
        "message": str(probe.get("message") or ""),
        "mode": mode,
        "channel_name": str(probe.get("channel_name") or ""),
        "channel_key": str(probe.get("channel_key") or ""),
        "model_id": str(probe.get("model_id") or ""),
        "question_texts": list(probe.get("question_texts") or []),
        "question_kinds": list(probe.get("question_kinds") or []),
        "citation_capable": bool(capable),
        "citation_count": int(probe.get("citation_count") or 0),
        "citation_note": str(probe.get("citation_note") or ""),
        "estimated_cost_cny": float(probe.get("estimated_cost_cny") or 0.0),
        "actual_cost_cny": float(probe.get("actual_cost_cny") or 0.0),
    }
