"""指标聚合、API-C端一致性、通道指纹漂移检测与 DiD 对比编排门面。"""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.db.models import (
    Channel,
    Entity,
    EntityRole,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    Question,
    QuestionSet,
)
from app.metrics.visibility import (
    aggregate_source_battlemap,
    compute_api_app_consistency,
    compute_visibility_metrics,
)
from app.services import action_service, judge_service, workspace_service
from app.services.metrics_diff_service import (
    _build_question_side_by_side_comparisons,
    get_workspace_metrics_diff,
)
from app.services.metrics_samples import (
    _compute_question_rate_map,
    _extract_run_samples,
    _normalize_utc,
    _pick_representative_answer,
    _pick_target_run,
)
from app.services.metrics_timeline_service import (
    get_workspace_metrics_timeline,
    get_workspace_oa_home,
)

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
