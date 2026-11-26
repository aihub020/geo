"""蓝海商情与竞品 AI 声量异动指标纯函数（严禁任何 IO 或数据库依赖）。

遵循单一计算源原则（docs/METRICS.md 第五节）：
- 仅基于前后两轮有效样本统计，识别竞品提及率异常飙升；
- 所有阈值（最小有效样本数、最小绝对增幅、高危阈值、最小相对增幅）均由调用方从配置注入。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True, slots=True)
class EntityRunStat:
    """单轮批次内单个追踪实体的有效样本提及统计。"""

    entity_id: str
    entity_name: str
    role: str
    valid_samples: int
    mentioned_count: int
    recommended_count: int = 0


@dataclass(frozen=True, slots=True)
class CompetitorSpikeItem:
    """竞品 AI 声量异动检测输出项。"""

    entity_id: str
    entity_name: str
    prev_valid_samples: int
    curr_valid_samples: int
    prev_mention_rate: float
    curr_mention_rate: float
    delta_mention_rate: float
    relative_growth: float
    prev_recommendation_rate: float
    curr_recommendation_rate: float
    severity: Literal["high", "medium"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "entity_id": self.entity_id,
            "entity_name": self.entity_name,
            "prev_valid_samples": self.prev_valid_samples,
            "curr_valid_samples": self.curr_valid_samples,
            "prev_mention_rate": self.prev_mention_rate,
            "curr_mention_rate": self.curr_mention_rate,
            "delta_mention_rate": self.delta_mention_rate,
            "relative_growth": self.relative_growth,
            "prev_recommendation_rate": self.prev_recommendation_rate,
            "curr_recommendation_rate": self.curr_recommendation_rate,
            "severity": self.severity,
        }


def _coerce_stat(item: EntityRunStat | Mapping[str, Any]) -> EntityRunStat:
    if isinstance(item, EntityRunStat):
        return item
    return EntityRunStat(
        entity_id=str(item["entity_id"]),
        entity_name=str(item["entity_name"]),
        role=str(item["role"]),
        valid_samples=int(item.get("valid_samples", 0)),
        mentioned_count=int(item.get("mentioned_count", 0)),
        recommended_count=int(item.get("recommended_count", 0)),
    )


def detect_competitor_sov_spikes(
    prev_stats: Sequence[EntityRunStat | Mapping[str, Any]],
    curr_stats: Sequence[EntityRunStat | Mapping[str, Any]],
    *,
    min_valid_samples: int,
    min_delta_mention_rate: float,
    high_delta_mention_rate: float,
    min_relative_growth: float,
) -> list[CompetitorSpikeItem]:
    """对比前后两轮批次，识别竞品 AI 提及率显著突增的异动信号。"""
    prev_map = {
        stat.entity_id: stat
        for stat in (_coerce_stat(item) for item in prev_stats)
        if stat.role == "competitor"
    }
    curr_map = {
        stat.entity_id: stat
        for stat in (_coerce_stat(item) for item in curr_stats)
        if stat.role == "competitor"
    }

    spikes: list[CompetitorSpikeItem] = []
    for entity_id, curr in curr_map.items():
        prev = prev_map.get(entity_id)
        if prev is None:
            continue
        if prev.valid_samples < min_valid_samples or curr.valid_samples < min_valid_samples:
            continue

        prev_rate = prev.mentioned_count / prev.valid_samples
        curr_rate = curr.mentioned_count / curr.valid_samples
        delta = curr_rate - prev_rate

        if delta < min_delta_mention_rate:
            continue

        if prev_rate > 0.0:
            relative_growth = delta / prev_rate
            if relative_growth < min_relative_growth:
                continue
        else:
            relative_growth = 1.0 if curr_rate > 0.0 else 0.0

        prev_rec_rate = prev.recommended_count / prev.valid_samples
        curr_rec_rate = curr.recommended_count / curr.valid_samples
        severity: Literal["high", "medium"] = (
            "high" if delta >= high_delta_mention_rate else "medium"
        )
        spikes.append(
            CompetitorSpikeItem(
                entity_id=entity_id,
                entity_name=curr.entity_name,
                prev_valid_samples=prev.valid_samples,
                curr_valid_samples=curr.valid_samples,
                prev_mention_rate=round(prev_rate, 4),
                curr_mention_rate=round(curr_rate, 4),
                delta_mention_rate=round(delta, 4),
                relative_growth=round(relative_growth, 4),
                prev_recommendation_rate=round(prev_rec_rate, 4),
                curr_recommendation_rate=round(curr_rec_rate, 4),
                severity=severity,
            )
        )

    spikes.sort(key=lambda item: (item.delta_mention_rate, item.curr_mention_rate), reverse=True)
    return spikes
