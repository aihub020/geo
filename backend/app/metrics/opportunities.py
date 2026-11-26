"""蓝海能力匹配度与机会综合评分纯函数（严禁任何 IO 或数据库依赖）。

遵循单一计算源原则（docs/SPEC.md 3.3 节与 docs/METRICS.md 第三节第 5 条）：
- S = w1 * D + w2 * G + w3 * (1 - C) + w4 * V_gap + w5 * M
- 至少具备 min_evidence_types（默认 2）类独立证据才可标为 credible，否则标为 hypothesis。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def compute_capability_match(
    topic_keywords: Sequence[str],
    verified_fact_texts: Sequence[str],
) -> dict[str, Any]:
    """基于企业已核验事实卡文本计算对目标机会方向的能力匹配度 M ∈ [0, 1]。"""
    cleaned_keywords = [str(k).strip() for k in topic_keywords if str(k).strip()]
    cleaned_facts = [str(t).strip().lower() for t in verified_fact_texts if str(t).strip()]

    if not cleaned_facts:
        return {
            "match_score": 0.0,
            "matched_keywords": [],
            "missing_keywords": cleaned_keywords[:4],
            "matched_fact_count": 0,
            "gap_summary": "当前工作区尚未核验任何事实卡，建议先在「事实与资产」核验产品、工艺或认证资料后再评估匹配度。",
        }

    matched_keywords: list[str] = []
    missing_keywords: list[str] = []
    matched_fact_indices: set[int] = set()

    for kw in cleaned_keywords:
        kw_lower = kw.lower()
        hits = [idx for idx, txt in enumerate(cleaned_facts) if kw_lower in txt]
        if hits:
            matched_keywords.append(kw)
            matched_fact_indices.update(hits)
        else:
            missing_keywords.append(kw)

    keyword_coverage = len(matched_keywords) / max(1, len(cleaned_keywords))
    fact_support = min(1.0, len(matched_fact_indices) / 3.0)
    match_score = round(_clamp01(0.70 * keyword_coverage + 0.30 * fact_support), 4)

    if not matched_keywords:
        gap_summary = (
            f"已核验 {len(cleaned_facts)} 条事实卡，但暂未命中「{', '.join(cleaned_keywords[:3])}」相关参数/应用证据，建议补齐该方向实测报告与案例。"
        )
    elif missing_keywords:
        gap_summary = (
            f"已命中 {len(matched_fact_indices)} 条已核验事实（覆盖：{', '.join(matched_keywords[:3])}），"
            f"建议补充「{', '.join(missing_keywords[:3])}」专项事实卡以提升抢占优势。"
        )
    else:
        gap_summary = (
            f"企业已核验事实卡高度契合该方向（命中 {len(matched_fact_indices)} 条核心事实），具备直接生成权威语料的基础。"
        )

    return {
        "match_score": match_score,
        "matched_keywords": matched_keywords,
        "missing_keywords": missing_keywords[:4],
        "matched_fact_count": len(matched_fact_indices),
        "gap_summary": gap_summary,
    }


def score_opportunity(
    *,
    demand: float,
    growth: float,
    competition: float,
    v_gap: float,
    match: float,
    weights: Mapping[str, float],
    independent_evidence_types: Sequence[str],
    min_evidence_types: int,
    trend_status: str = "steady",
) -> dict[str, Any]:
    """按 5 维权重计算蓝海机会综合评分 S ∈ [0, 1] 并判定置信度与时间窗口。"""
    d = _clamp01(demand)
    g = _clamp01(growth)
    c = _clamp01(competition)
    low_comp = _clamp01(1.0 - c)
    vg = _clamp01(v_gap)
    m = _clamp01(match)

    w_d = float(weights.get("demand", 0.25))
    w_g = float(weights.get("growth", 0.25))
    w_c = float(weights.get("low_comp", 0.15))
    w_v = float(weights.get("v_gap", 0.20))
    w_m = float(weights.get("match", 0.15))

    total_score = _clamp01(w_d * d + w_g * g + w_c * low_comp + w_v * vg + w_m * m)

    unique_types = sorted({str(t).strip() for t in independent_evidence_types if str(t).strip()})
    confidence = "credible" if len(unique_types) >= min_evidence_types else "hypothesis"

    if trend_status == "accelerating" and low_comp >= 0.50:
        time_window = "短期抢占窗口（3–6 个月）"
    elif trend_status == "accelerating" or vg >= 0.65:
        time_window = "中期布局窗口（6–12 个月）"
    elif trend_status == "cooling":
        time_window = "降温观察期（谨慎投入）"
    else:
        time_window = "持续验证观察窗口"

    return {
        "scores": {
            "demand": round(d, 4),
            "growth": round(g, 4),
            "competition": round(c, 4),
            "low_comp": round(low_comp, 4),
            "v_gap": round(vg, 4),
            "match": round(m, 4),
        },
        "total_score": round(total_score, 4),
        "confidence": confidence,
        "evidence_type_count": len(unique_types),
        "evidence_types": unique_types,
        "time_window": time_window,
    }
