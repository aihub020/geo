"""采集批次 URL 规范化、通道同步、月度预算闸门与成本预估服务。"""

from __future__ import annotations

from datetime import UTC, datetime, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import ChannelItemConfig, REPO_ROOT, get_config_bundle, load_yaml_dict, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    Channel,
    ChannelKind,
    MonitoringRun,
    MonitoringRunStatus,
    QuestionSet,
)
from app.metrics.sampling import calculate_mde
from app.providers.ai.base import compute_channel_fingerprint
from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ
from app.services import workspace_service

_MODE_GROUP_MAP = {
    "api_proxy": ("api_live", "API联网实测"),
    "consumer_manual": ("plugin_calibration", "插件C端真机校准"),
    "search_probe": ("search_probe", "搜索信源探针"),
}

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
    """幂等同步通道并清理数据库中重名/过期的冲突通道，明确区分 API联网实测 与 插件C端真机校准。"""
    bundle = get_config_bundle()
    load_dotenv_into_environ(REPO_ROOT / ".env")
    now = datetime.now(timezone.utc)
    result: list[dict[str, Any]] = []
    active_fps: set[str] = set()
    seen_keys: set[str] = set()

    for ch_cfg in bundle.channels.channels:
        if ch_cfg.channel_key in seen_keys:
            continue
        seen_keys.add(ch_cfg.channel_key)
        fp = compute_channel_fingerprint(ch_cfg)
        active_fps.add(fp)
        mode_group, mode_label = _MODE_GROUP_MAP.get(ch_cfg.kind, ("api_live", "API联网实测"))
        params_payload = {
            **ch_cfg.params,
            "channel_key": ch_cfg.channel_key,
            "name": ch_cfg.name,
            "mode_group": mode_group,
            "mode_label": mode_label,
            "estimated_unit_cost_cny": ch_cfg.estimated_unit_cost_cny,
        }
        existing = db.scalar(select(Channel).where(Channel.fingerprint == fp))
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
            existing.kind = ChannelKind(ch_cfg.kind)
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
                "mode_group": mode_group,
                "mode_label": mode_label,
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

    # 清理数据库中同 channel_key 或已下线的重名冲突旧通道（置为失效，保留外键历史可追溯）
    for stale in db.scalars(select(Channel).where(Channel.is_active.is_(True))).all():
        if stale.fingerprint not in active_fps:
            stale.is_active = False
            if stale.effective_to is None:
                stale.effective_to = now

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


def _resolve_frozen_question_set(db: Session, workspace_id: str, question_set_id: str) -> QuestionSet:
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
        raise AppError(code=ErrorCode.VALIDATION_ERROR, message=f"通道「{ch_cfg.name}」当前未启用", http_status=400)
    if ch_cfg.kind == "consumer_manual":
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"通道「{ch_cfg.name}」为插件C端真机校准通道，不走自动批量 API 采集",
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
    mde_snapshot = calculate_mde(
        n_questions=mde_n,
        baseline_rate=baseline_rate,
        alpha=bundle.settings.sampling.alpha,
        power=bundle.settings.sampling.power,
    )
    return {
        "workspace_id": workspace_id,
        "question_set_id": qs.id,
        "question_set_version": qs.version_tag,
        "channel_key": ch_cfg.channel_key,
        "channel_name": ch_cfg.name,
        "channel_fingerprint": compute_channel_fingerprint(ch_cfg),
        "question_count": total_questions,
        "eval_question_count": eval_questions,
        "repeats": resolved_repeats,
        "total_calls": total_calls,
        "unit_cost_cny": float(unit_cost),
        "estimated_cost_cny": float(estimated_cost),
        "monthly_budget_cny": float(budget),
        "monthly_spent_cny": float(round(spent, 4)),
        "remaining_budget_cny": float(round(remaining, 4)),
        "would_exceed_budget": (spent + estimated_cost) > budget,
        "mde_snapshot": mde_snapshot,
    }
