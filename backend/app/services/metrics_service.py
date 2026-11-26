"""指标聚合、API-C端一致性、通道指纹漂移检测与 DiD 对比编排服务。

严格遵循单一计算源原则：所有指标公式、区间、一致性与 DiD 全部委托 app.metrics.visibility 纯函数计算。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Channel,
    Citation,
    Entity,
    EntityRole,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    Question,
    QuestionSet,
)
from app.metrics.visibility import (
    aggregate_source_battlemap,
    compute_api_app_consistency,
    compute_did_with_bootstrap,
    compute_visibility_metrics,
)
from app.services import judge_service, workspace_service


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

    fingerprint_changed = base_run.channel_fingerprint != retest_run.channel_fingerprint
    baseline_invalidated = fingerprint_changed
    invalidation_reason = (
        "检测到通道指纹发生变化（模型版本或联网搜索参数已变更），依据合同考核免责条款，本次对比基线已失效，严禁将算法波动误判为优化效果！"
        if fingerprint_changed
        else None
    )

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

    return {
        "workspace_id": ws.id,
        "baseline_run_id": base_run.id,
        "retest_run_id": retest_run.id,
        "baseline_fingerprint": base_run.channel_fingerprint,
        "retest_fingerprint": retest_run.channel_fingerprint,
        "fingerprint_changed": fingerprint_changed,
        "baseline_invalidated": baseline_invalidated,
        "invalidation_reason": invalidation_reason,
        "baseline_metrics": base_metrics,
        "retest_metrics": retest_metrics,
        "did_mention_rate": did_mention,
        "did_weighted_visibility": did_weighted,
    }
