"""采样统计、MDE 提示、有效样本过滤与通道健康检查纯函数（严禁 IO 或数据库依赖）。

遵循 docs/SPEC.md 3.1 / 3.4 / 附录 B 与 docs/OPEN_QUESTIONS.md (OQ-01 方案 A)：
- 唯一计算源原则：Service 层与前端禁止重复实现。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from statistics import NormalDist
from typing import Any


def calculate_mde(
    n_questions: int,
    baseline_rate: float = 0.20,
    *,
    alpha: float = 0.05,
    power: float = 0.80,
) -> dict[str, Any]:
    """计算给定题目样本量与基线率下，双侧比例检验可稳定检出的最小绝对提升（MDE）。"""
    if n_questions <= 0:
        return {
            "n_questions": 0,
            "baseline_rate": round(baseline_rate, 4),
            "alpha": alpha,
            "power": power,
            "mde_abs": None,
            "detectable_target_rate": None,
            "adequacy": "insufficient",
            "message": "考核题数为 0，无法评估统计检验力，请先勾选并冻结非品牌考核题库。",
        }

    p0 = min(0.95, max(0.01, float(baseline_rate)))
    dist = NormalDist()
    z_alpha = dist.inv_cdf(1.0 - alpha / 2.0)
    z_beta = dist.inv_cdf(power)

    # 通过二分查找求解满足统计功效要求的最小正提升 delta
    low, high = 0.001, 1.0 - p0
    for _ in range(40):
        mid = (low + high) / 2.0
        p1 = p0 + mid
        p_bar = 0.5 * (p0 + p1)
        needed_n = (
            (z_alpha * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
             + z_beta * math.sqrt(p0 * (1.0 - p0) + p1 * (1.0 - p1)))
            / mid
        ) ** 2
        if needed_n <= n_questions:
            high = mid
        else:
            low = mid

    mde_abs = round(min(1.0 - p0, high), 4)
    target_rate = round(min(1.0, p0 + mde_abs), 4)

    if mde_abs > 0.25:
        adequacy = "trend_only"
        msg = (
            f"当前考核题数 {n_questions} 题（基线按 {p0:.0%} 估算），"
            f"仅能稳定检出 ≥ {mde_abs:.1%} 的大幅提升（目标达 {target_rate:.1%}），"
            "本轮结果主要看大趋势；如需精细考核建议补充到 60–200 题。"
        )
    elif mde_abs > 0.15:
        adequacy = "moderate"
        msg = (
            f"当前考核题数 {n_questions} 题（基线按 {p0:.0%} 估算），"
            f"最小可检测变化 MDE ≈ {mde_abs:.1%}（可检出 {p0:.0%} → {target_rate:.1%}），适合常规月度考核。"
        )
    else:
        adequacy = "strong"
        msg = (
            f"当前考核题数 {n_questions} 题，统计检验力充足，"
            f"最小可检测变化 MDE ≈ {mde_abs:.1%}（可检出 {p0:.0%} → {target_rate:.1%}）。"
        )

    return {
        "n_questions": int(n_questions),
        "baseline_rate": round(p0, 4),
        "alpha": alpha,
        "power": power,
        "mde_abs": mde_abs,
        "detectable_target_rate": target_rate,
        "adequacy": adequacy,
        "message": msg,
    }


def evaluate_answer_validity(
    success: bool,
    answer_text: str,
    *,
    require_search: bool,
    search_triggered: bool,
    is_question_in_frozen_set: bool,
    fingerprint_matches: bool,
    run_suspected_outage: bool,
    min_answer_chars: int,
    refusal_keywords: Sequence[str],
    truncated: bool = False,
) -> tuple[bool, str | None]:
    """严格按 OQ-01 方案 A（附录 B 6 条件 + min_answer_chars）判定样本是否有效。"""
    if not success:
        return False, "request_failed"

    cleaned = (answer_text or "").strip()
    if len(cleaned) < min_answer_chars:
        return False, "empty_or_too_short"

    if truncated:
        return False, "truncated"

    lowered = cleaned.lower()
    if any(kw.strip().lower() in lowered for kw in refusal_keywords if kw.strip()):
        return False, "refusal_detected"

    if require_search and not search_triggered:
        return False, "search_not_triggered"

    if not is_question_in_frozen_set:
        return False, "not_in_frozen_set"

    if not fingerprint_matches:
        return False, "fingerprint_mismatch"

    if run_suspected_outage:
        return False, "run_suspected_outage"

    return True, None


def evaluate_channel_health(
    current_metrics: Mapping[str, float],
    previous_metrics: Mapping[str, float] | None,
    *,
    drop_threshold: float,
) -> dict[str, Any]:
    """比对当前批次与同通道上一正常批次的健康指标，骤降超阈值自动标为疑似故障。"""
    curr_success = float(current_metrics.get("success_rate", 0.0))
    curr_search = float(current_metrics.get("search_trigger_rate", 0.0))
    curr_cites = float(current_metrics.get("avg_citations", 0.0))

    drop_reasons: list[str] = []

    if curr_success < (1.0 - drop_threshold):
        drop_reasons.append(
            f"请求成功率过低（{curr_success:.1%} < {1.0 - drop_threshold:.1%}）"
        )

    if previous_metrics is not None:
        checks = [
            ("success_rate", "请求成功率", curr_success),
            ("search_trigger_rate", "联网触发率", curr_search),
            ("avg_citations", "平均引用条数", curr_cites),
        ]
        for key, label, curr_val in checks:
            prev_val = float(previous_metrics.get(key, 0.0))
            if prev_val > 0.0:
                drop_ratio = (prev_val - curr_val) / prev_val
                if drop_ratio > drop_threshold:
                    drop_reasons.append(
                        f"{label}相对上次正常批次骤降 {drop_ratio:.1%}（{prev_val:.2f} → {curr_val:.2f}，阈值 {drop_threshold:.0%}）"
                    )

    return {
        "is_suspected_outage": len(drop_reasons) > 0,
        "drop_threshold": drop_threshold,
        "drop_reasons": drop_reasons,
        "compared_with_previous": previous_metrics is not None,
    }
