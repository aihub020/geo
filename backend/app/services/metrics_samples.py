"""指标聚合底层样本提取与回答挑选纯辅助函数。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Citation,
    Entity,
    EntityRole,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    Question,
)

def _pick_target_run(
    db: Session,
    workspace_id: str,
    run_id: str | None,
) -> MonitoringRun | None:
    if run_id:
        run = db.scalar(
            select(MonitoringRun).where(
                MonitoringRun.id == run_id,
                MonitoringRun.workspace_id == workspace_id,
            )
        )
        if run is None:
            raise AppError(
                code=ErrorCode.RESOURCE_NOT_FOUND,
                message=f"当前工作区中不存在采集批次 '{run_id}'",
                http_status=404,
            )
        return run

    # 优先选取最近一个已完成的 API 实测批次，否则选取最近一个已完成的任意非拒批批次
    preferred = db.scalar(
        select(MonitoringRun)
        .where(
            MonitoringRun.workspace_id == workspace_id,
            MonitoringRun.run_type != MonitoringRunType.CALIBRATION,
            MonitoringRun.status == MonitoringRunStatus.COMPLETED,
        )
        .order_by(MonitoringRun.created_at.desc())
        .limit(1)
    )
    if preferred is not None:
        return preferred

    return db.scalar(
        select(MonitoringRun)
        .where(
            MonitoringRun.workspace_id == workspace_id,
            MonitoringRun.status == MonitoringRunStatus.COMPLETED,
        )
        .order_by(MonitoringRun.created_at.desc())
        .limit(1)
    )


def _extract_run_samples(
    db: Session,
    workspace_id: str,
    run: MonitoringRun,
    entities: list[Entity],
    judge_version: str | None = None,
) -> dict[str, Any]:
    """抽取单批次有效样本并按我方与各追踪实体构造纯函数输入集合。"""
    excluded_from_report = run.status in {
        MonitoringRunStatus.SUSPECTED_OUTAGE,
        MonitoringRunStatus.JUDGE_BUG_BLOCKED,
        MonitoringRunStatus.BUDGET_REJECTED,
    }
    if excluded_from_report:
        return {
            "excluded_from_report": True,
            "excluded_reason": f"批次状态为 {run.status.value}，依据附录 B 规则不计入有效报表",
            "judge_version": None,
            "needs_judge": False,
            "self_samples": [],
            "entity_samples": {e.id: [] for e in entities},
            "citations_flat": [],
        }

    records = list(
        db.scalars(
            select(AnswerRecord).where(
                AnswerRecord.workspace_id == workspace_id,
                AnswerRecord.run_id == run.id,
                AnswerRecord.is_valid.is_(True),
            )
        ).all()
    )
    record_ids = [r.id for r in records]
    if not record_ids:
        return {
            "excluded_from_report": False,
            "excluded_reason": None,
            "judge_version": None,
            "needs_judge": False,
            "self_samples": [],
            "entity_samples": {e.id: [] for e in entities},
            "citations_flat": [],
        }

    mentions_all = list(
        db.scalars(
            select(AnswerMention)
            .where(
                AnswerMention.workspace_id == workspace_id,
                AnswerMention.answer_record_id.in_(record_ids),
            )
            .order_by(AnswerMention.created_at.desc())
        ).all()
    )
    if not mentions_all:
        return {
            "excluded_from_report": False,
            "excluded_reason": None,
            "judge_version": None,
            "needs_judge": True,
            "self_samples": [],
            "entity_samples": {e.id: [] for e in entities},
            "citations_flat": [],
        }

    target_version = judge_version or mentions_all[0].judge_version
    mentions = [m for m in mentions_all if m.judge_version == target_version]
    mentions_by_rec: dict[str, dict[str, AnswerMention]] = defaultdict(dict)
    for m in mentions:
        mentions_by_rec[m.answer_record_id][m.entity_id] = m

    cites = list(
        db.scalars(
            select(Citation).where(
                Citation.workspace_id == workspace_id,
                Citation.answer_record_id.in_(record_ids),
            )
        ).all()
    )
    cites_by_rec: dict[str, list[Citation]] = defaultdict(list)
    for c in cites:
        cites_by_rec[c.answer_record_id].append(c)

    self_ids = {e.id for e in entities if e.role == EntityRole.SELF}
    self_samples: list[dict[str, Any]] = []
    entity_samples: dict[str, list[dict[str, Any]]] = {e.id: [] for e in entities}
    citations_flat: list[dict[str, Any]] = []

    for rec in records:
        rec_mentions = mentions_by_rec.get(rec.id, {})
        rec_cites = cites_by_rec.get(rec.id, [])
        total_entity_mentions = sum(1 for m in rec_mentions.values() if m.is_mentioned)
        total_cites = len(rec_cites)

        for c in rec_cites:
            citations_flat.append(
                {
                    "domain": c.domain,
                    "platform_type": c.platform_type or "other",
                    "is_self_owned": bool(
                        (c.matched_entity_id in self_ids) or c.matched_action_log_id
                    ),
                }
            )

        # 1. 我方聚合样本（支持多关联主体合并为我方品牌总体口径）
        self_ms = [rec_mentions[eid] for eid in self_ids if eid in rec_mentions]
        self_mentioned = any(m.is_mentioned for m in self_ms)
        self_ranks = [m.rank_position for m in self_ms if m.is_mentioned and m.rank_position]
        self_rank = min(self_ranks) if self_ranks else None
        self_neg = any(m.is_mentioned and m.stance == MentionStance.NEGATIVE for m in self_ms)
        self_pos = any(m.is_mentioned and m.stance == MentionStance.POSITIVE for m in self_ms)
        self_stance = "negative" if self_neg else ("positive" if self_pos else "neutral")
        self_rec = any(m.is_recommended for m in self_ms) and not self_neg

        self_cite_cnt = sum(
            1
            for c in rec_cites
            if (c.matched_entity_id in self_ids) or c.matched_action_log_id
        )
        consistent_cnt = 0
        conflict_cnt = 0
        for m in self_ms:
            for ck in (m.claim_checks or []):
                if ck.get("result") == "consistent":
                    consistent_cnt += 1
                elif ck.get("result") == "conflict":
                    conflict_cnt += 1

        self_samples.append(
            {
                "question_id": rec.question_id,
                "is_mentioned": self_mentioned,
                "has_self_citation": self_cite_cnt > 0,
                "is_recommended": self_rec,
                "rank_position": self_rank,
                "stance": self_stance,
                "total_entity_mentions_in_answer": total_entity_mentions,
                "self_citation_count": self_cite_cnt,
                "total_citation_count": total_cites,
                "consistent_claims": consistent_cnt,
                "conflict_claims": conflict_cnt,
            }
        )

        # 2. 各追踪实体独立样本
        for ent in entities:
            m_obj = rec_mentions.get(ent.id)
            ent_cite_cnt = sum(1 for c in rec_cites if c.matched_entity_id == ent.id)
            ent_consistent = 0
            ent_conflict = 0
            if m_obj:
                for ck in (m_obj.claim_checks or []):
                    if ck.get("result") == "consistent":
                        ent_consistent += 1
                    elif ck.get("result") == "conflict":
                        ent_conflict += 1
            entity_samples[ent.id].append(
                {
                    "question_id": rec.question_id,
                    "is_mentioned": bool(m_obj.is_mentioned) if m_obj else False,
                    "has_self_citation": ent_cite_cnt > 0,
                    "is_recommended": bool(m_obj.is_recommended) if m_obj else False,
                    "rank_position": m_obj.rank_position if (m_obj and m_obj.is_mentioned) else None,
                    "stance": m_obj.stance.value if m_obj else "neutral",
                    "total_entity_mentions_in_answer": total_entity_mentions,
                    "self_citation_count": ent_cite_cnt,
                    "total_citation_count": total_cites,
                    "consistent_claims": ent_consistent,
                    "conflict_claims": ent_conflict,
                }
            )

    return {
        "excluded_from_report": False,
        "excluded_reason": None,
        "judge_version": target_version,
        "needs_judge": False,
        "self_samples": self_samples,
        "entity_samples": entity_samples,
        "citations_flat": citations_flat,
    }


def _compute_question_rate_map(
    samples: list[dict[str, Any]],
    *,
    position_decay: float,
) -> tuple[dict[str, float], dict[str, float]]:
    """按题目聚合提及率均值与位置加权可见度均值（用于一致性与 DiD 对比）。"""
    m_bucket: dict[str, list[float]] = defaultdict(list)
    w_bucket: dict[str, list[float]] = defaultdict(list)
    for s in samples:
        qid = str(s["question_id"])
        mentioned = bool(s["is_mentioned"])
        rank = s.get("rank_position")
        m_bucket[qid].append(1.0 if mentioned else 0.0)
        w_val = (position_decay ** (rank - 1)) if (mentioned and isinstance(rank, int) and rank >= 1) else 0.0
        w_bucket[qid].append(w_val)

    m_map = {qid: (sum(vals) / len(vals)) for qid, vals in m_bucket.items() if vals}
    w_map = {qid: (sum(vals) / len(vals)) for qid, vals in w_bucket.items() if vals}
    return m_map, w_map


def _normalize_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _pick_representative_answer(
    records: list[AnswerRecord],
    mentions_by_rec: dict[str, list[AnswerMention]],
    cites_by_rec: dict[str, list[Citation]],
    self_ids: set[str],
    action_map: dict[str, ActionLog],
) -> dict[str, Any] | None:
    """从同一问题多次重复采样中挑选最具代表性的有效回答原文（优先提及且推荐/位次靠前者）。"""
    if not records:
        return None

    scored: list[tuple[tuple[int, int, int, int], AnswerRecord, dict[str, Any]]] = []
    for rec in records:
        self_ms = [m for m in mentions_by_rec.get(rec.id, []) if m.entity_id in self_ids]
        mentioned = any(m.is_mentioned for m in self_ms)
        neg = any(m.is_mentioned and m.stance == MentionStance.NEGATIVE for m in self_ms)
        pos = any(m.is_mentioned and m.stance == MentionStance.POSITIVE for m in self_ms)
        recommended = any(m.is_recommended for m in self_ms) and not neg
        ranks = [m.rank_position for m in self_ms if m.is_mentioned and m.rank_position]
        rank = min(ranks) if ranks else None
        stance = "negative" if neg else ("positive" if pos else "neutral")

        rec_cites = cites_by_rec.get(rec.id, [])
        has_action_hit = any(c.matched_action_log_id is not None for c in rec_cites)
        score_key = (
            1 if has_action_hit else 0,
            1 if recommended else 0,
            1 if mentioned else 0,
            -(rank if rank is not None else 999),
        )
        cite_items = [
            {
                "citation_id": c.id,
                "raw_url": c.raw_url,
                "normalized_url": c.normalized_url,
                "domain": c.domain,
                "platform_type": c.platform_type or "other",
                "is_self_owned": bool(
                    (c.matched_entity_id in self_ids) or c.matched_action_log_id
                ),
                "matched_action_log_id": c.matched_action_log_id,
                "matched_action_platform": (
                    action_map[c.matched_action_log_id].platform
                    if c.matched_action_log_id and c.matched_action_log_id in action_map
                    else None
                ),
            }
            for c in rec_cites
        ]
        scored.append(
            (
                score_key,
                rec,
                {
                    "answer_record_id": rec.id,
                    "repeat_index": rec.repeat_index,
                    "answer_text": rec.answer_text,
                    "is_mentioned": mentioned,
                    "is_recommended": recommended,
                    "rank_position": rank,
                    "stance": stance,
                    "captured_at": rec.created_at.isoformat() if rec.created_at else None,
                    "citations": cite_items,
                },
            )
        )

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[0][2]
