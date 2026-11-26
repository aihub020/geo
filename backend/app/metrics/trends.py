"""动态主题周度统计与趋势加速度纯函数（严禁任何 IO 或数据库依赖）。

遵循单一计算源原则（docs/METRICS.md 第三节第 5 条）：
- 将公开商情信号按 ISO 自然周聚合为连续 2*W 周序列；
- 用普通最小二乘（OLS）线性斜率计算近 W 周相对前 W 周的趋势加速度；
- 当总文档数低于 min_docs 门槛时标记 is_qualified=False，防止极小样本虚高误导。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
import math
from typing import Any


def ols_slope(values: Sequence[float]) -> float:
    """计算等间隔时间序列 x=0..n-1 的普通最小二乘（OLS）线性斜率。"""
    n = len(values)
    if n < 2:
        return 0.0
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    numerator = sum((idx - x_mean) * (float(val) - y_mean) for idx, val in enumerate(values))
    denominator = sum((idx - x_mean) ** 2 for idx in range(n))
    if denominator <= 0.0:
        return 0.0
    return numerator / denominator


def _to_date(value: date | datetime) -> date:
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            return value.astimezone(timezone.utc).date()
        return value.date()
    return value


def build_weekly_series(
    dates: Sequence[date | datetime],
    *,
    window_weeks: int,
    reference_date: date | None = None,
) -> list[dict[str, Any]]:
    """按 ISO 自然周聚合文档数量并补齐连续 2 * window_weeks 周序列。"""
    normalized_dates = [_to_date(d) for d in dates]
    anchor = reference_date or (max(normalized_dates) if normalized_dates else datetime.now(timezone.utc).date())
    anchor_monday = anchor - timedelta(days=anchor.weekday())

    week_counts: Counter[tuple[int, int]] = Counter()
    for d in normalized_dates:
        iso_year, iso_week, _ = d.isocalendar()
        week_counts[(iso_year, iso_week)] += 1

    total_weeks = max(2, window_weeks * 2)
    series: list[dict[str, Any]] = []
    for offset in range(total_weeks - 1, -1, -1):
        monday = anchor_monday - timedelta(days=7 * offset)
        iso_year, iso_week, _ = monday.isocalendar()
        series.append(
            {
                "week": f"{iso_year}-W{iso_week:02d}",
                "count": int(week_counts.get((iso_year, iso_week), 0)),
            }
        )
    return series


def compute_trend_acceleration(
    weekly_counts: Sequence[Mapping[str, Any]],
    *,
    window_weeks: int,
    min_docs: int,
) -> dict[str, Any]:
    """基于周度计数序列计算前后窗口斜率差（趋势加速度）、门槛判定与 [0,1] 归一分。"""
    target_len = max(2, window_weeks * 2)
    raw_counts = [max(0, int(item.get("count", 0))) for item in weekly_counts]
    if len(raw_counts) < target_len:
        counts = [0] * (target_len - len(raw_counts)) + raw_counts
    else:
        counts = raw_counts[-target_len:]

    prev_counts = counts[:window_weeks]
    recent_counts = counts[window_weeks:]

    prev_slope = ols_slope(prev_counts)
    recent_slope = ols_slope(recent_counts)
    acceleration = recent_slope - prev_slope

    total_docs = sum(counts)
    prev_window_docs = sum(prev_counts)
    recent_window_docs = sum(recent_counts)
    is_qualified = total_docs >= min_docs

    # 平滑 Logistic 映射将加速度归一到 [0, 1]，未达最小样本门槛时封顶在 0.45
    clipped = max(-20.0, min(20.0, acceleration * 4.0))
    raw_score = 1.0 / (1.0 + math.exp(-clipped))
    growth_score = raw_score if is_qualified else min(raw_score, 0.45)

    if not is_qualified:
        trend_status = "insufficient_docs"
    elif acceleration >= 0.05:
        trend_status = "accelerating"
    elif acceleration <= -0.05:
        trend_status = "cooling"
    else:
        trend_status = "steady"

    return {
        "total_docs": int(total_docs),
        "prev_window_docs": int(prev_window_docs),
        "recent_window_docs": int(recent_window_docs),
        "prev_slope": round(prev_slope, 4),
        "recent_slope": round(recent_slope, 4),
        "growth_acceleration": round(acceleration, 4),
        "growth_score": round(growth_score, 4),
        "is_qualified": bool(is_qualified),
        "trend_status": trend_status,
    }
