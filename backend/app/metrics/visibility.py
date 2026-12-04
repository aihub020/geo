"""可见度核心三率计算、置信区间、一致性系数、DiD 与信源作战图纯函数（严禁任何 IO 或数据库依赖）。

遵循 docs/SPEC.md 附录 A/B 与 docs/METRICS.md：
- 唯一计算源原则：Service 层与前端禁止重复实现指标公式；
- 第二级三率防倒挂硬断言：强制保证 E >= M >= R。
"""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from statistics import NormalDist
from typing import Any

from app.metrics.action_attribution import (
    _to_utc_datetime,
    build_action_timeline_markers,
    compute_action_url_hit_rate,
)


def compute_emr_rates(samples: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """计算曝光率 E、提及率 M、推荐率 R，并执行第二级三率防倒挂硬断言 (E >= M >= R)。

    若检测到任何样本逻辑矛盾导致倒挂，直接抛出 ValueError 由 Service 层阻断批次。
    """
    total = len(samples)
    if total == 0:
        return {
            "sample_count": 0,
            "exposure_count": 0,
            "mention_count": 0,
            "recommend_count": 0,
            "exposure_rate": 0.0,
            "mention_rate": 0.0,
            "recommendation_rate": 0.0,
        }

    e_cnt = 0
    m_cnt = 0
    r_cnt = 0

    for item in samples:
        is_mentioned = bool(item.get("is_mentioned", False))
        has_self_citation = bool(item.get("has_self_citation", False))
        is_recommended = bool(item.get("is_recommended", False))
        stance = str(item.get("stance") or "neutral")

        if is_recommended and not is_mentioned:
            raise ValueError("三率倒挂异常：存在 is_recommended=True 但 is_mentioned=False 的判定记录")

        if is_mentioned or has_self_citation:
            e_cnt += 1
        if is_mentioned:
            m_cnt += 1
        if is_recommended and stance != "negative":
            r_cnt += 1

    e_rate = round(e_cnt / total, 4)
    m_rate = round(m_cnt / total, 4)
    r_rate = round(r_cnt / total, 4)

    if not (e_rate + 1e-9 >= m_rate and m_rate + 1e-9 >= r_rate):
        raise ValueError(f"三率防倒挂断言失败：E={e_rate}, M={m_rate}, R={r_rate}")

    return {
        "sample_count": total,
        "exposure_count": e_cnt,
        "mention_count": m_cnt,
        "recommend_count": r_cnt,
        "exposure_rate": e_rate,
        "mention_rate": m_rate,
        "recommendation_rate": r_rate,
    }


def wilson_confidence_interval(
    successes: int,
    total: int,
    *,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """计算二项分布比例的 Wilson Score 95% 置信区间（辅区间，精确匹配 statsmodels）。"""
    if total <= 0:
        return 0.0, 0.0
    k = max(0, min(int(successes), int(total)))
    n = float(total)
    p = k / n
    z = NormalDist().inv_cdf(1.0 - alpha / 2.0)
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half_width = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    low = max(0.0, round(center - half_width, 4))
    high = min(1.0, round(center + half_width, 4))
    return low, high


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    """线性插值分位数（q in [0, 1]）。"""
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def question_bootstrap_ci(
    question_values: Sequence[float],
    *,
    alpha: float = 0.05,
    iters: int = 2000,
    seed: int = 42,
) -> tuple[float, float]:
    """以问题为抽样单元执行 Bootstrap 重采样，返回主 95% 置信区间。"""
    n = len(question_values)
    if n == 0:
        return 0.0, 0.0
    if n == 1:
        v = round(float(question_values[0]), 4)
        return v, v

    vals = [float(v) for v in question_values]
    rng = random.Random(seed)
    boot_means: list[float] = []
    for _ in range(iters):
        draw = rng.choices(vals, k=n)
        boot_means.append(sum(draw) / n)
    boot_means.sort()
    low = _percentile(boot_means, alpha / 2.0)
    high = _percentile(boot_means, 1.0 - alpha / 2.0)
    return round(low, 4), round(high, 4)


def compute_visibility_metrics(
    samples: Sequence[Mapping[str, Any]],
    *,
    position_decay: float = 0.90,
    alpha: float = 0.05,
    bootstrap_iters: int = 2000,
    seed: int = 42,
) -> dict[str, Any]:
    """计算完整可见度指标组（含三率、95% Bootstrap/Wilson 区间、位置加权、SoV、引用份额与事实准确率）。"""
    emr = compute_emr_rates(samples)
    total = emr["sample_count"]
    if total == 0:
        return {
            **emr,
            "question_count": 0,
            "weighted_visibility": 0.0,
            "top1_rate": 0.0,
            "share_of_voice": 0.0,
            "citation_share": 0.0,
            "fact_accuracy": None,
            "negative_rate": 0.0,
            "ci_bootstrap": {
                "exposure_rate": [0.0, 0.0],
                "mention_rate": [0.0, 0.0],
                "recommendation_rate": [0.0, 0.0],
                "weighted_visibility": [0.0, 0.0],
            },
            "ci_wilson": {
                "exposure_rate": [0.0, 0.0],
                "mention_rate": [0.0, 0.0],
                "recommendation_rate": [0.0, 0.0],
            },
        }

    weighted_sum = 0.0
    top1_cnt = 0
    neg_cnt = 0
    self_mentions_sum = 0
    all_entity_mentions_sum = 0
    self_cites_sum = 0
    all_cites_sum = 0
    consistent_sum = 0
    conflict_sum = 0

    by_q: dict[str, list[dict[str, float]]] = defaultdict(list)

    for idx, item in enumerate(samples):
        qid = str(item.get("question_id") or f"q_{idx}")
        is_mentioned = bool(item.get("is_mentioned", False))
        has_self_cite = bool(item.get("has_self_citation", False))
        is_recommended = bool(item.get("is_recommended", False))
        stance = str(item.get("stance") or "neutral")
        rank = item.get("rank_position")

        e_val = 1.0 if (is_mentioned or has_self_cite) else 0.0
        m_val = 1.0 if is_mentioned else 0.0
        r_val = 1.0 if (is_recommended and stance != "negative") else 0.0

        w_val = 0.0
        if is_mentioned and isinstance(rank, int) and rank >= 1:
            w_val = position_decay ** (rank - 1)
            if rank == 1:
                top1_cnt += 1
        weighted_sum += w_val

        if is_mentioned and stance == "negative":
            neg_cnt += 1

        self_mentions_sum += 1 if is_mentioned else 0
        all_entity_mentions_sum += max(
            1 if is_mentioned else 0,
            int(item.get("total_entity_mentions_in_answer") or 0),
        )
        self_cites_sum += int(item.get("self_citation_count") or 0)
        all_cites_sum += int(item.get("total_citation_count") or 0)
        consistent_sum += int(item.get("consistent_claims") or 0)
        conflict_sum += int(item.get("conflict_claims") or 0)

        by_q[qid].append({"e": e_val, "m": m_val, "r": r_val, "w": w_val})

    q_e_means = [sum(x["e"] for x in rows) / len(rows) for rows in by_q.values()]
    q_m_means = [sum(x["m"] for x in rows) / len(rows) for rows in by_q.values()]
    q_r_means = [sum(x["r"] for x in rows) / len(rows) for rows in by_q.values()]
    q_w_means = [sum(x["w"] for x in rows) / len(rows) for rows in by_q.values()]

    claims_denom = consistent_sum + conflict_sum
    fact_accuracy = round(consistent_sum / claims_denom, 4) if claims_denom > 0 else None

    return {
        **emr,
        "question_count": len(by_q),
        "weighted_visibility": round(weighted_sum / total, 4),
        "top1_rate": round(top1_cnt / total, 4),
        "share_of_voice": (
            round(self_mentions_sum / all_entity_mentions_sum, 4)
            if all_entity_mentions_sum > 0
            else 0.0
        ),
        "citation_share": (
            round(self_cites_sum / all_cites_sum, 4) if all_cites_sum > 0 else 0.0
        ),
        "fact_accuracy": fact_accuracy,
        "negative_rate": round(neg_cnt / total, 4),
        "ci_bootstrap": {
            "exposure_rate": list(
                question_bootstrap_ci(q_e_means, alpha=alpha, iters=bootstrap_iters, seed=seed)
            ),
            "mention_rate": list(
                question_bootstrap_ci(q_m_means, alpha=alpha, iters=bootstrap_iters, seed=seed)
            ),
            "recommendation_rate": list(
                question_bootstrap_ci(q_r_means, alpha=alpha, iters=bootstrap_iters, seed=seed)
            ),
            "weighted_visibility": list(
                question_bootstrap_ci(q_w_means, alpha=alpha, iters=bootstrap_iters, seed=seed)
            ),
        },
        "ci_wilson": {
            "exposure_rate": list(
                wilson_confidence_interval(emr["exposure_count"], total, alpha=alpha)
            ),
            "mention_rate": list(
                wilson_confidence_interval(emr["mention_count"], total, alpha=alpha)
            ),
            "recommendation_rate": list(
                wilson_confidence_interval(emr["recommend_count"], total, alpha=alpha)
            ),
        },
    }


def compute_api_app_consistency(
    api_question_rates: Mapping[str, float],
    app_question_mentions: Mapping[str, bool],
    *,
    api_mention_threshold: float = 0.50,
) -> dict[str, Any]:
    """计算 API 代理通道（多数表决）与 C 端校准通道的同题提及一致性系数。"""
    common_qids = sorted(set(api_question_rates.keys()) & set(app_question_mentions.keys()))
    if not common_qids:
        return {
            "compared_questions": 0,
            "matched_questions": 0,
            "consistency_rate": None,
            "threshold": api_mention_threshold,
        }

    matched = 0
    for qid in common_qids:
        api_pred = float(api_question_rates[qid]) >= api_mention_threshold
        app_pred = bool(app_question_mentions[qid])
        if api_pred == app_pred:
            matched += 1

    return {
        "compared_questions": len(common_qids),
        "matched_questions": matched,
        "consistency_rate": round(matched / len(common_qids), 4),
        "threshold": api_mention_threshold,
    }


def compute_did_with_bootstrap(
    treatment_deltas: Sequence[float],
    control_deltas: Sequence[float],
    *,
    alpha: float = 0.05,
    iters: int = 2000,
    seed: int = 42,
) -> dict[str, Any]:
    """计算对照组双重差分（DiD）点估计与题级独立配对 Bootstrap 95% 置信区间。"""
    t_vals = [float(x) for x in treatment_deltas]
    c_vals = [float(x) for x in control_deltas]

    t_mean = sum(t_vals) / len(t_vals) if t_vals else 0.0
    c_mean = sum(c_vals) / len(c_vals) if c_vals else 0.0
    did_point = round(t_mean - c_mean, 4)

    if not t_vals or not c_vals:
        return {
            "treatment_questions": len(t_vals),
            "control_questions": len(c_vals),
            "treatment_mean_delta": round(t_mean, 4),
            "control_mean_delta": round(c_mean, 4),
            "did_point": did_point,
            "ci_95": [did_point, did_point],
            "is_statistically_positive": False,
        }

    rng = random.Random(seed)
    nt = len(t_vals)
    nc = len(c_vals)
    boot_dids: list[float] = []
    for _ in range(iters):
        t_draw = sum(rng.choices(t_vals, k=nt)) / nt
        c_draw = sum(rng.choices(c_vals, k=nc)) / nc
        boot_dids.append(t_draw - c_draw)
    boot_dids.sort()
    ci_low = round(_percentile(boot_dids, alpha / 2.0), 4)
    ci_high = round(_percentile(boot_dids, 1.0 - alpha / 2.0), 4)

    return {
        "treatment_questions": nt,
        "control_questions": nc,
        "treatment_mean_delta": round(t_mean, 4),
        "control_mean_delta": round(c_mean, 4),
        "did_point": did_point,
        "ci_95": [ci_low, ci_high],
        "is_statistically_positive": ci_low > 0.0,
    }


def aggregate_source_battlemap(
    citations: Sequence[Mapping[str, Any]],
    *,
    top_n: int = 15,
) -> dict[str, Any]:
    """汇总有效样本中的 AI 引用信源域名与平台类型分布（信源作战图）。"""
    total = len(citations)
    if total == 0:
        return {
            "total_citations": 0,
            "unique_domains": 0,
            "by_platform_type": [],
            "top_domains": [],
        }

    domain_counter: Counter[str] = Counter()
    domain_platform: dict[str, str] = {}
    domain_self: dict[str, bool] = {}
    platform_counter: Counter[str] = Counter()

    for c in citations:
        dom = str(c.get("domain") or "unknown").strip().lower() or "unknown"
        ptype = str(c.get("platform_type") or "other").strip() or "other"
        is_self = bool(c.get("is_self_owned", False))
        domain_counter[dom] += 1
        platform_counter[ptype] += 1
        if dom not in domain_platform:
            domain_platform[dom] = ptype
        if is_self:
            domain_self[dom] = True

    top_domains = [
        {
            "domain": dom,
            "platform_type": domain_platform.get(dom, "other"),
            "count": cnt,
            "share": round(cnt / total, 4),
            "is_self_owned": domain_self.get(dom, False),
        }
        for dom, cnt in domain_counter.most_common(top_n)
    ]
    by_platform = [
        {
            "platform_type": ptype,
            "count": cnt,
            "share": round(cnt / total, 4),
        }
        for ptype, cnt in platform_counter.most_common()
    ]
    return {
        "total_citations": total,
        "unique_domains": len(domain_counter),
        "by_platform_type": by_platform,
        "top_domains": top_domains,
    }


def compute_platform_performance_metrics(
    samples: Sequence[Mapping[str, Any]],
    domain_counts: Mapping[str, int],
    *,
    alpha: float = 0.05,
    top_n: int = 3,
) -> dict[str, Any]:
    """计算单个 AI 平台/通道的动态聚合指标：提及率、推荐率、引用份额、Wilson 95% CI 与 Top3 引用域名。"""
    n = len(samples)
    if n == 0:
        return {
            "tested": False,
            "valid_sample_count": 0,
            "mention_count": 0,
            "recommend_count": 0,
            "mention_rate": None,
            "mention_ci_wilson": None,
            "recommendation_rate": None,
            "recommendation_ci_wilson": None,
            "citation_share": None,
            "total_citations": 0,
            "self_citations": 0,
            "top_cited_domains": [],
        }

    emr = compute_emr_rates(samples)
    total_cites = sum(int(s.get("total_citation_count") or 0) for s in samples)
    self_cites = sum(int(s.get("self_citation_count") or 0) for s in samples)
    cite_share = round(self_cites / total_cites, 4) if total_cites > 0 else 0.0

    top_domains: list[dict[str, Any]] = []
    if total_cites > 0 and domain_counts:
        sorted_doms = sorted(domain_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]
        top_domains = [
            {
                "domain": dom,
                "count": int(cnt),
                "share_pct": round((cnt / total_cites) * 100.0, 1),
            }
            for dom, cnt in sorted_doms
            if dom and cnt > 0
        ]

    return {
        "tested": True,
        "valid_sample_count": n,
        "mention_count": emr["mention_count"],
        "recommend_count": emr["recommend_count"],
        "mention_rate": emr["mention_rate"],
        "mention_ci_wilson": list(wilson_confidence_interval(emr["mention_count"], n, alpha=alpha)),
        "recommendation_rate": emr["recommendation_rate"],
        "recommendation_ci_wilson": list(wilson_confidence_interval(emr["recommend_count"], n, alpha=alpha)),
        "citation_share": cite_share,
        "total_citations": total_cites,
        "self_citations": self_cites,
        "top_cited_domains": top_domains,
    }


__all__ = [
    "_to_utc_datetime",
    "aggregate_source_battlemap",
    "build_action_timeline_markers",
    "compute_action_url_hit_rate",
    "compute_api_app_consistency",
    "compute_did_with_bootstrap",
    "compute_emr_rates",
    "compute_platform_performance_metrics",
    "compute_visibility_metrics",
    "question_bootstrap_ci",
    "wilson_confidence_interval",
]
