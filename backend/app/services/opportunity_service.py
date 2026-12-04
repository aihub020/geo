"""蓝海机会卡生成、能力匹配、多租户查询与一键转入问题库服务（T-13）。

硬红线：
1. 计算企业能力匹配度 M 时，仅允许读取 status IN ('verified', 'client_signed') 的已核验事实卡；
2. 严禁跨工作区查询或修改机会卡（全链路强制过滤 workspace_id）；
3. 报告与摘要措辞统一使用「信号显示」「建议验证」，严禁承诺性表述。
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import IndustryPackConfig, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Entity,
    EntityRole,
    EvidenceItem,
    EvidenceSourceType,
    FactCard,
    FactCardStatus,
    Inquiry,
    MarketSignal,
    MonitoringRun,
    MonitoringRunStatus,
    OpportunityCard,
    OpportunityConfidence,
    OpportunityStatus,
    Question,
    QuestionQuadrant,
    QuestionSourceType,
    SignalTopic,
)
from app.metrics.opportunities import compute_capability_match, score_opportunity
from app.providers.signals.base import is_simulated_raw
from app.metrics.quadrant import calculate_hhi
from app.metrics.trends import compute_trend_acceleration
from app.services import question_service, topic_service, workspace_service

_VERIFIED_FACT_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)

_EVIDENCE_TYPE_LABELS = {
    "signal:paper": "学术论文信号",
    "signal:policy_or_announcement": "政策/扩产公告",
    "signal:page_change": "页面变更监测",
    "signal:search_suggest": "搜索联想词线索",
    "signal:competitor_spike": "竞品 AI 声量异动",
    "inquiry": "脱敏客户询盘",
    "answer": "AI 实测回答",
}



def _serialize_card(
    card: OpportunityCard,
    evidences: list[EvidenceItem],
    linked_question_count: int,
) -> dict[str, Any]:
    scores_meta = dict(card.scores_json or {})
    return {
        "id": card.id,
        "workspace_id": card.workspace_id,
        "title": card.title,
        "summary": card.summary,
        "scores_json": scores_meta,
        "total_score": float(card.total_score),
        "confidence": card.confidence.value,
        "time_window": card.time_window,
        "recommended_actions": list(card.recommended_actions or []),
        "status": card.status.value,
        "linked_question_count": linked_question_count,
        "evidence_items": [
            {
                "id": ev.id,
                "source_type": ev.source_type.value,
                "source_id": ev.source_id,
                "excerpt": ev.excerpt,
                "url": ev.url,
            }
            for ev in evidences
        ],
        "created_at": card.created_at.isoformat() if card.created_at else None,
        "updated_at": card.updated_at.isoformat() if card.updated_at else None,
    }


def list_workspace_opportunities(
    db: Session,
    workspace_id: str,
    *,
    confidence: str | None = None,
    status: str | None = None,
    min_score: float | None = None,
) -> dict[str, Any]:
    """按 workspace_id 硬隔离查询蓝海机会卡及关联证据与问题数。"""
    ws = workspace_service.get_workspace(db, workspace_id)

    stmt = (
        select(OpportunityCard)
        .where(OpportunityCard.workspace_id == ws.id)
        .order_by(OpportunityCard.total_score.desc(), OpportunityCard.created_at.desc())
    )
    all_cards = list(db.scalars(stmt).all())

    verified_fact_count = db.scalar(
        select(func.count(FactCard.id)).where(
            FactCard.workspace_id == ws.id,
            FactCard.status.in_(_VERIFIED_FACT_STATUSES),
        )
    ) or 0

    filtered: list[OpportunityCard] = []
    for card in all_cards:
        if confidence and card.confidence.value != confidence:
            continue
        if status and card.status.value != status:
            continue
        if min_score is not None and float(card.total_score) < min_score:
            continue
        filtered.append(card)

    card_ids = [c.id for c in filtered]
    ev_by_card: dict[str, list[EvidenceItem]] = {cid: [] for cid in card_ids}
    q_count_by_card: dict[str, int] = {cid: 0 for cid in card_ids}

    if card_ids:
        for ev in db.scalars(
            select(EvidenceItem).where(
                EvidenceItem.workspace_id == ws.id,
                EvidenceItem.opportunity_card_id.in_(card_ids),
            )
        ).all():
            ev_by_card[ev.opportunity_card_id].append(ev)

        rows = db.execute(
            select(Question.opportunity_card_id, func.count(Question.id))
            .where(
                Question.workspace_id == ws.id,
                Question.opportunity_card_id.in_(card_ids),
            )
            .group_by(Question.opportunity_card_id)
        ).all()
        for cid, cnt in rows:
            if cid:
                q_count_by_card[str(cid)] = int(cnt)

    serialized = [
        _serialize_card(c, ev_by_card.get(c.id, []), q_count_by_card.get(c.id, 0))
        for c in filtered
    ]
    credible_count = sum(1 for c in all_cards if c.confidence == OpportunityConfidence.CREDIBLE)
    accepted_count = sum(1 for c in all_cards if c.status == OpportunityStatus.ACCEPTED)

    return {
        "workspace_id": ws.id,
        "industry_pack": ws.industry_pack,
        "verified_fact_count": int(verified_fact_count),
        "card_count": len(serialized),
        "total_cards": len(all_cards),
        "credible_count": credible_count,
        "accepted_count": accepted_count,
        "cards": serialized,
    }


def update_opportunity_status(
    db: Session,
    workspace_id: str,
    card_id: str,
    status: str,
    dismiss_reason: str | None = None,
) -> dict[str, Any]:
    """更新机会卡采纳/驳回状态（驳回时若附带原因，自动写入工作区人工纠偏记忆）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    card = db.scalar(
        select(OpportunityCard).where(
            OpportunityCard.id == card_id,
            OpportunityCard.workspace_id == ws.id,
        )
    )
    if card is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在机会卡 '{card_id}'",
            http_status=404,
        )

    card.status = OpportunityStatus(status)
    db.commit()
    db.refresh(card)

    memory_created: dict[str, Any] | None = None
    if card.status == OpportunityStatus.DISMISSED and dismiss_reason and dismiss_reason.strip():
        memory_created = workspace_service.add_correction_memory(
            db,
            ws.id,
            category="opportunity_reject",
            content=f"驳回蓝海机会「{card.title}」：{dismiss_reason.strip()}",
            source="蓝海雷达驳回自动沉淀",
        )

    evs = list(
        db.scalars(
            select(EvidenceItem).where(
                EvidenceItem.workspace_id == ws.id,
                EvidenceItem.opportunity_card_id == card.id,
            )
        ).all()
    )
    q_cnt = (
        db.scalar(
            select(func.count(Question.id)).where(
                Question.workspace_id == ws.id,
                Question.opportunity_card_id == card.id,
            )
        )
        or 0
    )
    serialized = _serialize_card(card, evs, int(q_cnt))
    if memory_created is not None:
        serialized["correction_memory_added"] = memory_created
    return serialized


def promote_opportunity_to_questions(
    db: Session,
    workspace_id: str,
    card_id: str,
) -> dict[str, Any]:
    """采纳蓝海机会卡并将其绑定到已入库的真实买家需求词（严禁硬拼假模板问句）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    card = db.scalar(
        select(OpportunityCard).where(
            OpportunityCard.id == card_id,
            OpportunityCard.workspace_id == ws.id,
        )
    )
    if card is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在机会卡 '{card_id}'",
            http_status=404,
        )

    linked_questions: list[Question] = []
    source_qid = str((card.scores_json or {}).get("question_id") or "").strip()
    if source_qid:
        q = db.scalar(
            select(Question).where(
                Question.id == source_qid,
                Question.workspace_id == ws.id,
            )
        )
        if q is not None:
            q.opportunity_card_id = card.id
            q.quadrant = QuestionQuadrant.BLUE_OCEAN
            linked_questions.append(q)

    if not linked_questions:
        linked_questions = list(
            db.scalars(
                select(Question).where(
                    Question.workspace_id == ws.id,
                    Question.opportunity_card_id == card.id,
                )
            ).all()
        )

    card.status = OpportunityStatus.ACCEPTED
    db.commit()
    for q in linked_questions:
        db.refresh(q)

    return {
        "workspace_id": ws.id,
        "card_id": card.id,
        "card_status": card.status.value,
        "created_count": len(linked_questions),
        "skipped_duplicate_count": 0,
        "questions": [
            {
                "id": q.id,
                "text": q.text,
                "intent": q.intent.value,
                "buyer_role": q.buyer_role.value,
                "is_branded": q.is_branded,
                "source_type": q.source_type.value,
                "source_evidence": q.source_evidence,
                "opportunity_card_id": q.opportunity_card_id,
            }
            for q in linked_questions
        ],
    }


from app.services.opportunity_analyzer import (  # noqa: E402
    _build_recommended_actions,
    _match_keywords,
    analyze_workspace_opportunities,
)
