"""多通道 AI 批量实测、预算闸门、MDE 评估与通道健康监控服务。

严格遵循 AGENTS.md 与 docs/SPEC.md 3.1 / 3.4 / 4.2–4.3 节：
1. 强制 workspace_id 多租户硬隔离；
2. 严禁未冻结题库发起采集，严禁未二次确认发起真实在线付费请求；
3. 超月度预算自动写入 budget_rejected 留痕并拦截；
4. answer_records 严格 Append-only 插入，严禁任何 UPDATE / DELETE；
5. 通道健康度相对上一正常批次骤降超阈值自动标为 suspected_outage。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal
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
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    QuestionSet,
)
from app.metrics.sampling import (
    calculate_mde,
    evaluate_answer_validity,
    evaluate_channel_health,
)
from app.providers.ai.base import compute_channel_fingerprint
from app.providers.ai.probe_client import extract_domain, get_real_api_key, load_dotenv_into_environ
from app.providers.ai.registry import get_provider
from app.services import workspace_service


def _load_url_norm_rules() -> dict[str, Any]:
    bundle = get_config_bundle()
    path = resolve_project_path(bundle.settings.paths.url_normalize_config, base_root=REPO_ROOT)
    return load_yaml_dict(path)


def normalize_citation_url(raw_url: str, rules: dict[str, Any] | None = None) -> str:
    """按 config/url_normalize.yaml 规范化引用 URL（去追踪参数、统一协议与域名大小写）。"""
    cfg = rules or _load_url_norm_rules()
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return cleaned

    scheme = "https" if cfg.get("force_https", True) else (parsed.scheme or "https")
    netloc = parsed.netloc
    if cfg.get("lowercase_host", True):
        netloc = netloc.lower()
    for prefix in cfg.get("strip_subdomains") or []:
        if netloc.startswith(prefix):
            netloc = netloc[len(prefix) :]

    strip_prefixes = tuple(str(p).lower() for p in (cfg.get("strip_query_prefixes") or []))
    filtered_q = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not any(k.lower().startswith(pfx) for pfx in strip_prefixes)
    ]
    query_str = urlencode(filtered_q)
    path = parsed.path or ""
    if cfg.get("strip_trailing_slash", True) and len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    return urlunparse((scheme, netloc, path, "", query_str, ""))


def _find_channel_config(channel_key: str) -> ChannelItemConfig:
    bundle = get_config_bundle()
    for ch in bundle.channels.channels:
        if ch.channel_key == channel_key:
            return ch
    raise AppError(
        code=ErrorCode.RESOURCE_NOT_FOUND,
        message=f"channels.yaml 中不存在通道 '{channel_key}'",
        http_status=404,
    )


def sync_channels_from_config(db: Session) -> list[dict[str, Any]]:
    """从 config/channels.yaml 幂等同步通道与指纹至 channels 表，并附带健康与密钥就绪状态。"""
    bundle = get_config_bundle()
    load_dotenv_into_environ(REPO_ROOT / ".env")
    now = datetime.now(timezone.utc)
    result: list[dict[str, Any]] = []

    for ch_cfg in bundle.channels.channels:
        fp = compute_channel_fingerprint(ch_cfg)
        existing = db.scalar(select(Channel).where(Channel.fingerprint == fp))
        params_payload = {
            **ch_cfg.params,
            "channel_key": ch_cfg.channel_key,
            "name": ch_cfg.name,
            "estimated_unit_cost_cny": ch_cfg.estimated_unit_cost_cny,
        }
        if existing is None:
            existing = Channel(
                kind=ChannelKind(ch_cfg.kind),
                provider=ch_cfg.provider,
                model_id=ch_cfg.model_id,
                params_json=params_payload,
                fingerprint=fp,
                is_active=ch_cfg.is_active,
                effective_from=now,
                effective_to=None if ch_cfg.is_active else now,
            )
            db.add(existing)
            db.flush()
        else:
            existing.is_active = ch_cfg.is_active
            existing.params_json = params_payload
            if not ch_cfg.is_active and existing.effective_to is None:
                existing.effective_to = now
            elif ch_cfg.is_active:
                existing.effective_to = None

        latest_run = db.scalar(
            select(MonitoringRun)
            .where(MonitoringRun.channel_id == existing.id)
            .order_by(MonitoringRun.created_at.desc())
            .limit(1)
        )
        has_api_key = bool(get_real_api_key(ch_cfg.api_key_env)) if ch_cfg.api_key_env else True
        result.append(
            {
                "id": existing.id,
                "channel_key": ch_cfg.channel_key,
                "name": ch_cfg.name,
                "kind": ch_cfg.kind,
                "provider": ch_cfg.provider,
                "model_id": ch_cfg.model_id,
                "is_active": ch_cfg.is_active,
                "estimated_unit_cost_cny": ch_cfg.estimated_unit_cost_cny,
                "fingerprint": fp,
                "has_api_key": has_api_key,
                "latest_run_status": latest_run.status.value if latest_run else None,
                "latest_health_metrics": latest_run.health_metrics if latest_run else None,
            }
        )

    db.commit()
    return result


def get_workspace_monthly_spend(
    db: Session,
    workspace_id: str,
    now: datetime | None = None,
) -> tuple[Decimal, int]:
    """统计工作区当前 UTC 自然月内的实际 API 消耗金额与有效批次数。"""
    ref = now or datetime.now(timezone.utc)
    month_start = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    stmt = select(
        func.coalesce(func.sum(MonitoringRun.actual_cost_cny), Decimal("0.0000")),
        func.count(MonitoringRun.id),
    ).where(
        MonitoringRun.workspace_id == workspace_id,
        MonitoringRun.created_at >= month_start,
        MonitoringRun.status != MonitoringRunStatus.BUDGET_REJECTED,
    )
    total_spent, count = db.execute(stmt).one()
    return Decimal(str(total_spent or "0")), int(count or 0)


def get_budget_summary(db: Session, workspace_id: str) -> dict[str, Any]:
    """返回工作区本月预算、已花费、剩余额度与使用率。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    spent, run_count = get_workspace_monthly_spend(db, workspace_id)
    budget = Decimal(str(ws.monthly_budget_cny))
    remaining = max(Decimal("0.0000"), budget - spent)
    usage_ratio = float(spent / budget) if budget > 0 else 0.0
    return {
        "workspace_id": workspace_id,
        "workspace_name": ws.name,
        "monthly_budget_cny": float(budget),
        "monthly_spent_cny": float(round(spent, 4)),
        "remaining_budget_cny": float(round(remaining, 4)),
        "usage_ratio": round(usage_ratio, 4),
        "run_count_this_month": run_count,
    }


def _resolve_frozen_question_set(
    db: Session,
    workspace_id: str,
    question_set_id: str,
) -> QuestionSet:
    qs = db.scalar(
        select(QuestionSet).where(
            QuestionSet.id == question_set_id,
            QuestionSet.workspace_id == workspace_id,
        )
    )
    if qs is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区不存在题库版本 '{question_set_id}'",
            http_status=404,
        )
    if not qs.is_frozen:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="未冻结题库严禁用于正式采样，请先在「问题库」完成冻结",
            http_status=400,
        )
    return qs


def estimate_run(
    db: Session,
    workspace_id: str,
    question_set_id: str,
    channel_key: str,
    repeats: int | None = None,
    baseline_rate: float = 0.20,
) -> dict[str, Any]:
    """在发起批量实测前预估费用、校验月度预算余额并计算 MDE 样本提示。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    resolved_repeats = int(repeats if repeats is not None else bundle.settings.sampling.repeats_default)

    qs = _resolve_frozen_question_set(db, workspace_id, question_set_id)
    ch_cfg = _find_channel_config(channel_key)
    if not ch_cfg.is_active:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"通道「{ch_cfg.name}」当前未启用",
            http_status=400,
        )
    if ch_cfg.kind == "consumer_manual":
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"通道「{ch_cfg.name}」为 C 端人工校准通道，不走自动批量 API 采集",
            http_status=400,
        )

    items = list(qs.items_snapshot or [])
    total_questions = len(items)
    eval_questions = sum(1 for item in items if item.get("group") in {"treatment", "control"})
    mde_n = eval_questions if eval_questions > 0 else total_questions

    total_calls = total_questions * resolved_repeats
    unit_cost = Decimal(str(ch_cfg.estimated_unit_cost_cny))
    estimated_cost = (unit_cost * total_calls).quantize(Decimal("0.0001"))

    spent, _ = get_workspace_monthly_spend(db, workspace_id)
    budget = Decimal(str(ws.monthly_budget_cny))
    remaining = max(Decimal("0.0000"), budget - spent)
    would_exceed = (spent + estimated_cost) > budget

    mde_snapshot = calculate_mde(
        n_questions=mde_n,
        baseline_rate=baseline_rate,
        alpha=bundle.settings.sampling.alpha,
        power=bundle.settings.sampling.power,
    )
    fingerprint = compute_channel_fingerprint(ch_cfg)

    return {
        "workspace_id": workspace_id,
        "question_set_id": qs.id,
        "question_set_version": qs.version_tag,
        "channel_key": ch_cfg.channel_key,
        "channel_name": ch_cfg.name,
        "channel_fingerprint": fingerprint,
        "question_count": total_questions,
        "eval_question_count": eval_questions,
        "repeats": resolved_repeats,
        "total_calls": total_calls,
        "unit_cost_cny": float(unit_cost),
        "estimated_cost_cny": float(estimated_cost),
        "monthly_budget_cny": float(budget),
        "monthly_spent_cny": float(round(spent, 4)),
        "remaining_budget_cny": float(round(remaining, 4)),
        "would_exceed_budget": would_exceed,
        "mde_snapshot": mde_snapshot,
    }


def create_and_execute_run(
    db: Session,
    workspace_id: str,
    payload: dict[str, Any],
) -> MonitoringRun:
    """过预算闸门后执行多通道重复采样、有效样本过滤、存证入库与通道健康检查。"""
    bundle = get_config_bundle()
    execution_mode: Literal["mock", "live"] = payload.get("execution_mode", "mock")
    confirm_live_cost = bool(payload.get("confirm_live_cost", False))
    simulate_outage = bool(payload.get("simulate_outage", False))

    if execution_mode == "live" and not confirm_live_cost:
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

    # 同步通道并预估费用与 MDE
    synced_channels = sync_channels_from_config(db)
    channel_row_info = next((c for c in synced_channels if c["channel_key"] == channel_key), None)
    if channel_row_info is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"未找到通道 '{channel_key}'",
            http_status=404,
        )

    est = estimate_run(
        db,
        workspace_id=workspace_id,
        question_set_id=question_set_id,
        channel_key=channel_key,
        repeats=repeats,
        baseline_rate=baseline_rate,
    )

    # 1. 预算闸门：超限直接写入 budget_rejected 留痕并拦截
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
            health_metrics={
                "rejected_reason": "exceeded_monthly_budget",
                "execution_mode": execution_mode,
            },
            channel_fingerprint=est["channel_fingerprint"],
        )
        db.add(rejected_run)
        db.commit()
        db.refresh(rejected_run)
        raise AppError(
            code=ErrorCode.BUDGET_EXCEEDED,
            message=(
                f"预算闸门拦截：本轮预估费用 ¥{est['estimated_cost_cny']:.4f}，"
                f"剩余月预算仅 ¥{est['remaining_budget_cny']:.4f}"
            ),
            http_status=400,
            data={"run_id": rejected_run.id, **est},
        )

    # 2. 初始化 Provider（Live 模式缺 Key 时此处直接阻断，不产生空跑脏记录）
    ch_cfg = _find_channel_config(channel_key)
    provider = get_provider(
        ch_cfg,
        execution_mode=execution_mode,
        simulate_outage=simulate_outage if execution_mode == "mock" else False,
    )

    qs = _resolve_frozen_question_set(db, workspace_id, question_set_id)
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
        channel_fingerprint=est["channel_fingerprint"],
    )
    db.add(run)
    db.flush()

    url_rules = _load_url_norm_rules()
    require_search = bool(ch_cfg.params.get("enable_search", False))
    min_chars = bundle.settings.sampling.min_answer_chars
    refusal_kws = bundle.settings.sampling.refusal_keywords

    total_records = 0
    success_count = 0
    search_triggered_count = 0
    total_citations = 0
    valid_count = 0
    actual_cost_acc = Decimal("0.0000")

    for q_item in list(qs.items_snapshot or []):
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
            total_records += 1
            if resp.success:
                success_count += 1
            if resp.search_triggered:
                search_triggered_count += 1
            total_citations += len(resp.citations)
            actual_cost_acc += Decimal(str(resp.cost_cny))

            is_valid, invalid_reason = evaluate_answer_validity(
                success=resp.success,
                answer_text=resp.answer_text,
                require_search=require_search,
                search_triggered=resp.search_triggered,
                is_question_in_frozen_set=True,
                fingerprint_matches=True,
                run_suspected_outage=False,
                min_answer_chars=min_chars,
                refusal_keywords=refusal_kws,
                truncated=resp.truncated,
            )
            if is_valid:
                valid_count += 1

            # 仅 Append-only 插入不可变存证记录
            record = AnswerRecord(
                workspace_id=workspace_id,
                run_id=run.id,
                question_id=qid,
                repeat_index=r_idx,
                request_payload=resp.request_payload,
                raw_response_json=resp.raw_response_json,
                answer_text=resp.answer_text,
                response_sha256=resp.response_sha256 or "0" * 64,
                search_triggered=resp.search_triggered,
                returned_model_version=resp.returned_model_version,
                is_valid=is_valid,
                invalid_reason=invalid_reason,
            )
            db.add(record)
            db.flush()

            for cite in resp.citations:
                raw_u = cite.url.strip()
                if not raw_u:
                    continue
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
        "execution_mode": execution_mode,
        "outage_check": outage_check,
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
    """按工作区查询所有历史实测批次（附带通道详情与有效回答存证数）。"""
    from sqlalchemy import func

    workspace_service.get_workspace(db, workspace_id)
    stmt = (
        select(MonitoringRun, Channel, QuestionSet)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .join(QuestionSet, MonitoringRun.question_set_id == QuestionSet.id)
        .where(MonitoringRun.workspace_id == workspace_id)
        .order_by(MonitoringRun.created_at.desc())
    )
    rows = db.execute(stmt).all()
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
                "kind": ch.kind.value if hasattr(ch.kind, "value") else str(ch.kind),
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
    """获取批次详情与全部不可变回答存证 + 原始引用网页列表。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = (
        select(MonitoringRun, Channel, QuestionSet)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .join(QuestionSet, MonitoringRun.question_set_id == QuestionSet.id)
        .where(
            MonitoringRun.id == run_id,
            MonitoringRun.workspace_id == workspace_id,
        )
    )
    row = db.execute(stmt).first()
    if row is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在采集批次 '{run_id}'",
            http_status=404,
        )
    run, ch, qs = row
    question_text_map = {
        str(item["question_id"]): str(item.get("text") or "")
        for item in (qs.items_snapshot or [])
    }

    records = list(
        db.scalars(
            select(AnswerRecord)
            .where(
                AnswerRecord.run_id == run.id,
                AnswerRecord.workspace_id == workspace_id,
            )
            .order_by(AnswerRecord.created_at.asc(), AnswerRecord.repeat_index.asc())
        ).all()
    )
    record_ids = [rec.id for rec in records]
    cites_by_rec: dict[str, list[dict[str, Any]]] = {rid: [] for rid in record_ids}
    if record_ids:
        citations = db.scalars(
            select(Citation).where(
                Citation.workspace_id == workspace_id,
                Citation.answer_record_id.in_(record_ids),
            )
        ).all()
        for c in citations:
            cites_by_rec.setdefault(c.answer_record_id, []).append(
                {
                    "id": c.id,
                    "raw_url": c.raw_url,
                    "normalized_url": c.normalized_url,
                    "domain": c.domain,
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
