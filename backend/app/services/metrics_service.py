"""指标聚合、API-C端一致性、通道指纹漂移检测与 DiD 对比编排服务。

严格遵循单一计算源原则：所有指标公式、区间、一致性与 DiD 全部委托 app.metrics.visibility 纯函数计算。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    ActionLog,
    AnswerMention,
    AnswerRecord,
    Channel,
    Citation,
    DirectoryPage,
    DirectoryPageStatus,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    Inquiry,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    OpportunityCard,
    PresenceAudit,
    Question,
    QuestionSet,
)
from app.metrics.oa_dashboard import (
    build_channel_health_cards,
    build_oa_weekly_todos,
    compute_bayesian_feedback_weights,
)
from app.metrics.visibility import (
    aggregate_source_battlemap,
    build_action_timeline_markers,
    compute_api_app_consistency,
    compute_did_with_bootstrap,
    compute_visibility_metrics,
)
from app.services import action_service, fact_service, judge_service, workspace_service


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


def get_workspace_metrics_overview(
    db: Session,
    workspace_id: str,
    *,
    run_id: str | None = None,
    judge_version: str | None = None,
) -> dict[str, Any]:
    """获取工作区完整可见度指标总览、竞品对比、信源作战图与 API-C端一致性。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    decay = bundle.settings.visibility.position_decay
    alpha = bundle.settings.sampling.alpha
    boot_iters = bundle.settings.sampling.bootstrap_iters
    api_thresh = bundle.settings.calibration.api_mention_threshold

    entities = list(
        db.scalars(
            select(Entity)
            .where(Entity.workspace_id == ws.id)
            .order_by(Entity.role.asc(), Entity.name.asc())
        ).all()
    )

    # 统计问题库四象限分布
    q_quadrants = db.scalars(select(Question.quadrant).where(Question.workspace_id == ws.id)).all()
    quadrant_counter = Counter(q.value for q in q_quadrants)
    quadrant_summary = {
        "blue_ocean": quadrant_counter.get("blue_ocean", 0),
        "competitor_steal": quadrant_counter.get("competitor_steal", 0),
        "red_ocean": quadrant_counter.get("red_ocean", 0),
        "drop": quadrant_counter.get("drop", 0),
        "unclassified": quadrant_counter.get("unclassified", 0),
    }

    action_hit_summary = action_service.compute_workspace_action_hit_summary(db, ws.id)
    action_hit_public = {
        "total_actions": action_hit_summary["total_actions"],
        "hit_actions": action_hit_summary["hit_actions"],
        "action_url_hit_rate": action_hit_summary["action_url_hit_rate"],
        "total_post_publish_citation_hits": action_hit_summary["total_post_publish_citation_hits"],
    }

    target_run = _pick_target_run(db, ws.id, run_id)
    if target_run is None:
        empty_metrics = compute_visibility_metrics([], position_decay=decay, alpha=alpha, bootstrap_iters=boot_iters)
        return {
            "workspace_id": ws.id,
            "workspace_name": ws.name,
            "run": None,
            "needs_judge": False,
            "excluded_from_report": False,
            "excluded_reason": None,
            "judge_version": None,
            "self_metrics": empty_metrics,
            "entity_comparison": [],
            "source_battlemap": aggregate_source_battlemap([]),
            "api_app_consistency": compute_api_app_consistency({}, {}, api_mention_threshold=api_thresh),
            "quadrant_summary": quadrant_summary,
            "hallucination_count": 0,
            "action_hit_summary": action_hit_public,
        }

    ch = db.get(Channel, target_run.channel_id)
    qs = db.get(QuestionSet, target_run.question_set_id)
    extracted = _extract_run_samples(db, ws.id, target_run, entities, judge_version=judge_version)

    self_metrics = compute_visibility_metrics(
        extracted["self_samples"],
        position_decay=decay,
        alpha=alpha,
        bootstrap_iters=boot_iters,
    )

    entity_comparison: list[dict[str, Any]] = []
    for ent in entities:
        ent_samples = extracted["entity_samples"].get(ent.id, [])
        m_res = compute_visibility_metrics(
            ent_samples,
            position_decay=decay,
            alpha=alpha,
            bootstrap_iters=boot_iters,
        )
        neg_cnt = sum(1 for s in ent_samples if s["is_mentioned"] and s["stance"] == "negative")
        entity_comparison.append(
            {
                "entity_id": ent.id,
                "entity_name": ent.name,
                "role": ent.role.value,
                "exposure_rate": m_res["exposure_rate"],
                "mention_rate": m_res["mention_rate"],
                "recommendation_rate": m_res["recommendation_rate"],
                "weighted_visibility": m_res["weighted_visibility"],
                "top1_rate": m_res["top1_rate"],
                "negative_count": neg_cnt,
            }
        )

    source_battlemap = aggregate_source_battlemap(extracted["citations_flat"])

    # API - C 端一致性计算
    api_q_rates, _ = _compute_question_rate_map(extracted["self_samples"], position_decay=decay)
    cal_run = db.scalar(
        select(MonitoringRun)
        .where(
            MonitoringRun.workspace_id == ws.id,
            MonitoringRun.run_type == MonitoringRunType.CALIBRATION,
            MonitoringRun.status == MonitoringRunStatus.COMPLETED,
        )
        .order_by(MonitoringRun.created_at.desc())
        .limit(1)
    )
    app_q_mentions: dict[str, bool] = {}
    if cal_run is not None:
        cal_extracted = _extract_run_samples(db, ws.id, cal_run, entities, judge_version=judge_version)
        cal_rates, _ = _compute_question_rate_map(cal_extracted["self_samples"], position_decay=decay)
        app_q_mentions = {qid: rate > 0.0 for qid, rate in cal_rates.items()}

    consistency = compute_api_app_consistency(
        api_q_rates,
        app_q_mentions,
        api_mention_threshold=api_thresh,
    )

    hallucinations = judge_service.list_workspace_hallucinations(db, ws.id, run_id=target_run.id)

    ch_params = (ch.params_json or {}) if ch else {}
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "run": {
            "id": target_run.id,
            "run_type": target_run.run_type.value,
            "status": target_run.status.value,
            "channel_name": ch_params.get("name", ch.provider if ch else ""),
            "question_set_version": qs.version_tag if qs else "",
            "channel_fingerprint": target_run.channel_fingerprint,
            "created_at": target_run.created_at,
        },
        "needs_judge": extracted["needs_judge"],
        "excluded_from_report": extracted["excluded_from_report"],
        "excluded_reason": extracted["excluded_reason"],
        "judge_version": extracted["judge_version"],
        "self_metrics": self_metrics,
        "entity_comparison": entity_comparison,
        "source_battlemap": source_battlemap,
        "api_app_consistency": consistency,
        "quadrant_summary": quadrant_summary,
        "hallucination_count": len(hallucinations),
        "action_hit_summary": action_hit_public,
    }


def get_workspace_metrics_diff(
    db: Session,
    workspace_id: str,
    baseline_run_id: str,
    retest_run_id: str,
    *,
    judge_version: str | None = None,
) -> dict[str, Any]:
    """计算基线与复测两批次之间的对照组 DiD 双重差分，并检测通道指纹漂移。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    decay = bundle.settings.visibility.position_decay
    alpha = bundle.settings.sampling.alpha
    boot_iters = bundle.settings.sampling.bootstrap_iters

    base_run = _pick_target_run(db, ws.id, baseline_run_id)
    retest_run = _pick_target_run(db, ws.id, retest_run_id)
    assert base_run is not None and retest_run is not None

    base_versions = sorted(
        {
            str(v).strip()
            for v in db.scalars(
                select(AnswerRecord.returned_model_version).where(
                    AnswerRecord.workspace_id == ws.id,
                    AnswerRecord.run_id == base_run.id,
                    AnswerRecord.is_valid.is_(True),
                    AnswerRecord.returned_model_version.is_not(None),
                )
            ).all()
            if str(v or "").strip()
        }
    )
    retest_versions = sorted(
        {
            str(v).strip()
            for v in db.scalars(
                select(AnswerRecord.returned_model_version).where(
                    AnswerRecord.workspace_id == ws.id,
                    AnswerRecord.run_id == retest_run.id,
                    AnswerRecord.is_valid.is_(True),
                    AnswerRecord.returned_model_version.is_not(None),
                )
            ).all()
            if str(v or "").strip()
        }
    )
    model_version_changed = bool(base_versions and retest_versions and base_versions != retest_versions)

    fingerprint_changed = base_run.channel_fingerprint != retest_run.channel_fingerprint
    baseline_invalidated = fingerprint_changed or model_version_changed
    if fingerprint_changed:
        invalidation_reason = (
            "检测到通道指纹发生变化（模型配置或联网搜索参数已变更），依据合同考核免责条款，本次对比基线已失效，严禁将算法波动误判为优化效果！"
        )
    elif model_version_changed:
        invalidation_reason = (
            f"检测到云端大模型发生静默版本升级（由 {'/'.join(base_versions)} 变更为 {'/'.join(retest_versions)}），"
            "依据合同考核免责条款，本次对比基线已失效，请重建基线！"
        )
    else:
        invalidation_reason = None

    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    base_ext = _extract_run_samples(db, ws.id, base_run, entities, judge_version=judge_version)
    retest_ext = _extract_run_samples(db, ws.id, retest_run, entities, judge_version=judge_version)

    base_metrics = compute_visibility_metrics(
        base_ext["self_samples"], position_decay=decay, alpha=alpha, bootstrap_iters=boot_iters
    )
    retest_metrics = compute_visibility_metrics(
        retest_ext["self_samples"], position_decay=decay, alpha=alpha, bootstrap_iters=boot_iters
    )

    base_m_map, base_w_map = _compute_question_rate_map(base_ext["self_samples"], position_decay=decay)
    retest_m_map, retest_w_map = _compute_question_rate_map(retest_ext["self_samples"], position_decay=decay)

    qs = db.get(QuestionSet, retest_run.question_set_id) or db.get(QuestionSet, base_run.question_set_id)
    group_map = {
        str(it["question_id"]): str(it.get("group") or "explore")
        for it in (qs.items_snapshot if qs else [])
    }

    common_qids = sorted(set(base_m_map.keys()) & set(retest_m_map.keys()))
    t_deltas_m: list[float] = []
    c_deltas_m: list[float] = []
    t_deltas_w: list[float] = []
    c_deltas_w: list[float] = []

    for qid in common_qids:
        grp = group_map.get(qid, "explore")
        dm = retest_m_map[qid] - base_m_map[qid]
        dw = retest_w_map[qid] - base_w_map[qid]
        if grp == "treatment":
            t_deltas_m.append(dm)
            t_deltas_w.append(dw)
        elif grp == "control":
            c_deltas_m.append(dm)
            c_deltas_w.append(dw)

    did_mention = compute_did_with_bootstrap(t_deltas_m, c_deltas_m, alpha=alpha, iters=boot_iters)
    did_weighted = compute_did_with_bootstrap(t_deltas_w, c_deltas_w, alpha=alpha, iters=boot_iters)

    # 冻结题库一致性校验
    base_qs = db.get(QuestionSet, base_run.question_set_id)
    retest_qs = db.get(QuestionSet, retest_run.question_set_id)
    question_set_changed = base_run.question_set_id != retest_run.question_set_id
    question_set_warning: str | None = None
    if question_set_changed:
        question_set_warning = (
            f"基线题库（{base_qs.version_tag if base_qs else base_run.question_set_id[:8]}）与复测题库"
            f"（{retest_qs.version_tag if retest_qs else retest_run.question_set_id[:8]}）版本不一致，"
            "仅就两批次共同覆盖的题目进行配对对比。"
        )
    elif (base_qs and not base_qs.is_frozen) or (retest_qs and not retest_qs.is_frozen):
        question_set_warning = "当前考核题库尚未冻结，建议先冻结题库后再开展正式合同考核对比。"

    # 同一问题前后回答原文并排对比 + 我方高亮词 + 引用命中明细
    self_entities = [e for e in entities if e.role == EntityRole.SELF]
    self_ids = {e.id for e in self_entities}
    highlight_terms: list[str] = []
    seen_terms: set[str] = set()
    for ent in self_entities:
        for raw_term in [ent.name, *(ent.aliases or [])]:
            t = str(raw_term or "").strip()
            if t and t not in seen_terms:
                seen_terms.add(t)
                highlight_terms.append(t)
    highlight_terms.sort(key=len, reverse=True)

    question_comparisons, retest_citation_hits = _build_question_side_by_side_comparisons(
        db=db,
        workspace_id=ws.id,
        base_run=base_run,
        retest_run=retest_run,
        common_qids=common_qids,
        group_map=group_map,
        base_m_map=base_m_map,
        retest_m_map=retest_m_map,
        base_w_map=base_w_map,
        retest_w_map=retest_w_map,
        self_ids=self_ids,
        judge_version=judge_version,
    )

    # 汇总基线与复测之间落地的执行动作
    action_type_labels = {
        item.key: item.label for item in bundle.settings.action_ledger.action_types
    }
    hit_summary = action_service.compute_workspace_action_hit_summary(db, ws.id)
    by_action_hit = hit_summary.get("by_action") or {}
    all_actions = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == ws.id)
            .order_by(ActionLog.published_at.asc())
        ).all()
    )
    base_dt = _normalize_utc(base_run.created_at)
    retest_dt = _normalize_utc(retest_run.created_at)
    actions_between_runs: list[dict[str, Any]] = []
    for act in all_actions:
        act_dt = _normalize_utc(act.published_at)
        in_window = True
        if base_dt is not None and retest_dt is not None and act_dt is not None:
            lo_dt, hi_dt = (base_dt, retest_dt) if base_dt <= retest_dt else (retest_dt, base_dt)
            in_window = lo_dt <= act_dt <= hi_dt
        act_hit = by_action_hit.get(act.id) or {}
        if in_window or act_hit.get("is_hit"):
            actions_between_runs.append(
                {
                    "id": act.id,
                    "action_type": act.action_type,
                    "action_type_label": action_type_labels.get(act.action_type, act.action_type),
                    "platform": act.platform,
                    "published_url": act.published_url,
                    "published_at": act.published_at.isoformat() if act.published_at else None,
                    "index_submitted": bool(act.index_submitted),
                    "in_between_window": in_window,
                    "is_hit": bool(act_hit.get("is_hit", False)),
                    "post_publish_hit_count": int(act_hit.get("post_publish_hit_count") or 0),
                }
            )

    return {
        "workspace_id": ws.id,
        "baseline_run_id": base_run.id,
        "retest_run_id": retest_run.id,
        "baseline_question_set_version": base_qs.version_tag if base_qs else "",
        "retest_question_set_version": retest_qs.version_tag if retest_qs else "",
        "question_set_changed": question_set_changed,
        "question_set_warning": question_set_warning,
        "baseline_fingerprint": base_run.channel_fingerprint,
        "retest_fingerprint": retest_run.channel_fingerprint,
        "fingerprint_changed": fingerprint_changed,
        "model_version_changed": model_version_changed,
        "baseline_model_versions": base_versions,
        "retest_model_versions": retest_versions,
        "baseline_invalidated": baseline_invalidated,
        "invalidation_reason": invalidation_reason,
        "baseline_metrics": base_metrics,
        "retest_metrics": retest_metrics,
        "did_mention_rate": did_mention,
        "did_weighted_visibility": did_weighted,
        "highlight_terms": highlight_terms,
        "actions_between_runs": actions_between_runs,
        "retest_citation_hits": retest_citation_hits,
        "question_comparisons": question_comparisons,
    }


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


def _build_question_side_by_side_comparisons(
    *,
    db: Session,
    workspace_id: str,
    base_run: MonitoringRun,
    retest_run: MonitoringRun,
    common_qids: list[str],
    group_map: dict[str, str],
    base_m_map: dict[str, float],
    retest_m_map: dict[str, float],
    base_w_map: dict[str, float],
    retest_w_map: dict[str, float],
    self_ids: set[str],
    judge_version: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """构建同一问题优化前后回答原文并排对比清单，以及复测批次发布 URL 引用命中明细。"""
    if not common_qids:
        return [], []

    q_objs = {
        q.id: q
        for q in db.scalars(
            select(Question).where(
                Question.workspace_id == workspace_id,
                Question.id.in_(common_qids),
            )
        ).all()
    }
    self_entities = list(
        db.scalars(
            select(Entity).where(
                Entity.workspace_id == workspace_id,
                Entity.id.in_(self_ids),
            )
        ).all()
    ) if self_ids else []

    action_map = {
        a.id: a
        for a in db.scalars(
            select(ActionLog).where(ActionLog.workspace_id == workspace_id)
        ).all()
    }

    run_ids = list({base_run.id, retest_run.id})
    records = list(
        db.scalars(
            select(AnswerRecord)
            .where(
                AnswerRecord.workspace_id == workspace_id,
                AnswerRecord.run_id.in_(run_ids),
                AnswerRecord.question_id.in_(common_qids),
                AnswerRecord.is_valid.is_(True),
            )
            .order_by(AnswerRecord.repeat_index.asc())
        ).all()
    )
    record_ids = [r.id for r in records]

    mentions_by_rec: dict[str, list[AnswerMention]] = defaultdict(list)
    if record_ids:
        all_mentions = list(
            db.scalars(
                select(AnswerMention)
                .where(
                    AnswerMention.workspace_id == workspace_id,
                    AnswerMention.answer_record_id.in_(record_ids),
                )
                .order_by(AnswerMention.created_at.desc())
            ).all()
        )
        # 每条记录仅取目标判定版本（或最新版本）
        chosen_ver_by_rec: dict[str, str] = {}
        for m in all_mentions:
            if judge_version and m.judge_version != judge_version:
                continue
            if m.answer_record_id not in chosen_ver_by_rec:
                chosen_ver_by_rec[m.answer_record_id] = m.judge_version
            if m.judge_version == chosen_ver_by_rec[m.answer_record_id]:
                mentions_by_rec[m.answer_record_id].append(m)

    cites_by_rec: dict[str, list[Citation]] = defaultdict(list)
    if record_ids:
        for c in db.scalars(
            select(Citation).where(
                Citation.workspace_id == workspace_id,
                Citation.answer_record_id.in_(record_ids),
            )
        ).all():
            cites_by_rec[c.answer_record_id].append(c)

    base_recs_by_q: dict[str, list[AnswerRecord]] = defaultdict(list)
    retest_recs_by_q: dict[str, list[AnswerRecord]] = defaultdict(list)
    retest_citation_hits: list[dict[str, Any]] = []

    for rec in records:
        if rec.run_id == base_run.id:
            base_recs_by_q[rec.question_id].append(rec)
        if rec.run_id == retest_run.id:
            retest_recs_by_q[rec.question_id].append(rec)
            for c in cites_by_rec.get(rec.id, []):
                if c.matched_action_log_id and c.matched_action_log_id in action_map:
                    act = action_map[c.matched_action_log_id]
                    pub_dt = _normalize_utc(act.published_at)
                    cap_dt = _normalize_utc(rec.created_at)
                    if pub_dt is None or cap_dt is None or cap_dt >= pub_dt:
                        q_obj = q_objs.get(rec.question_id)
                        retest_citation_hits.append(
                            {
                                "citation_id": c.id,
                                "action_log_id": act.id,
                                "action_type": act.action_type,
                                "platform": act.platform,
                                "published_url": act.published_url,
                                "published_at": act.published_at.isoformat() if act.published_at else None,
                                "question_id": rec.question_id,
                                "question_text": q_obj.text if q_obj else "",
                                "raw_url": c.raw_url,
                                "normalized_url": c.normalized_url,
                                "captured_at": rec.created_at.isoformat() if rec.created_at else None,
                            }
                        )

    comparisons: list[dict[str, Any]] = []
    for qid in common_qids:
        q_obj = q_objs.get(qid)
        base_m = round(base_m_map.get(qid, 0.0), 4)
        retest_m = round(retest_m_map.get(qid, 0.0), 4)
        base_w = round(base_w_map.get(qid, 0.0), 4)
        retest_w = round(retest_w_map.get(qid, 0.0), 4)
        dm = round(retest_m - base_m, 4)
        dw = round(retest_w - base_w, 4)

        if dm > 1e-6 or (abs(dm) <= 1e-6 and dw > 1e-6):
            change_status = "improved"
        elif dm < -1e-6 or (abs(dm) <= 1e-6 and dw < -1e-6):
            change_status = "regressed"
        else:
            change_status = "unchanged"

        base_ans = _pick_representative_answer(
            base_recs_by_q.get(qid, []), mentions_by_rec, cites_by_rec, self_ids, action_map
        )
        retest_ans = _pick_representative_answer(
            retest_recs_by_q.get(qid, []), mentions_by_rec, cites_by_rec, self_ids, action_map
        )

        hit_action_urls: list[str] = []
        for rec in retest_recs_by_q.get(qid, []):
            for c in cites_by_rec.get(rec.id, []):
                if c.matched_action_log_id and c.matched_action_log_id in action_map:
                    u = action_map[c.matched_action_log_id].published_url
                    if u not in hit_action_urls:
                        hit_action_urls.append(u)

        # v4.1 改前 vs 改后高亮词清单（新增提及品牌、新增引用 URL、数值参数片段）
        base_text = str((base_ans or {}).get("answer_text") or "")
        retest_text = str((retest_ans or {}).get("answer_text") or "")
        highlight_terms: list[str] = []
        for ent in self_entities:
            for tok in [ent.name, *(ent.aliases or [])]:
                clean_tok = str(tok or "").strip()
                if clean_tok and clean_tok in retest_text and clean_tok not in highlight_terms:
                    highlight_terms.append(clean_tok)
        for u in hit_action_urls:
            if u not in highlight_terms:
                highlight_terms.append(u)

        comparisons.append(
            {
                "question_id": qid,
                "question_text": q_obj.text if q_obj else f"问题 {qid[:8]}",
                "group": group_map.get(qid, "explore"),
                "quadrant": q_obj.quadrant.value if q_obj else "unclassified",
                "intent": q_obj.intent.value if q_obj else "selection",
                "baseline_mention_rate": base_m,
                "retest_mention_rate": retest_m,
                "mention_delta": dm,
                "baseline_weighted_visibility": base_w,
                "retest_weighted_visibility": retest_w,
                "weighted_delta": dw,
                "change_status": change_status,
                "hit_action_urls": hit_action_urls,
                "highlight_terms": highlight_terms,
                "newly_mentioned": (base_m == 0.0 and retest_m > 0.0) or (
                    bool(highlight_terms) and not any(t in base_text for t in highlight_terms[:1])
                ),
                "baseline_answer": base_ans,
                "retest_answer": retest_ans,
            }
        )

    # 优先将提升最显著与命中台账 URL 的题目排在前面，方便验收审阅
    comparisons.sort(
        key=lambda item: (
            1 if item["hit_action_urls"] else 0,
            item["mention_delta"],
            item["weighted_delta"],
        ),
        reverse=True,
    )
    return comparisons, retest_citation_hits


def get_workspace_metrics_timeline(
    db: Session,
    workspace_id: str,
    *,
    question_set_id: str | None = None,
    channel_id: str | None = None,
    judge_version: str | None = None,
) -> dict[str, Any]:
    """获取多轮复测趋势序列与执行动作时间轴标线叠加数据（T-18）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    decay = bundle.settings.visibility.position_decay
    alpha = bundle.settings.sampling.alpha
    boot_iters = bundle.settings.sampling.bootstrap_iters
    retest_interval_days = bundle.settings.retest.interval_days
    action_type_labels = {
        item.key: item.label for item in bundle.settings.action_ledger.action_types
    }

    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())

    stmt = (
        select(MonitoringRun)
        .where(
            MonitoringRun.workspace_id == ws.id,
            MonitoringRun.status == MonitoringRunStatus.COMPLETED,
            MonitoringRun.run_type != MonitoringRunType.CALIBRATION,
        )
        .order_by(MonitoringRun.created_at.asc())
    )
    if question_set_id:
        stmt = stmt.where(MonitoringRun.question_set_id == question_set_id)
    if channel_id:
        stmt = stmt.where(MonitoringRun.channel_id == channel_id)

    runs = list(db.scalars(stmt).all())

    ch_map = {
        ch.id: ch
        for ch in db.scalars(
            select(Channel).where(Channel.id.in_([r.channel_id for r in runs]))
        ).all()
    } if runs else {}
    qs_map = {
        qs.id: qs
        for qs in db.scalars(
            select(QuestionSet).where(QuestionSet.id.in_([r.question_set_id for r in runs]))
        ).all()
    } if runs else {}

    run_points: list[dict[str, Any]] = []
    prev_fp: str | None = None
    for idx, run in enumerate(runs):
        extracted = _extract_run_samples(db, ws.id, run, entities, judge_version=judge_version)
        metrics = compute_visibility_metrics(
            extracted["self_samples"],
            position_decay=decay,
            alpha=alpha,
            bootstrap_iters=boot_iters,
        )
        ch = ch_map.get(run.channel_id)
        qs = qs_map.get(run.question_set_id)
        ch_name = (ch.params_json or {}).get("name", ch.provider) if ch else ""
        date_str = run.created_at.strftime("%m-%d %H:%M") if run.created_at else f"R{idx + 1}"
        x_label = f"#{idx + 1} {date_str}"
        fp_changed = prev_fp is not None and run.channel_fingerprint != prev_fp
        prev_fp = run.channel_fingerprint

        run_points.append(
            {
                "run_id": run.id,
                "x_label": x_label,
                "run_type": run.run_type.value,
                "channel_id": run.channel_id,
                "channel_name": ch_name,
                "channel_fingerprint": run.channel_fingerprint,
                "fingerprint_changed_from_prev": fp_changed,
                "question_set_id": run.question_set_id,
                "question_set_version": qs.version_tag if qs else "",
                "created_at": run.created_at.isoformat() if run.created_at else None,
                "sample_count": metrics["sample_count"],
                "exposure_rate": metrics["exposure_rate"],
                "mention_rate": metrics["mention_rate"],
                "recommendation_rate": metrics["recommendation_rate"],
                "weighted_visibility": metrics["weighted_visibility"],
                "top1_rate": metrics["top1_rate"],
                "ci_bootstrap_mention": metrics["ci_bootstrap"]["mention_rate"],
            }
        )

    # 读取执行台账并计算命中信息，再通过纯函数对齐到趋势时间轴
    hit_summary = action_service.compute_workspace_action_hit_summary(db, ws.id)
    by_action_hit = hit_summary.get("by_action") or {}
    logs = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == ws.id)
            .order_by(ActionLog.published_at.asc())
        ).all()
    )
    action_inputs = [
        {
            "id": a.id,
            "action_type": a.action_type,
            "action_type_label": action_type_labels.get(a.action_type, a.action_type),
            "platform": a.platform,
            "published_url": a.published_url,
            "published_at": a.published_at,
            "is_hit": bool((by_action_hit.get(a.id) or {}).get("is_hit", False)),
            "post_publish_hit_count": int(
                (by_action_hit.get(a.id) or {}).get("post_publish_hit_count") or 0
            ),
        }
        for a in logs
    ]
    action_markers = build_action_timeline_markers(run_points, action_inputs)

    # 复测间隔提醒（零硬编码，读 settings.yaml retest.interval_days）
    days_since_last_run: int | None = None
    retest_due = False
    if runs and runs[-1].created_at:
        last_dt = _normalize_utc(runs[-1].created_at)
        if last_dt is not None:
            days_since_last_run = max(0, (datetime.now(timezone.utc) - last_dt).days)
            retest_due = days_since_last_run >= retest_interval_days

    # v4.1 引用源衰减预警：原本稳定引用我方某链接的 AI 平台连续 2 轮不再引用时自动标黄预警
    citation_decay_alerts: list[dict[str, Any]] = []
    self_entity_ids = {e.id for e in entities if e.role == EntityRole.SELF}
    runs_by_channel: dict[str, list[MonitoringRun]] = defaultdict(list)
    for r in runs:
        runs_by_channel[r.channel_id].append(r)

    for ch_id, ch_runs in runs_by_channel.items():
        if len(ch_runs) < 3:
            continue
        ch_obj = ch_map.get(ch_id)
        ch_label = (ch_obj.params_json or {}).get("name", ch_obj.provider) if ch_obj else ch_id[:8]
        # 统计每轮被引用到的我方链接集合
        cited_urls_per_run: list[set[str]] = []
        for r in ch_runs:
            rec_ids = list(
                db.scalars(
                    select(AnswerRecord.id).where(
                        AnswerRecord.workspace_id == ws.id,
                        AnswerRecord.run_id == r.id,
                    )
                ).all()
            )
            url_set: set[str] = set()
            if rec_ids:
                for cite in db.scalars(
                    select(Citation).where(
                        Citation.workspace_id == ws.id,
                        Citation.answer_record_id.in_(rec_ids),
                    )
                ).all():
                    if cite.matched_entity_id in self_entity_ids or cite.matched_action_log_id:
                        url_set.add(cite.normalized_url or cite.raw_url)
            cited_urls_per_run.append(url_set)

        historical_urls: set[str] = set()
        for prev_set in cited_urls_per_run[:-2]:
            historical_urls.update(prev_set)
        recent_two = cited_urls_per_run[-2] | cited_urls_per_run[-1]
        for decayed_url in sorted(historical_urls - recent_two):
            last_idx = max(i for i, s in enumerate(cited_urls_per_run[:-2]) if decayed_url in s)
            citation_decay_alerts.append(
                {
                    "channel_id": ch_id,
                    "channel_name": ch_label,
                    "url": decayed_url,
                    "last_cited_run_id": ch_runs[last_idx].id,
                    "last_cited_at": (
                        ch_runs[last_idx].created_at.isoformat()
                        if ch_runs[last_idx].created_at
                        else None
                    ),
                    "missed_consecutive_runs": len(ch_runs) - 1 - last_idx,
                    "alert_level": "warning",
                    "title": "信源权重衰减 / 平台规则漂移预警",
                    "suggestion": "该链接曾被稳定引用但已连续 2 轮失踪，建议更新文章时效数据、补强参数表格并重新提交收录。",
                }
            )

    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "retest_interval_days": retest_interval_days,
        "days_since_last_run": days_since_last_run,
        "retest_due": retest_due,
        "has_fingerprint_drift": any(pt["fingerprint_changed_from_prev"] for pt in run_points),
        "run_points": run_points,
        "action_markers": action_markers,
        "citation_decay_alerts": citation_decay_alerts,
        "action_hit_summary": {
            "total_actions": hit_summary["total_actions"],
            "hit_actions": hit_summary["hit_actions"],
            "action_url_hit_rate": hit_summary["action_url_hit_rate"],
            "total_post_publish_citation_hits": hit_summary["total_post_publish_citation_hits"],
        },
    }


def get_workspace_oa_home(db: Session, workspace_id: str) -> dict[str, Any]:
    """聚合 OA 工作台首页所需的弹性渠道健康、智能待办、同行抢单对比与贝叶斯进化权重。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    enabled_channels = workspace_service.get_workspace_enabled_channels(ws)

    # 1. 核验事实卡数量与到期预警
    verified_fact_count = len(
        db.scalars(
            select(FactCard.id).where(
                FactCard.workspace_id == ws.id,
                FactCard.status.in_([FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED]),
            )
        ).all()
    )
    expiry_alerts = fact_service.scan_expiry_alerts(db, ws.id)
    expiring_cert_count = int(expiry_alerts.get("expiring_soon_count") or 0) + int(
        expiry_alerts.get("expired_count") or 0
    )

    # 2. 全渠道体检最新分（按维度去重取最新一条）
    audits = list(
        db.scalars(
            select(PresenceAudit)
            .where(PresenceAudit.workspace_id == ws.id)
            .order_by(PresenceAudit.created_at.desc())
        ).all()
    )
    audit_scores: dict[str, dict[str, Any]] = {}
    for item in audits:
        dim = item.dimension.value
        if dim not in audit_scores:
            audit_scores[dim] = {
                "score": item.score,
                "issue_count": len(item.issues_json or []),
            }

    # 3. 实测总览、错参风险与同行对比
    completed_runs = list(
        db.scalars(
            select(MonitoringRun).where(
                MonitoringRun.workspace_id == ws.id,
                MonitoringRun.status == MonitoringRunStatus.COMPLETED,
            )
        ).all()
    )
    overview = get_workspace_metrics_overview(db=db, workspace_id=ws.id)
    sm = overview.get("self_metrics") or {}
    has_samples = int(sm.get("sample_count") or 0) > 0
    ai_rec_rate = float(sm.get("recommendation_rate") or 0.0) if has_samples else None
    hallucinations = judge_service.list_workspace_hallucinations(db, ws.id)

    competitor_bars = [
        {
            "entity_id": row["entity_id"],
            "entity_name": row["entity_name"],
            "role": row["role"],
            "recommendation_pct": round(float(row["recommendation_rate"]) * 100, 1),
            "mention_pct": round(float(row["mention_rate"]) * 100, 1),
        }
        for row in (overview.get("entity_comparison") or [])
    ]

    # 4. 子站状态
    dir_page = db.scalar(
        select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id).limit(1)
    )
    dir_status = dir_page.status.value if dir_page else None

    # 5. 商机词数量、台账数量、蓝海机会卡、询盘超时与贝叶斯权重
    question_count = len(
        db.scalars(select(Question.id).where(Question.workspace_id == ws.id)).all()
    )
    action_log_count = len(
        db.scalars(select(ActionLog.id).where(ActionLog.workspace_id == ws.id)).all()
    )
    opps = list(
        db.scalars(
            select(OpportunityCard)
            .where(OpportunityCard.workspace_id == ws.id)
            .order_by(OpportunityCard.total_score.desc())
            .limit(3)
        ).all()
    )
    recent_opportunities = [
        {
            "id": o.id,
            "title": o.title,
            "summary": o.summary,
            "total_score": round(float(o.total_score or 0.0) * 100),
            "time_window": o.time_window,
            "status": o.status.value,
        }
        for o in opps
    ]

    inquiries = list(
        db.scalars(select(Inquiry).where(Inquiry.workspace_id == ws.id)).all()
    )
    sla_target = get_config_bundle().audit_rules.thresholds.first_response_sla_mins
    sla_breach_count = sum(
        1
        for inq in inquiries
        if inq.first_response_mins is not None and inq.first_response_mins > sla_target
    )
    channel_agg: dict[str, dict[str, int]] = {}
    for inq in inquiries:
        ch_name = inq.channel or "其他渠道"
        bucket = channel_agg.setdefault(
            ch_name, {"inquiries": 0, "converted": 0, "ai_inquiries": 0}
        )
        bucket["inquiries"] += 1
        if inq.is_converted:
            bucket["converted"] += 1
        if inq.source_ai:
            bucket["ai_inquiries"] += 1

    bayesian_weights = compute_bayesian_feedback_weights(
        [{"channel": k, **v} for k, v in channel_agg.items()]
    )

    channel_health = build_channel_health_cards(
        enabled_channels=enabled_channels,
        audit_scores=audit_scores,
        ai_recommend_pct=ai_rec_rate,
        directory_status=dir_status,
    )
    weekly_todos = build_oa_weekly_todos(
        verified_fact_count=verified_fact_count,
        audit_count=len(audit_scores),
        completed_run_count=len(completed_runs),
        hallucination_count=len(hallucinations),
        expiring_cert_count=expiring_cert_count,
        directory_online=(dir_status == DirectoryPageStatus.ONLINE.value),
        action_log_count=action_log_count,
        sla_breach_count=sla_breach_count,
        question_count=question_count,
    )

    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "industry_pack": ws.industry_pack,
        "enabled_channels": enabled_channels,
        "directory_status": dir_status or "draft",
        "weekly_todos": weekly_todos,
        "channel_health": channel_health,
        "competitor_bars": competitor_bars,
        "expiry_alerts": expiry_alerts,
        "recent_opportunities": recent_opportunities,
        "bayesian_weights": bayesian_weights,
        "hallucination_count": len(hallucinations),
        "verified_fact_count": verified_fact_count,
        "question_count": question_count,
    }
