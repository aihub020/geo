"""多通道 AI 批量实测、预算闸门、MDE 评估与通道健康监控服务（正式链路零 Mock，逐题落库）。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import ChannelItemConfig, REPO_ROOT, get_config_bundle, load_yaml_dict, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerRecord,
    Channel,
    ChannelKind,
    Citation,
    Entity,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    QuestionSet,
)
from app.metrics.sampling import calculate_mde, evaluate_answer_validity, evaluate_channel_health
from app.providers.ai.base import BaseAIProvider, compute_channel_fingerprint
from app.providers.ai.probe_client import extract_domain, get_real_api_key, load_dotenv_into_environ
from app.providers.ai.registry import get_provider
from app.services import workspace_service

_MODE_GROUP_MAP = {
    "api_proxy": ("api_live", "API联网实测"),
    "consumer_manual": ("plugin_calibration", "插件C端真机校准"),
    "search_probe": ("search_probe", "搜索信源探针"),
}



from app.services.run_budget_service import (
    _find_channel_config,
    _load_url_norm_rules,
    _resolve_frozen_question_set,
    estimate_run,
    get_budget_summary,
    get_workspace_monthly_spend,
    normalize_citation_url,
    sync_channels_from_config,
)

def create_and_execute_run(
    db: Session,
    workspace_id: str,
    payload: dict[str, Any],
    *,
    provider_override: BaseAIProvider | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> MonitoringRun:
    """过预算闸门后执行真实在线采样，逐题 commit 落库，强制锁定 search_triggered=(len(citations)>0)。"""
    if str(payload.get("execution_mode") or "live").lower() == "mock":
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="正式实测链路已彻底禁用 mock 模式，请走真实在线 API 采集或插件C端真机校准",
            http_status=400,
        )

    bundle = get_config_bundle()
    if not bool(payload.get("confirm_live_cost", False)):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="真实在线采集会产生外部大模型 API 计费，必须勾选费用确认（confirm_live_cost=true）后方可发起",
            http_status=400,
        )

    channel_key = str(payload["channel_key"])
    question_set_id = str(payload["question_set_id"])
    run_type = MonitoringRunType(payload.get("run_type", MonitoringRunType.BASELINE))
    repeats = int(payload.get("repeats") or bundle.settings.sampling.repeats_default)
    baseline_rate = float(payload.get("baseline_rate", 0.20))

    synced_channels = sync_channels_from_config(db)
    channel_row_info = next((c for c in synced_channels if c["channel_key"] == channel_key), None)
    if channel_row_info is None:
        raise AppError(code=ErrorCode.RESOURCE_NOT_FOUND, message=f"未找到通道 '{channel_key}'", http_status=404)

    est = estimate_run(
        db,
        workspace_id=workspace_id,
        question_set_id=question_set_id,
        channel_key=channel_key,
        repeats=repeats,
        baseline_rate=baseline_rate,
    )
    if est["would_exceed_budget"]:
        rejected_run = MonitoringRun(
            workspace_id=workspace_id,
            question_set_id=question_set_id,
            run_type=run_type,
            channel_id=channel_row_info["id"],
            repeats=repeats,
            status=MonitoringRunStatus.BUDGET_REJECTED,
            estimated_cost_cny=Decimal(str(est["estimated_cost_cny"])),
            actual_cost_cny=Decimal("0.0000"),
            mde_snapshot=est["mde_snapshot"],
            health_metrics={"rejected_reason": "exceeded_monthly_budget", "execution_mode": "live"},
            channel_fingerprint=est["channel_fingerprint"],
        )
        db.add(rejected_run)
        db.commit()
        db.refresh(rejected_run)
        raise AppError(
            code=ErrorCode.BUDGET_EXCEEDED,
            message=f"预算闸门拦截：本轮预估费用 ¥{est['estimated_cost_cny']:.4f}，剩余月预算仅 ¥{est['remaining_budget_cny']:.4f}",
            http_status=400,
            data={"run_id": rejected_run.id, **est},
        )

    ch_cfg = _find_channel_config(channel_key)
    provider = provider_override or get_provider(ch_cfg)
    qs = _resolve_frozen_question_set(db, workspace_id, question_set_id)
    q_items = list(qs.items_snapshot or [])
    total_calls = len(q_items) * repeats

    run = MonitoringRun(
        workspace_id=workspace_id,
        question_set_id=qs.id,
        run_type=run_type,
        channel_id=channel_row_info["id"],
        repeats=repeats,
        status=MonitoringRunStatus.RUNNING,
        estimated_cost_cny=Decimal(str(est["estimated_cost_cny"])),
        actual_cost_cny=Decimal("0.0000"),
        mde_snapshot=est["mde_snapshot"],
        health_metrics={"execution_mode": "live", "progress": {"completed_calls": 0, "total_calls": total_calls}},
        channel_fingerprint=est["channel_fingerprint"],
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    url_rules = _load_url_norm_rules()
    require_search = bool(ch_cfg.params.get("enable_search", False))
    min_chars = bundle.settings.sampling.min_answer_chars
    refusal_kws = bundle.settings.sampling.refusal_keywords

    total_records = success_count = search_triggered_count = total_citations = valid_count = 0
    actual_cost_acc = Decimal("0.0000")

    for q_item in q_items:
        qid = str(q_item["question_id"])
        q_text = str(q_item["text"])
        q_intent = str(q_item.get("intent") or "selection")

        for r_idx in range(1, repeats + 1):
            resp = provider.ask(
                question_text=q_text,
                question_id=qid,
                question_intent=q_intent,
                repeat_index=r_idx,
            )
            clean_cites = [c for c in (resp.citations or []) if (c.url or "").strip()]
            # 强制锁定：0 条引用链接严禁标记为已触发联网
            actual_search_triggered = len(clean_cites) > 0

            total_records += 1
            if resp.success:
                success_count += 1
            if actual_search_triggered:
                search_triggered_count += 1
            total_citations += len(clean_cites)
            actual_cost_acc += Decimal(str(resp.cost_cny))

            is_valid, invalid_reason = evaluate_answer_validity(
                success=resp.success,
                answer_text=resp.answer_text,
                require_search=require_search,
                search_triggered=actual_search_triggered,
                is_question_in_frozen_set=True,
                fingerprint_matches=True,
                run_suspected_outage=False,
                min_answer_chars=min_chars,
                refusal_keywords=refusal_kws,
                truncated=resp.truncated,
            )
            if is_valid:
                valid_count += 1

            record = AnswerRecord(
                workspace_id=workspace_id,
                run_id=run.id,
                question_id=qid,
                repeat_index=r_idx,
                request_payload=resp.request_payload,
                raw_response_json=resp.raw_response_json,
                answer_text=resp.answer_text,
                response_sha256=resp.response_sha256 or "0" * 64,
                search_triggered=actual_search_triggered,
                returned_model_version=resp.returned_model_version,
                is_valid=is_valid,
                invalid_reason=invalid_reason,
            )
            db.add(record)
            db.flush()

            for cite in clean_cites:
                raw_u = cite.url.strip()
                db.add(
                    Citation(
                        workspace_id=workspace_id,
                        answer_record_id=record.id,
                        raw_url=raw_u,
                        normalized_url=normalize_citation_url(raw_u, url_rules),
                        final_url=None,
                        domain=cite.domain or extract_domain(raw_u),
                    )
                )

            run.actual_cost_cny = actual_cost_acc.quantize(Decimal("0.0001"))
            run.health_metrics = {
                "execution_mode": "live",
                "progress": {
                    "completed_calls": total_records,
                    "total_calls": total_calls,
                    "current_question": q_text[:80],
                },
            }
            db.commit()  # 逐题落库，防止长请求超时或中断丢数据
            if on_progress:
                on_progress(
                    {
                        "phase": "sampling",
                        "completed_calls": total_records,
                        "total_calls": total_calls,
                        "current_question": q_text[:80],
                    }
                )

    curr_metrics: dict[str, float] = {
        "success_rate": round(success_count / total_records, 4) if total_records else 0.0,
        "search_trigger_rate": round(search_triggered_count / total_records, 4) if total_records else 0.0,
        "avg_citations": round(total_citations / total_records, 4) if total_records else 0.0,
        "valid_rate": round(valid_count / total_records, 4) if total_records else 0.0,
        "total_records": float(total_records),
        "valid_records": float(valid_count),
    }
    prev_run = db.scalar(
        select(MonitoringRun)
        .where(
            MonitoringRun.workspace_id == workspace_id,
            MonitoringRun.channel_id == channel_row_info["id"],
            MonitoringRun.id != run.id,
            MonitoringRun.status == MonitoringRunStatus.COMPLETED,
        )
        .order_by(MonitoringRun.created_at.desc())
        .limit(1)
    )
    outage_check = evaluate_channel_health(
        current_metrics=curr_metrics,
        previous_metrics=prev_run.health_metrics if prev_run else None,
        drop_threshold=bundle.settings.channel.health_drop_threshold,
    )
    run.actual_cost_cny = actual_cost_acc.quantize(Decimal("0.0001"))
    run.health_metrics = {
        **curr_metrics,
        "execution_mode": "live",
        "outage_check": outage_check,
        "progress": {"completed_calls": total_records, "total_calls": total_calls},
    }
    run.status = (
        MonitoringRunStatus.SUSPECTED_OUTAGE
        if outage_check["is_suspected_outage"]
        else MonitoringRunStatus.COMPLETED
    )
    db.commit()
    db.refresh(run)
    return run


def list_runs(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """按工作区查询所有历史实测批次（附带通道模式分组与有效回答存证数）。"""
    workspace_service.get_workspace(db, workspace_id)
    rows = db.execute(
        select(MonitoringRun, Channel, QuestionSet)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .join(QuestionSet, MonitoringRun.question_set_id == QuestionSet.id)
        .where(MonitoringRun.workspace_id == workspace_id)
        .order_by(MonitoringRun.created_at.desc())
    ).all()
    run_ids = [run.id for run, _ch, _qs in rows]
    valid_counts: dict[str, int] = {}
    if run_ids:
        cnt_rows = db.execute(
            select(AnswerRecord.run_id, func.count(AnswerRecord.id))
            .where(AnswerRecord.run_id.in_(run_ids), AnswerRecord.is_valid.is_(True))
            .group_by(AnswerRecord.run_id)
        ).all()
        valid_counts = {str(rid): int(cnt) for rid, cnt in cnt_rows}

    results: list[dict[str, Any]] = []
    for run, ch, qs in rows:
        params = ch.params_json or {}
        kind_val = ch.kind.value if hasattr(ch.kind, "value") else str(ch.kind)
        mode_group, mode_label = _MODE_GROUP_MAP.get(kind_val, ("api_live", "API联网实测"))
        results.append(
            {
                "id": run.id,
                "workspace_id": run.workspace_id,
                "question_set_id": run.question_set_id,
                "question_set_version": qs.version_tag,
                "run_type": run.run_type.value,
                "channel_id": run.channel_id,
                "channel_key": params.get("channel_key", ch.provider),
                "channel_name": params.get("name", f"{ch.provider}/{ch.model_id}"),
                "provider": ch.provider,
                "kind": kind_val,
                "mode_group": mode_group,
                "mode_label": mode_label,
                "valid_records_count": valid_counts.get(run.id, 0),
                "repeats": run.repeats,
                "status": run.status.value,
                "estimated_cost_cny": float(run.estimated_cost_cny),
                "actual_cost_cny": float(run.actual_cost_cny),
                "mde_snapshot": run.mde_snapshot,
                "health_metrics": run.health_metrics,
                "channel_fingerprint": run.channel_fingerprint,
                "created_at": run.created_at,
            }
        )
    return results


def get_run_detail(db: Session, workspace_id: str, run_id: str) -> dict[str, Any]:
    """获取批次详情与全部不可变回答存证 + 原始引用网页及内容级归因明细。"""
    workspace_service.get_workspace(db, workspace_id)
    row = db.execute(
        select(MonitoringRun, Channel, QuestionSet)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .join(QuestionSet, MonitoringRun.question_set_id == QuestionSet.id)
        .where(MonitoringRun.id == run_id, MonitoringRun.workspace_id == workspace_id)
    ).first()
    if row is None:
        raise AppError(code=ErrorCode.RESOURCE_NOT_FOUND, message=f"当前工作区中不存在采集批次 '{run_id}'", http_status=404)
    run, ch, qs = row
    question_text_map = {str(item["question_id"]): str(item.get("text") or "") for item in (qs.items_snapshot or [])}
    entity_name_map = {
        e.id: e.name for e in db.scalars(select(Entity).where(Entity.workspace_id == workspace_id)).all()
    }
    records = list(
        db.scalars(
            select(AnswerRecord)
            .where(AnswerRecord.run_id == run.id, AnswerRecord.workspace_id == workspace_id)
            .order_by(AnswerRecord.created_at.asc(), AnswerRecord.repeat_index.asc())
        ).all()
    )
    record_ids = [rec.id for rec in records]
    cites_by_rec: dict[str, list[dict[str, Any]]] = {rid: [] for rid in record_ids}
    if record_ids:
        for c in db.scalars(
            select(Citation).where(Citation.workspace_id == workspace_id, Citation.answer_record_id.in_(record_ids))
        ).all():
            cites_by_rec.setdefault(c.answer_record_id, []).append(
                {
                    "id": c.id,
                    "raw_url": c.raw_url,
                    "normalized_url": c.normalized_url,
                    "final_url": c.final_url,
                    "domain": c.domain,
                    "platform_type": c.platform_type,
                    "matched_entity_id": c.matched_entity_id,
                    "matched_entity_name": entity_name_map.get(c.matched_entity_id) if c.matched_entity_id else None,
                    "matched_action_log_id": c.matched_action_log_id,
                }
            )
    params = ch.params_json or {}
    return {
        "run": {
            "id": run.id,
            "workspace_id": run.workspace_id,
            "question_set_id": run.question_set_id,
            "question_set_version": qs.version_tag,
            "run_type": run.run_type.value,
            "channel_id": run.channel_id,
            "channel_key": params.get("channel_key", ch.provider),
            "channel_name": params.get("name", f"{ch.provider}/{ch.model_id}"),
            "repeats": run.repeats,
            "status": run.status.value,
            "estimated_cost_cny": float(run.estimated_cost_cny),
            "actual_cost_cny": float(run.actual_cost_cny),
            "mde_snapshot": run.mde_snapshot,
            "health_metrics": run.health_metrics,
            "channel_fingerprint": run.channel_fingerprint,
            "created_at": run.created_at,
        },
        "answer_records": [
            {
                "id": rec.id,
                "question_id": rec.question_id,
                "question_text": question_text_map.get(rec.question_id, ""),
                "repeat_index": rec.repeat_index,
                "answer_text": rec.answer_text,
                "response_sha256": rec.response_sha256,
                "search_triggered": rec.search_triggered,
                "returned_model_version": rec.returned_model_version,
                "is_valid": rec.is_valid,
                "invalid_reason": rec.invalid_reason,
                "citations": cites_by_rec.get(rec.id, []),
                "created_at": rec.created_at,
            }
            for rec in records
        ],
    }
