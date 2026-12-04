"""机会雷达多源信号交叉计算与蓝海机会卡生成引擎。"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import IndustryPackConfig, get_config_bundle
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
    PresenceAudit,
    Question,
    QuestionQuadrant,
    QuestionSourceType,
    SignalTopic,
)
from app.metrics.opportunities import compute_capability_match, score_opportunity
from app.metrics.quadrant import calculate_hhi
from app.metrics.trends import compute_trend_acceleration
from app.providers.signals.base import is_simulated_raw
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

def _match_keywords(text: str, keywords: list[str]) -> list[str]:
    lowered = (text or "").lower()
    if not lowered:
        return []
    return [kw for kw in keywords if kw.strip() and kw.strip().lower() in lowered]


def _build_recommended_actions(
    topic_label: str,
    match_res: dict[str, Any],
    confidence: str,
    v_gap: float,
) -> list[str]:
    actions = [
        f"问题库动作：围绕「{topic_label}」一键生成选型、工况对比与合规问题，纳入下一轮基线/探索评测。",
    ]
    missing_kws = match_res.get("missing_keywords") or []
    if missing_kws:
        actions.append(
            f"事实底座补齐：建议补充并核验与「{'、'.join(missing_kws[:3])}」相关的检测报告、应用参数或案例事实卡。"
        )
    else:
        actions.append(
            f"语料编译建议：企业已具备匹配事实卡，建议优先在 L1 档案库与 L2 高权重平台上线「{topic_label}」专题参数页。"
        )
    if v_gap >= 0.60:
        actions.append("GEO 抢占策略：该方向 AI 可见度空白较高，建议发布带标准/CAS/参数表出处的中立选型科普内容。")
    else:
        actions.append("竞品对标策略：建议比对当前 AI 引用信源 URL，针对性补齐差异化技术参数对照。")
    if confidence == OpportunityConfidence.HYPOTHESIS.value:
        actions.append("验证提醒：当前仅命中单类独立证据，标为「假设」级机会，建议补充询盘或第二类信号源交叉验证。")
    return actions


def analyze_workspace_opportunities(db: Session, workspace_id: str) -> dict[str, Any]:
    """严格基于「已有真实买家需求词 + AI 实测回答中尚无固定头部推荐企业」计算生成《蓝海机会卡》。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    opp_cfg = bundle.settings.opportunity
    quad_thresholds = bundle.settings.quadrant.thresholds

    # 1. 加载工作区已核验事实卡（严格过滤状态）
    verified_facts = list(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == ws.id,
                FactCard.status.in_(_VERIFIED_FACT_STATUSES),
            )
        ).all()
    )
    verified_fact_texts = [
        f"{f.category} {f.subject} {f.attribute} {f.raw_value} {f.unit or ''} {f.source_excerpt or ''}"
        for f in verified_facts
    ]

    # 2. 加载真实买家需求词（非品牌、非淘汰词、非 AI 改写候选）
    real_questions = list(
        db.scalars(
            select(Question)
            .where(
                Question.workspace_id == ws.id,
                Question.is_branded.is_(False),
                Question.quadrant != QuestionQuadrant.DROP,
                Question.source_type != QuestionSourceType.LLM_EXPAND,
            )
            .order_by(Question.created_at.desc())
        ).all()
    )
    if not real_questions:
        return {
            "workspace_id": ws.id,
            "industry_pack": ws.industry_pack,
            "verified_fact_count": len(verified_facts),
            "card_count": 0,
            "total_cards": 0,
            "credible_count": 0,
            "accepted_count": 0,
            "cards": [],
            "message": "当前工作区尚无已入库的真实买家需求词，请先完成词库挖掘后再生成蓝海机会卡。",
        }

    # 3. 加载本工作区有效 AI 实测回答与实体提及（严禁无 AI 实测凭空编造蓝海卡）
    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    self_entity_ids = {e.id for e in entities if e.role == EntityRole.SELF}
    comp_entity_ids = {e.id for e in entities if e.role == EntityRole.COMPETITOR}

    q_ids = [q.id for q in real_questions]
    valid_records = list(
        db.scalars(
            select(AnswerRecord)
            .where(
                AnswerRecord.workspace_id == ws.id,
                AnswerRecord.question_id.in_(q_ids),
                AnswerRecord.is_valid.is_(True),
            )
            .order_by(AnswerRecord.created_at.desc())
        ).all()
    )
    if not valid_records:
        return {
            "workspace_id": ws.id,
            "industry_pack": ws.industry_pack,
            "verified_fact_count": len(verified_facts),
            "card_count": 0,
            "total_cards": 0,
            "credible_count": 0,
            "accepted_count": 0,
            "cards": [],
            "message": "当前真实买家需求词尚无有效 AI 实测回答，无法判定是否存在固定头部推荐企业；请先跑一轮 AI 实测后再生成蓝海机会卡。",
        }

    records_by_qid: dict[str, list[AnswerRecord]] = {}
    rec_ids: list[str] = []
    for rec in valid_records:
        records_by_qid.setdefault(rec.question_id, []).append(rec)
        rec_ids.append(rec.id)

    mentions_by_rec: dict[str, list[AnswerMention]] = {}
    if rec_ids:
        for m in db.scalars(
            select(AnswerMention).where(
                AnswerMention.workspace_id == ws.id,
                AnswerMention.answer_record_id.in_(rec_ids),
            )
        ).all():
            mentions_by_rec.setdefault(m.answer_record_id, []).append(m)

    # 4. 加载真实非模拟公开信号与脱敏询盘作为交叉证据
    public_signals = [
        row
        for row in db.scalars(
            select(MarketSignal)
            .where(
                MarketSignal.industry_pack == ws.industry_pack,
                MarketSignal.workspace_id.is_(None),
            )
            .order_by(MarketSignal.fetched_at.desc())
        ).all()
        if not is_simulated_raw(row.raw_json)
    ]
    inquiries = list(
        db.scalars(
            select(Inquiry)
            .where(Inquiry.workspace_id == ws.id)
            .order_by(Inquiry.occurred_at.desc())
            .limit(100)
        ).all()
    )

    existing_cards_by_title: dict[str, OpportunityCard] = {
        c.title: c
        for c in db.scalars(
            select(OpportunityCard).where(OpportunityCard.workspace_id == ws.id)
        ).all()
    }

    weights_dict = opp_cfg.weights.model_dump()
    source_demand_scores = bundle.settings.question_mining.source_demand_scores.model_dump()
    generated_titles: set[str] = set()

    for q in real_questions:
        q_recs = records_by_qid.get(q.id) or []
        if not q_recs:
            continue

        entity_mention_counts: Counter[str] = Counter()
        recommended_comp_counts: Counter[str] = Counter()
        self_hits = 0
        comp_hits = 0
        total_distinct_comp = 0
        for rec in q_recs:
            rec_mentions = mentions_by_rec.get(rec.id, [])
            rec_self_hit = False
            rec_comp_ids: set[str] = set()
            for m in rec_mentions:
                if not m.is_mentioned:
                    continue
                if m.entity_id in self_entity_ids:
                    rec_self_hit = True
                elif m.entity_id in comp_entity_ids:
                    rec_comp_ids.add(m.entity_id)
                    entity_mention_counts[m.entity_id] += 1
                    if m.is_recommended:
                        recommended_comp_counts[m.entity_id] += 1
            if rec_self_hit:
                self_hits += 1
            if rec_comp_ids:
                comp_hits += 1
                total_distinct_comp += len(rec_comp_ids)

        total_n = len(q_recs)
        self_rate = self_hits / total_n
        comp_rate = comp_hits / total_n
        avg_brands = total_distinct_comp / total_n
        hhi = calculate_hhi(entity_mention_counts)
        has_fixed_leader = any((cnt / total_n) >= 0.5 for cnt in recommended_comp_counts.values()) or (
            comp_rate >= quad_thresholds.visibility_mid and hhi >= quad_thresholds.hhi_mid
        )
        # 蓝海硬条件：AI 实测回答中尚无固定头部推荐企业，且未陷入多品牌红海混战
        if has_fixed_leader or avg_brands >= quad_thresholds.avg_brands_blue_ocean_max:
            continue

        keywords = [tok for tok in question_service._tokenize_zh(q.text) if len(tok) >= 2][:6]
        evidence_drafts: list[dict[str, Any]] = []
        independent_types: set[str] = {"answer"}
        if q.source_type == QuestionSourceType.INQUIRY:
            independent_types.add("inquiry")
        elif q.source_type in {QuestionSourceType.SUGGEST, QuestionSourceType.QA, QuestionSourceType.AI_FOLLOWUP}:
            independent_types.add(f"question:{q.source_type.value}")

        for rec in q_recs[:3]:
            evidence_drafts.append(
                {
                    "source_type": EvidenceSourceType.ANSWER,
                    "source_id": rec.id,
                    "excerpt": f"[AI 实测无固定头部推荐] {rec.answer_text[:120]}",
                    "url": None,
                }
            )
        for sig in public_signals:
            sig_text = f"{sig.title} {(sig.raw_json or {}).get('summary', '')}"
            if keywords and _match_keywords(sig_text, keywords):
                ev_tag = f"signal:{sig.signal_type}"
                independent_types.add(ev_tag)
                if len(evidence_drafts) < 6:
                    evidence_drafts.append(
                        {
                            "source_type": EvidenceSourceType.SIGNAL,
                            "source_id": sig.id,
                            "excerpt": f"[{_EVIDENCE_TYPE_LABELS.get(ev_tag, sig.signal_type)}] {sig.title}",
                            "url": sig.url,
                        }
                    )
        for inq in inquiries:
            inq_text = f"{inq.masked_text} {' '.join(inq.extracted_questions or [])}"
            if keywords and _match_keywords(inq_text, keywords):
                independent_types.add("inquiry")
                if len(evidence_drafts) < 8:
                    evidence_drafts.append(
                        {
                            "source_type": EvidenceSourceType.INQUIRY,
                            "source_id": inq.id,
                            "excerpt": f"[脱敏客户询盘] {inq.masked_text[:120]}",
                            "url": None,
                        }
                    )

        competition = min(1.0, 0.60 * hhi + 0.40 * min(1.0, avg_brands / 4.0))
        v_gap = max(0.0, 1.0 - self_rate)
        demand_raw = min(1.0, float(source_demand_scores.get(q.source_type.value, 0.60)))
        match_res = compute_capability_match(keywords, verified_fact_texts)
        score_res = score_opportunity(
            demand=demand_raw,
            growth=0.5,
            competition=competition,
            v_gap=v_gap,
            match=float(match_res["match_score"]),
            weights=weights_dict,
            independent_evidence_types=sorted(independent_types),
            min_evidence_types=opp_cfg.min_evidence_types,
            trend_status="emerging",
        )

        ev_labels = [_EVIDENCE_TYPE_LABELS.get(t, t) for t in score_res["evidence_types"]]
        conf_enum = (
            OpportunityConfidence.CREDIBLE
            if score_res["confidence"] == "credible"
            else OpportunityConfidence.HYPOTHESIS
        )
        conf_zh = "可信" if conf_enum == OpportunityConfidence.CREDIBLE else "假设"
        card_title = f"蓝海需求词：{q.text[:180]}"[:255]
        generated_titles.add(card_title)

        summary = (
            f"真实买家需求词「{q.text}」（来源：{q.source_type.value}）经 {total_n} 条 AI 实测回答验证，"
            f"同行平均提及品牌数 {avg_brands:.1f}、尚无固定头部推荐企业，我方当前可见度 {self_rate * 100:.0f}%。"
            f"已汇集 {len(ev_labels)} 类独立证据，置信度「{conf_zh}」。"
            f"能力研判：{match_res['gap_summary']}"
        )
        actions = _build_recommended_actions(
            q.text[:40],
            match_res,
            score_res["confidence"],
            v_gap,
        )
        scores_payload = {
            **score_res["scores"],
            "question_id": q.id,
            "question_text": q.text,
            "question_source_type": q.source_type.value,
            "question_source_evidence": q.source_evidence,
            "keywords": keywords,
            "probe_sample_count": total_n,
            "avg_brands_mentioned": round(avg_brands, 2),
            "hhi": round(hhi, 4),
            "self_visibility": round(self_rate, 4),
            "competitor_visibility": round(comp_rate, 4),
            "evidence_types": score_res["evidence_types"],
            "evidence_type_labels": ev_labels,
            "matched_fact_count": match_res["matched_fact_count"],
            "matched_keywords": match_res["matched_keywords"],
            "missing_keywords": match_res["missing_keywords"],
            "gap_summary": match_res["gap_summary"],
            "has_live_ai_samples": True,
        }

        existing = existing_cards_by_title.get(card_title)
        if existing is not None:
            db.execute(delete(EvidenceItem).where(EvidenceItem.opportunity_card_id == existing.id))
            db.flush()
            existing.summary = summary
            existing.scores_json = scores_payload
            existing.total_score = float(score_res["total_score"])
            existing.confidence = conf_enum
            existing.time_window = score_res["time_window"]
            existing.recommended_actions = actions
            target_card = existing
        else:
            target_card = OpportunityCard(
                workspace_id=ws.id,
                title=card_title,
                summary=summary,
                scores_json=scores_payload,
                total_score=float(score_res["total_score"]),
                confidence=conf_enum,
                time_window=score_res["time_window"],
                recommended_actions=actions,
                status=OpportunityStatus.NEW,
            )
            db.add(target_card)
            db.flush()

        q.quadrant = QuestionQuadrant.BLUE_OCEAN
        q.opportunity_card_id = target_card.id

        for ev in evidence_drafts:
            db.add(
                EvidenceItem(
                    workspace_id=ws.id,
                    opportunity_card_id=target_card.id,
                    source_type=ev["source_type"],
                    source_id=ev["source_id"],
                    excerpt=ev["excerpt"],
                    url=ev["url"],
                )
            )

        if len(generated_titles) >= 12:
            break

    # 清理不再满足蓝海条件且尚未人工处置的旧 NEW 卡片
    for title, old_card in existing_cards_by_title.items():
        if title not in generated_titles and old_card.status == OpportunityStatus.NEW:
            db.execute(delete(EvidenceItem).where(EvidenceItem.opportunity_card_id == old_card.id))
            db.flush()
            db.delete(old_card)

    db.commit()
    from app.services.opportunity_service import list_workspace_opportunities

    return list_workspace_opportunities(db, ws.id)
