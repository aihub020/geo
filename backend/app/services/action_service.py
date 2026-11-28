"""执行台账（action_logs）与发布 URL 引用命中追踪服务（T-17）。

硬红线：
1. 严守 21 表封顶，复用 action_logs / citations / generated_assets / questions / answer_records / monitoring_runs；
2. 强制 workspace_id 多租户硬隔离，严禁跨工作区查询或匹配；
3. 绑定资产发布时，未过合规闸门或含 [待确认] 的资产代码层硬拦截，合规 ready 资产登记台账后自动流转为 published；
4. 复用 app.judges.url_matcher 自动匹配 citations 引用命中，发布 URL 命中率唯一委托 app.metrics.visibility.compute_action_url_hit_rate 纯函数计算；
5. 严禁对 answer_records 执行任何 UPDATE / DELETE（Append-only）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle, load_yaml_dict, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    ActionLog,
    AnswerRecord,
    AssetStatus,
    Citation,
    Entity,
    GeneratedAsset,
    MonitoringRun,
    MonitoringRunStatus,
    Question,
)
from app.judges.url_matcher import match_citation_attribution
from app.metrics.visibility import compute_action_url_hit_rate
from app.services import asset_service, run_service, workspace_service

_EXCLUDED_RUN_STATUSES = {
    MonitoringRunStatus.SUSPECTED_OUTAGE,
    MonitoringRunStatus.JUDGE_BUG_BLOCKED,
    MonitoringRunStatus.BUDGET_REJECTED,
}


def _parse_published_at(raw: datetime | str | None) -> datetime:
    if raw is None:
        return datetime.now(timezone.utc)
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=timezone.utc) if raw.tzinfo is None else raw.astimezone(timezone.utc)
    text = str(raw).strip()
    if not text:
        return datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"发布日期时间格式无效：'{text}'",
            http_status=400,
        ) from exc
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _validate_published_url(raw_url: str) -> str:
    cleaned = (raw_url or "").strip()
    if not cleaned or not cleaned.lower().startswith(("http://", "https://")):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="请填写以 http:// 或 https:// 开头的真实发布 URL",
            http_status=400,
        )
    return cleaned


def _validate_action_type(action_type: str) -> str:
    bundle = get_config_bundle()
    allowed = {item.key for item in bundle.settings.action_ledger.action_types}
    cleaned = (action_type or "").strip()
    if cleaned not in allowed:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"不支持的执行动作类型 '{cleaned}'，允许值：{sorted(allowed)}",
            http_status=400,
        )
    return cleaned


def _validate_workspace_questions(
    db: Session,
    workspace_id: str,
    question_ids: list[str] | None,
) -> list[str]:
    cleaned_ids = [str(qid).strip() for qid in (question_ids or []) if str(qid).strip()]
    if not cleaned_ids:
        return []
    unique_ids = list(dict.fromkeys(cleaned_ids))
    found_ids = set(
        db.scalars(
            select(Question.id).where(
                Question.workspace_id == workspace_id,
                Question.id.in_(unique_ids),
            )
        ).all()
    )
    missing = [qid for qid in unique_ids if qid not in found_ids]
    if missing:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"关联问题不属于当前工作区或不存在：{', '.join(missing[:5])}",
            http_status=404,
        )
    return unique_ids


def sync_workspace_citation_action_matches(
    db: Session,
    workspace_id: str,
) -> dict[str, Any]:
    """复用 url_matcher 扫描并刷新当前工作区全部 citations 对 action_logs 的引用命中归因。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]
    url_rules = run_service._load_url_norm_rules()

    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    entity_dicts = [
        {
            "id": e.id,
            "name": e.name,
            "role": e.role.value,
            "aliases": list(e.aliases or []),
            "negative_aliases": list(e.negative_aliases or []),
            "domains": list(e.domains or []),
        }
        for e in entities
    ]

    action_logs = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == ws.id)
            .order_by(ActionLog.published_at.desc())
        ).all()
    )
    action_dicts = [{"id": a.id, "published_url": a.published_url} for a in action_logs]

    citations = list(db.scalars(select(Citation).where(Citation.workspace_id == ws.id)).all())
    matched_count = 0
    updated_count = 0
    for cite in citations:
        attr_info = match_citation_attribution(
            raw_url=cite.raw_url,
            entities=entity_dicts,
            action_logs=action_dicts,
            pack=pack,
            url_rules=url_rules,
            final_url=cite.final_url,
            wechat_fingerprint=cite.wechat_fingerprint,
        )
        new_action_id = attr_info["matched_action_log_id"]
        if (
            cite.matched_action_log_id != new_action_id
            or cite.normalized_url != attr_info["normalized_url"]
            or cite.domain != attr_info["domain"]
            or cite.platform_type != attr_info["platform_type"]
            or cite.matched_entity_id != attr_info["matched_entity_id"]
        ):
            cite.normalized_url = attr_info["normalized_url"]
            cite.domain = attr_info["domain"]
            cite.platform_type = attr_info["platform_type"]
            cite.matched_entity_id = attr_info["matched_entity_id"]
            cite.matched_action_log_id = new_action_id
            updated_count += 1
        if new_action_id:
            matched_count += 1

    db.commit()
    hit_summary = compute_workspace_action_hit_summary(db, ws.id)
    return {
        "workspace_id": ws.id,
        "scanned_citations": len(citations),
        "matched_citations": matched_count,
        "updated_citations": updated_count,
        "hit_summary": hit_summary,
    }


def compute_workspace_action_hit_summary(
    db: Session,
    workspace_id: str,
) -> dict[str, Any]:
    """聚合工作区执行台账与有效样本引用，委托 metrics.visibility 纯函数计算发布 URL 命中率。"""
    action_logs = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == workspace_id)
            .order_by(ActionLog.published_at.desc())
        ).all()
    )
    if not action_logs:
        return compute_action_url_hit_rate([], [])

    stmt = (
        select(Citation, AnswerRecord, MonitoringRun, Question)
        .join(AnswerRecord, Citation.answer_record_id == AnswerRecord.id)
        .join(MonitoringRun, AnswerRecord.run_id == MonitoringRun.id)
        .join(Question, AnswerRecord.question_id == Question.id)
        .where(
            Citation.workspace_id == workspace_id,
            AnswerRecord.workspace_id == workspace_id,
            MonitoringRun.workspace_id == workspace_id,
            AnswerRecord.is_valid.is_(True),
            Citation.matched_action_log_id.is_not(None),
        )
    )
    rows = db.execute(stmt).all()

    citation_inputs: list[dict[str, Any]] = []
    for cite, rec, run, q in rows:
        if run.status in _EXCLUDED_RUN_STATUSES:
            continue
        citation_inputs.append(
            {
                "citation_id": cite.id,
                "matched_action_log_id": cite.matched_action_log_id,
                "run_id": run.id,
                "question_id": q.id,
                "question_text": q.text,
                "raw_url": cite.raw_url,
                "normalized_url": cite.normalized_url,
                "domain": cite.domain,
                "captured_at": rec.created_at,
            }
        )

    action_inputs = [
        {
            "id": a.id,
            "published_url": a.published_url,
            "published_at": a.published_at,
        }
        for a in action_logs
    ]
    return compute_action_url_hit_rate(action_inputs, citation_inputs, enforce_post_publish=True)


def get_action_ledger_meta(
    db: Session,
    workspace_id: str,
) -> dict[str, Any]:
    """获取执行台账工作台所需的配置字典、行业包发布平台清单、索引平台与待发布合规资产队列。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    # 合并通用平台与当前行业包高权重平台（跨行业零硬编码）
    platforms: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for p in bundle.settings.action_ledger.default_platforms:
        domain = p.domain
        if p.category == "L1":
            url = bundle.settings.directory.base_url
        elif domain:
            url = f"https://{domain}"
        else:
            url = ""
        platforms.append(
            {
                "name": p.name,
                "domain": domain,
                "url": url,
                "category": p.category,
                "priority": "high",
            }
        )
        seen_names.add(p.name)

    for cat_key, entries in (
        ("b2b", pack.platforms.b2b),
        ("media_and_associations", pack.platforms.media_and_associations),
        ("wiki_and_registry", pack.platforms.wiki_and_registry),
    ):
        for entry in entries:
            if entry.name in seen_names:
                continue
            seen_names.add(entry.name)
            platforms.append(
                {
                    "name": entry.name,
                    "domain": entry.domain,
                    "url": f"https://{entry.domain}",
                    "category": cat_key,
                    "priority": entry.priority,
                }
            )

    ready_assets_data = asset_service.list_workspace_assets(
        db, ws.id, status=AssetStatus.READY.value
    )
    published_assets_data = asset_service.list_workspace_assets(
        db, ws.id, status=AssetStatus.PUBLISHED.value
    )

    pref_path = resolve_project_path("config/platform_preferences.yaml")
    platform_preferences: list[dict[str, Any]] = []
    if pref_path.exists():
        try:
            pref_data = load_yaml_dict(pref_path)
            platform_preferences = pref_data.get("platforms", [])
        except Exception:
            platform_preferences = []

    return {
        "workspace_id": ws.id,
        "industry_pack": ws.industry_pack,
        "action_types": [item.model_dump() for item in bundle.settings.action_ledger.action_types],
        "platforms": platforms,
        "index_platforms": [item.model_dump() for item in bundle.settings.directory.index_platforms],
        "platform_preferences": platform_preferences,
        "ready_assets": ready_assets_data["assets"],
        "ready_assets_count": ready_assets_data["total_count"],
        "published_assets_count": published_assets_data["total_count"],
    }


def _serialize_action_log(
    log: ActionLog,
    *,
    action_type_labels: dict[str, str],
    asset_map: dict[str, GeneratedAsset],
    question_map: dict[str, Question],
    hit_info: dict[str, Any] | None,
    url_rules: dict[str, Any],
) -> dict[str, Any]:
    linked_asset = asset_map.get(log.asset_id) if log.asset_id else None
    asset_title: str | None = None
    asset_type: str | None = None
    if linked_asset is not None:
        report = linked_asset.compliance_report or {}
        asset_title = str(report.get("title") or f"{linked_asset.asset_type.value} ({linked_asset.id[:8]})")
        asset_type = linked_asset.asset_type.value

    q_items = []
    for qid in (log.question_ids or []):
        q = question_map.get(qid)
        q_items.append(
            {
                "id": qid,
                "text": q.text if q else f"问题 {qid[:8]}",
                "quadrant": q.quadrant.value if q else "unclassified",
            }
        )

    hit = hit_info or {
        "is_hit": False,
        "post_publish_hit_count": 0,
        "pre_publish_hit_count": 0,
        "hit_run_ids": [],
        "hit_question_ids": [],
        "hit_citations": [],
    }
    return {
        "id": log.id,
        "workspace_id": log.workspace_id,
        "action_type": log.action_type,
        "action_type_label": action_type_labels.get(log.action_type, log.action_type),
        "published_url": log.published_url,
        "normalized_url": run_service.normalize_citation_url(log.published_url, url_rules),
        "platform": log.platform,
        "published_at": log.published_at.isoformat() if log.published_at else None,
        "question_ids": list(log.question_ids or []),
        "questions": q_items,
        "asset_id": log.asset_id,
        "asset_title": asset_title,
        "asset_type": asset_type,
        "index_submitted": bool(log.index_submitted),
        "citation_hit": hit,
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "updated_at": log.updated_at.isoformat() if log.updated_at else None,
    }


def list_workspace_action_logs(
    db: Session,
    workspace_id: str,
    *,
    action_type: str | None = None,
    platform: str | None = None,
    index_submitted: bool | None = None,
) -> dict[str, Any]:
    """按工作区隔离列出全部执行台账，并附带纯函数计算的发布 URL 引用命中率。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    url_rules = run_service._load_url_norm_rules()
    action_type_labels = {
        item.key: item.label for item in bundle.settings.action_ledger.action_types
    }

    stmt = (
        select(ActionLog)
        .where(ActionLog.workspace_id == ws.id)
        .order_by(ActionLog.published_at.desc(), ActionLog.created_at.desc())
    )
    if action_type:
        stmt = stmt.where(ActionLog.action_type == action_type)
    if platform:
        stmt = stmt.where(ActionLog.platform == platform)
    if index_submitted is not None:
        stmt = stmt.where(ActionLog.index_submitted.is_(index_submitted))

    logs = list(db.scalars(stmt).all())

    asset_ids = list({log.asset_id for log in logs if log.asset_id})
    asset_map: dict[str, GeneratedAsset] = {}
    if asset_ids:
        for asset in db.scalars(
            select(GeneratedAsset).where(
                GeneratedAsset.workspace_id == ws.id,
                GeneratedAsset.id.in_(asset_ids),
            )
        ).all():
            asset_map[asset.id] = asset

    q_ids = list({qid for log in logs for qid in (log.question_ids or [])})
    question_map: dict[str, Question] = {}
    if q_ids:
        for q in db.scalars(
            select(Question).where(
                Question.workspace_id == ws.id,
                Question.id.in_(q_ids),
            )
        ).all():
            question_map[q.id] = q

    hit_summary = compute_workspace_action_hit_summary(db, ws.id)
    by_action = hit_summary.get("by_action") or {}

    serialized = [
        _serialize_action_log(
            log,
            action_type_labels=action_type_labels,
            asset_map=asset_map,
            question_map=question_map,
            hit_info=by_action.get(log.id),
            url_rules=url_rules,
        )
        for log in logs
    ]

    all_logs_count = hit_summary["total_actions"]
    index_submitted_count = sum(1 for item in serialized if item["index_submitted"])

    return {
        "workspace_id": ws.id,
        "total_count": len(serialized),
        "all_actions_count": all_logs_count,
        "index_submitted_count": index_submitted_count,
        "hit_summary": {
            "total_actions": hit_summary["total_actions"],
            "hit_actions": hit_summary["hit_actions"],
            "action_url_hit_rate": hit_summary["action_url_hit_rate"],
            "total_post_publish_citation_hits": hit_summary["total_post_publish_citation_hits"],
            "total_pre_publish_citation_hits": hit_summary["total_pre_publish_citation_hits"],
        },
        "action_logs": serialized,
    }


def create_action_log(
    db: Session,
    workspace_id: str,
    *,
    action_type: str,
    published_url: str,
    platform: str,
    published_at: datetime | str | None = None,
    question_ids: list[str] | None = None,
    asset_id: str | None = None,
    index_submitted: bool = False,
) -> dict[str, Any]:
    """登记执行台账，绑定资产时校验合规闸门并自动流转为 published，随即刷新引用命中。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    clean_type = _validate_action_type(action_type)
    clean_url = _validate_published_url(published_url)
    clean_platform = (platform or "").strip()
    if not clean_platform:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="请填写发布平台名称",
            http_status=400,
        )
    pub_dt = _parse_published_at(published_at)
    valid_qids = _validate_workspace_questions(db, ws.id, question_ids)

    linked_asset: GeneratedAsset | None = None
    if asset_id:
        linked_asset = db.scalar(
            select(GeneratedAsset).where(
                GeneratedAsset.id == asset_id,
                GeneratedAsset.workspace_id == ws.id,
            )
        )
        if linked_asset is None:
            raise AppError(
                code=ErrorCode.RESOURCE_NOT_FOUND,
                message=f"当前工作区中不存在交付资产 '{asset_id}'",
                http_status=404,
            )
        report = linked_asset.compliance_report or {}
        if (
            linked_asset.has_unconfirmed_placeholder
            or not bool(report.get("passed", False))
            or linked_asset.status not in {AssetStatus.READY, AssetStatus.PUBLISHED}
        ):
            reasons = report.get("blocked_reasons") or ["资产尚未通过合规闸门或含 [待确认] 未核验占位符"]
            raise AppError(
                code=ErrorCode.COMPLIANCE_BLOCKED,
                message=f"合规闸门硬拦截：资产未通过安检，禁止登记发布（原因：{'；'.join(reasons)}）",
                http_status=400,
                data={"blocked_reasons": reasons},
            )

    log = ActionLog(
        workspace_id=ws.id,
        action_type=clean_type,
        published_url=clean_url,
        platform=clean_platform,
        published_at=pub_dt,
        question_ids=valid_qids,
        asset_id=linked_asset.id if linked_asset else None,
        index_submitted=bool(index_submitted),
    )
    db.add(log)
    if linked_asset is not None and linked_asset.status == AssetStatus.READY:
        linked_asset.status = AssetStatus.PUBLISHED

    db.commit()
    db.refresh(log)

    # 登记完成后立即复用 url_matcher 扫描工作区引用命中
    sync_workspace_citation_action_matches(db, ws.id)

    listed = list_workspace_action_logs(db, ws.id)
    created_item = next((item for item in listed["action_logs"] if item["id"] == log.id), None)
    return {
        "action_log": created_item,
        "asset_status": linked_asset.status.value if linked_asset else None,
        "hit_summary": listed["hit_summary"],
    }


def update_action_log(
    db: Session,
    workspace_id: str,
    action_log_id: str,
    *,
    action_type: str | None = None,
    published_url: str | None = None,
    platform: str | None = None,
    published_at: datetime | str | None = None,
    question_ids: list[str] | None = None,
    index_submitted: bool | None = None,
) -> dict[str, Any]:
    """更新执行台账（索引状态、URL、平台、日期或关联问题）；URL 变化时自动重扫引用命中。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    log = db.scalar(
        select(ActionLog).where(
            ActionLog.id == action_log_id,
            ActionLog.workspace_id == ws.id,
        )
    )
    if log is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在执行台账 '{action_log_id}'",
            http_status=404,
        )

    url_changed = False
    if action_type is not None:
        log.action_type = _validate_action_type(action_type)
    if published_url is not None:
        new_url = _validate_published_url(published_url)
        if new_url != log.published_url:
            log.published_url = new_url
            url_changed = True
    if platform is not None:
        clean_platform = platform.strip()
        if not clean_platform:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="发布平台名称不能为空",
                http_status=400,
            )
        log.platform = clean_platform
    if published_at is not None:
        log.published_at = _parse_published_at(published_at)
    if question_ids is not None:
        log.question_ids = _validate_workspace_questions(db, ws.id, question_ids)
    if index_submitted is not None:
        log.index_submitted = bool(index_submitted)

    db.commit()
    db.refresh(log)

    if url_changed:
        sync_workspace_citation_action_matches(db, ws.id)

    listed = list_workspace_action_logs(db, ws.id)
    updated_item = next((item for item in listed["action_logs"] if item["id"] == log.id), None)
    return {
        "action_log": updated_item,
        "hit_summary": listed["hit_summary"],
    }


def delete_action_log(
    db: Session,
    workspace_id: str,
    action_log_id: str,
) -> dict[str, Any]:
    """删除误录的执行台账，并清理其关联 citations 的命中归因。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    log = db.scalar(
        select(ActionLog).where(
            ActionLog.id == action_log_id,
            ActionLog.workspace_id == ws.id,
        )
    )
    if log is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在执行台账 '{action_log_id}'",
            http_status=404,
        )

    # 先解除 citations 引用归因，再删除台账
    cites = list(
        db.scalars(
            select(Citation).where(
                Citation.workspace_id == ws.id,
                Citation.matched_action_log_id == log.id,
            )
        ).all()
    )
    for cite in cites:
        cite.matched_action_log_id = None

    db.delete(log)
    db.commit()

    sync_workspace_citation_action_matches(db, ws.id)
    return {
        "deleted_id": action_log_id,
        "workspace_id": ws.id,
    }
