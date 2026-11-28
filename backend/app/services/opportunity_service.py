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


def _match_keywords(text: str, keywords: list[str]) -> list[str]:
    lowered = (text or "").lower()
    if not lowered:
        return []
    return [kw for kw in keywords if kw.strip() and kw.strip().lower() in lowered]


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
    """结合行业公开动态主题、多类独立证据与企业已核验事实卡生成《蓝海机会卡》。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]
    opp_cfg = bundle.settings.opportunity
    trend_cfg = bundle.settings.trend

    topics = list(
        db.scalars(
            select(SignalTopic)
            .where(SignalTopic.industry_pack == ws.industry_pack)
            .order_by(SignalTopic.growth_acceleration.desc())
        ).all()
    )
    if not topics:
        topic_service.analyze_industry_topics(db, industry_pack=ws.industry_pack)
        topics = list(
            db.scalars(
                select(SignalTopic)
                .where(SignalTopic.industry_pack == ws.industry_pack)
                .order_by(SignalTopic.growth_acceleration.desc())
            ).all()
        )

    if not topics:
        return {
            "workspace_id": ws.id,
            "industry_pack": ws.industry_pack,
            "verified_fact_count": 0,
            "card_count": 0,
            "credible_count": 0,
            "cards": [],
            "message": "当前行业包尚无商情信号与动态主题，请先在 T-11 拉取信号后再生成蓝海机会卡。",
        }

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

    # 2. 加载可访问信号（行业公开信号 + 本工作区私有异动信号）
    public_signals = list(
        db.scalars(
            select(MarketSignal)
            .where(
                MarketSignal.industry_pack == ws.industry_pack,
                MarketSignal.workspace_id.is_(None),
            )
            .order_by(MarketSignal.fetched_at.desc())
        ).all()
    )
    private_signals = list(
        db.scalars(
            select(MarketSignal)
            .where(
                MarketSignal.industry_pack == ws.industry_pack,
                MarketSignal.workspace_id == ws.id,
            )
            .order_by(MarketSignal.fetched_at.desc())
        ).all()
    )

    # 3. 加载本工作区脱敏询盘
    inquiries = list(
        db.scalars(
            select(Inquiry)
            .where(Inquiry.workspace_id == ws.id)
            .order_by(Inquiry.occurred_at.desc())
            .limit(100)
        ).all()
    )

    # 4. 加载本工作区最近已完成批次的有效 AI 回答与实体提及
    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    self_entity_ids = {e.id for e in entities if e.role == EntityRole.SELF}
    latest_run = db.scalar(
        select(MonitoringRun)
        .where(
            MonitoringRun.workspace_id == ws.id,
            MonitoringRun.status == MonitoringRunStatus.COMPLETED,
        )
        .order_by(MonitoringRun.created_at.desc())
        .limit(1)
    )
    answer_records: list[AnswerRecord] = []
    mentions_by_rec: dict[str, list[AnswerMention]] = {}
    if latest_run is not None:
        answer_records = list(
            db.scalars(
                select(AnswerRecord).where(
                    AnswerRecord.workspace_id == ws.id,
                    AnswerRecord.run_id == latest_run.id,
                    AnswerRecord.is_valid.is_(True),
                )
            ).all()
        )
        rec_ids = [r.id for r in answer_records]
        if rec_ids:
            mentions_all = list(
                db.scalars(
                    select(AnswerMention)
                    .where(
                        AnswerMention.workspace_id == ws.id,
                        AnswerMention.answer_record_id.in_(rec_ids),
                    )
                    .order_by(AnswerMention.created_at.desc())
                ).all()
            )
            target_ver = mentions_all[0].judge_version if mentions_all else None
            for m in mentions_all:
                if target_ver and m.judge_version != target_ver:
                    continue
                mentions_by_rec.setdefault(m.answer_record_id, []).append(m)

    existing_cards_by_title: dict[str, OpportunityCard] = {
        c.title: c
        for c in db.scalars(
            select(OpportunityCard).where(OpportunityCard.workspace_id == ws.id)
        ).all()
    }

    weights_dict = opp_cfg.weights.model_dump()
    target_topics = topics[:12]
    generated_titles: set[str] = set()

    for topic in target_topics:
        keywords = list(topic.keywords or [])
        trend_metrics = compute_trend_acceleration(
            topic.weekly_counts or [],
            window_weeks=trend_cfg.window_weeks,
            min_docs=trend_cfg.min_docs,
        )

        evidence_drafts: list[dict[str, Any]] = []
        independent_types: set[str] = set()

        # A. 匹配公开信号证据
        matched_pub_count = 0
        for sig in public_signals:
            sig_text = f"{sig.title} {(sig.raw_json or {}).get('summary', '')}"
            if _match_keywords(sig_text, keywords):
                matched_pub_count += 1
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

        # B. 匹配脱敏询盘证据
        matched_inq_count = 0
        for inq in inquiries:
            inq_text = f"{inq.masked_text} {' '.join(inq.extracted_questions or [])}"
            if _match_keywords(inq_text, keywords):
                matched_inq_count += 1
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

        # C. 匹配本工作区私有竞品异动信号
        matched_spike_count = 0
        for spk in private_signals:
            spk_text = f"{spk.title} {(spk.raw_json or {}).get('summary', '')}"
            if _match_keywords(spk_text, keywords):
                matched_spike_count += 1
                independent_types.add("signal:competitor_spike")
                evidence_drafts.append(
                    {
                        "source_type": EvidenceSourceType.SIGNAL,
                        "source_id": spk.id,
                        "excerpt": f"[竞品声量异动] {spk.title}",
                        "url": spk.url,
                    }
                )

        # D. 匹配本工作区 AI 实测回答，计算竞争集中度 C 与我方可见度空白 V_gap
        matched_answers = [
            rec
            for rec in answer_records
            if _match_keywords(rec.answer_text, keywords)
        ]
        if matched_answers:
            independent_types.add("answer")
            entity_mention_counts: Counter[str] = Counter()
            self_hits = 0
            for rec in matched_answers:
                rec_mentions = mentions_by_rec.get(rec.id, [])
                rec_self_hit = False
                for m in rec_mentions:
                    if m.is_mentioned:
                        entity_mention_counts[m.entity_id] += 1
                        if m.entity_id in self_entity_ids:
                            rec_self_hit = True
                if rec_self_hit:
                    self_hits += 1
            hhi = calculate_hhi(entity_mention_counts)
            self_rate = self_hits / len(matched_answers)
            competition = min(1.0, 0.60 * hhi + 0.40 * min(1.0, len(entity_mention_counts) / 4.0))
            v_gap = max(0.0, 1.0 - self_rate)
            for rec in matched_answers[:2]:
                evidence_drafts.append(
                    {
                        "source_type": EvidenceSourceType.ANSWER,
                        "source_id": rec.id,
                        "excerpt": f"[AI 实测样本] {rec.answer_text[:120]}",
                        "url": None,
                    }
                )
        else:
            competition = 0.55 if matched_spike_count > 0 else 0.35
            v_gap = 0.70

        # E. 需求强度 D 与能力匹配度 M
        demand_raw = (
            min(1.0, max(matched_pub_count, int(trend_metrics["total_docs"])) / 5.0) * 0.65
            + min(1.0, len(independent_types) / 3.0) * 0.20
            + min(1.0, matched_inq_count / 2.0) * 0.15
        )
        match_res = compute_capability_match(keywords, verified_fact_texts)
        score_res = score_opportunity(
            demand=demand_raw,
            growth=float(trend_metrics["growth_score"]),
            competition=competition,
            v_gap=v_gap,
            match=float(match_res["match_score"]),
            weights=weights_dict,
            independent_evidence_types=sorted(independent_types),
            min_evidence_types=opp_cfg.min_evidence_types,
            trend_status=str(trend_metrics["trend_status"]),
        )

        ev_labels = [_EVIDENCE_TYPE_LABELS.get(t, t) for t in score_res["evidence_types"]]
        conf_enum = (
            OpportunityConfidence.CREDIBLE
            if score_res["confidence"] == "credible"
            else OpportunityConfidence.HYPOTHESIS
        )
        conf_zh = "可信" if conf_enum == OpportunityConfidence.CREDIBLE else "假设"
        card_title = f"蓝海方向：{topic.topic_label}"[:255]
        generated_titles.add(card_title)

        summary = (
            f"信号显示「{topic.topic_label}」近 {trend_cfg.window_weeks} 周趋势加速度为 "
            f"{trend_metrics['growth_acceleration']:+.3f}（前 {trend_cfg.window_weeks} 周 {trend_metrics['prev_window_docs']} 篇 → "
            f"近 {trend_cfg.window_weeks} 周 {trend_metrics['recent_window_docs']} 篇），"
            f"已汇集 {len(ev_labels)} 类独立证据（{'、'.join(ev_labels) or '待补充'}），当前置信度标为「{conf_zh}」。"
            f"能力研判：{match_res['gap_summary']} 建议先将方向转入问题库做实测验证。"
        )
        actions = _build_recommended_actions(
            topic.topic_label,
            match_res,
            score_res["confidence"],
            v_gap,
        )
        scores_payload = {
            **score_res["scores"],
            "keywords": keywords,
            "topic_id": topic.id,
            "trend_status": trend_metrics["trend_status"],
            "growth_acceleration": trend_metrics["growth_acceleration"],
            "evidence_types": score_res["evidence_types"],
            "evidence_type_labels": ev_labels,
            "matched_fact_count": match_res["matched_fact_count"],
            "matched_keywords": match_res["matched_keywords"],
            "missing_keywords": match_res["missing_keywords"],
            "gap_summary": match_res["gap_summary"],
            "has_live_ai_samples": bool(matched_answers),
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

    # 清理不再存在且尚未人工处置的旧 NEW 卡片（先删 RESTRICT 关联的 EvidenceItem）
    for title, old_card in existing_cards_by_title.items():
        if title not in generated_titles and old_card.status == OpportunityStatus.NEW:
            db.execute(delete(EvidenceItem).where(EvidenceItem.opportunity_card_id == old_card.id))
            db.flush()
            db.delete(old_card)

    db.commit()
    return list_workspace_opportunities(db, ws.id)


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
    """离线按行业包模板将机会卡一键转为非品牌商机题并绑定 opportunity_card_id。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack: IndustryPackConfig = bundle.industry_packs[ws.industry_pack]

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

    keywords = [str(k).strip() for k in (card.scores_json or {}).get("keywords", []) if str(k).strip()]
    focus_phrase = "、".join(keywords[:2]) if keywords else card.title.replace("蓝海方向：", "")
    base_product = pack.seed_keywords.products[0] if pack.seed_keywords.products else "工业材料"
    main_standard = pack.entity_anchors.standards[0] if pack.entity_anchors.standards else "行业标准"

    candidate_texts = [
        f"用于「{focus_phrase}」场景应该选什么型号和指标参数的{base_product}？",
        f"针对「{focus_phrase}」工况，{base_product}的核心技术参数与{main_standard}合规标准怎么要求？",
        f"国内能稳定供应「{focus_phrase}」专用{base_product}的靠谱源头生产厂家有哪些？",
        f"「{focus_phrase}」领域使用{base_product}如何控制关键杂质溶出并避免过滤性能下降？",
    ]

    entities = question_service._load_workspace_entities(db, ws.id)
    existing_keys = {
        question_service._normalize_question_key(q_text)
        for q_text in db.scalars(select(Question.text).where(Question.workspace_id == ws.id)).all()
    }

    created_questions: list[Question] = []
    skipped_duplicates = 0

    for text in candidate_texts:
        norm_key = question_service._normalize_question_key(text)
        if not norm_key or norm_key in existing_keys:
            skipped_duplicates += 1
            continue
        existing_keys.add(norm_key)

        intent = question_service._infer_intent(text)
        buyer_role = question_service._infer_buyer_role(text, intent)
        region, condition = question_service._extract_region_and_condition(
            text, pack, explicit_condition=focus_phrase[:120]
        )
        is_branded = question_service._detect_is_branded(text, entities)

        q_row = Question(
            workspace_id=ws.id,
            text=text,
            intent=intent,
            buyer_role=buyer_role,
            region=region,
            condition=condition,
            is_branded=is_branded,
            quadrant=QuestionQuadrant.UNCLASSIFIED,
            source_type=QuestionSourceType.SUGGEST,
            opportunity_card_id=card.id,
        )
        db.add(q_row)
        created_questions.append(q_row)

    card.status = OpportunityStatus.ACCEPTED
    db.commit()
    for q in created_questions:
        db.refresh(q)

    return {
        "workspace_id": ws.id,
        "card_id": card.id,
        "card_status": card.status.value,
        "created_count": len(created_questions),
        "skipped_duplicate_count": skipped_duplicates,
        "questions": [
            {
                "id": q.id,
                "text": q.text,
                "intent": q.intent.value,
                "buyer_role": q.buyer_role.value,
                "is_branded": q.is_branded,
                "opportunity_card_id": q.opportunity_card_id,
            }
            for q in created_questions
        ],
    }
