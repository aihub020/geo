"""多轮趋势时间轴、引文衰减监测与 OA 首页作战台聚合服务。"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.db.models import (
    ActionLog,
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
    build_action_timeline_markers,
    compute_visibility_metrics,
)
from app.services import action_service, fact_service, judge_service, workspace_service
from app.services.metrics_samples import _extract_run_samples, _normalize_utc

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
    from app.services.metrics_service import get_workspace_metrics_overview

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
    # 我方置顶，其余同行按提及率与推荐率降序排列，避免新入库 0% 实体挤掉真实有数据的同行
    competitor_bars.sort(
        key=lambda b: (
            1 if b["role"] == "self" else 0,
            b["mention_pct"],
            b["recommendation_pct"],
        ),
        reverse=True,
    )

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

    from app.services import action_center_service

    action_center = action_center_service.get_workspace_action_center(db, ws.id, limit=6)

    latest_audit_at = audits[0].created_at.isoformat() if audits else None
    latest_run_at = (
        max((r.updated_at or r.created_at) for r in completed_runs).isoformat()
        if completed_runs
        else None
    )
    oa_data_transparency = {
        "ai_metrics": {
            "source_type": "historical_ai_run" if has_samples else "not_measured",
            "label": f"🟢 真实 AI 实测（{int(sm.get('sample_count') or 0)} 条样本）" if has_samples else "⚪ 尚未完成 AI 实测",
            "captured_at": latest_run_at,
        },
        "full_diagnosis": {
            "source_type": "live_crawl" if audits else "not_measured",
            "label": "🟢 已完成全网深度采集" if audits else "⚪ 尚未执行全网深度采集",
            "captured_at": latest_audit_at,
        },
        "detail": {},
    }

    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "industry_pack": ws.industry_pack,
        "enabled_channels": enabled_channels,
        "directory_status": dir_status or "draft",
        "weekly_todos": weekly_todos,
        "action_cards": action_center["cards"],
        "channel_health": channel_health,
        "competitor_bars": competitor_bars,
        "expiry_alerts": expiry_alerts,
        "recent_opportunities": recent_opportunities,
        "bayesian_weights": bayesian_weights,
        "hallucination_count": len(hallucinations),
        "verified_fact_count": verified_fact_count,
        "question_count": question_count,
        "data_transparency": oa_data_transparency,
        "warnings": [],
    }
