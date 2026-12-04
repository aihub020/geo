"""执行台账校验、3/14/30 天收录三阶段进度计算与序列化辅助（从 action_service.py 拆分）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle, load_yaml_dict, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import ActionLog, AssetStatus, GeneratedAsset, Question
from app.services import asset_service, run_service, workspace_service


def parse_published_at(raw: datetime | str | None) -> datetime:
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


def validate_published_url(raw_url: str | None, *, allow_empty: bool = False) -> str:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="请填写以 http:// 或 https:// 开头的真实发布 URL",
            http_status=400,
        )
    if not cleaned.lower().startswith(("http://", "https://")):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="请填写以 http:// 或 https:// 开头的真实发布 URL",
            http_status=400,
        )
    return cleaned


def validate_action_type(action_type: str) -> str:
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


def validate_workspace_questions(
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


def compute_indexing_stages(
    *,
    is_published: bool,
    published_at: datetime | None,
    index_submitted: bool,
    hit_info: dict[str, Any],
) -> dict[str, Any]:
    """计算「第 3 天网页收录 -> 第 14 天 AI 检索可见 -> 第 30 天正式回答引用」三阶段进度灯。"""
    if not is_published or published_at is None:
        return {
            "days_since_publish": 0,
            "day3_web_index": {"status": "pending", "label": "待发布后启动"},
            "day14_ai_visible": {"status": "pending", "label": "待发布后追踪"},
            "day30_citation_drop_check": {"status": "pending", "label": "待发布后追踪"},
        }

    pub_utc = (
        published_at.replace(tzinfo=timezone.utc)
        if published_at.tzinfo is None
        else published_at.astimezone(timezone.utc)
    )
    days = max(0, (datetime.now(timezone.utc) - pub_utc).days)
    is_hit = bool(hit_info.get("is_hit"))
    hit_count = int(hit_info.get("post_publish_hit_count") or 0)

    if index_submitted or is_hit:
        day3 = {"status": "done", "label": "已提交/收录"}
    elif days >= 3:
        day3 = {"status": "due", "label": f"已满{days}天待核验"}
    else:
        day3 = {"status": "waiting", "label": f"第 {days}/3 天观察"}

    if is_hit:
        day14 = {"status": "done", "label": "AI 已检索可见"}
    elif days >= 14:
        day14 = {"status": "due", "label": f"已满{days}天待实测"}
    else:
        day14 = {"status": "waiting", "label": f"第 {days}/14 天窗口"}

    if is_hit:
        day30 = {"status": "done", "label": f"已正式引用 {hit_count} 次"}
    elif days >= 30:
        day30 = {"status": "alert", "label": "满30天未引用/掉榜预警"}
    else:
        day30 = {"status": "waiting", "label": f"第 {days}/30 天追踪"}

    return {
        "days_since_publish": days,
        "day3_web_index": day3,
        "day14_ai_visible": day14,
        "day30_citation_drop_check": day30,
    }


def serialize_action_log(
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
    clean_url = (log.published_url or "").strip()
    is_published = bool(clean_url)
    stages = compute_indexing_stages(
        is_published=is_published,
        published_at=log.published_at,
        index_submitted=bool(log.index_submitted),
        hit_info=hit,
    )
    return {
        "id": log.id,
        "workspace_id": log.workspace_id,
        "status": "published" if is_published else "pending",
        "action_type": log.action_type,
        "action_type_label": action_type_labels.get(log.action_type, log.action_type),
        "published_url": clean_url,
        "normalized_url": run_service.normalize_citation_url(clean_url, url_rules) if clean_url else "",
        "platform": log.platform,
        "published_at": log.published_at.isoformat() if log.published_at else None,
        "question_ids": list(log.question_ids or []),
        "questions": q_items,
        "asset_id": log.asset_id,
        "asset_title": asset_title,
        "asset_type": asset_type,
        "index_submitted": bool(log.index_submitted),
        "citation_hit": hit,
        "indexing_stages": stages,
        "created_at": log.created_at.isoformat() if log.created_at else None,
        "updated_at": log.updated_at.isoformat() if log.updated_at else None,
    }


def get_action_ledger_meta(db: Session, workspace_id: str) -> dict[str, Any]:
    """获取执行台账工作台所需的配置字典、行业包发布平台清单、索引平台与待发布合规资产队列。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    platforms: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for p in bundle.settings.action_ledger.default_platforms:
        domain = p.domain
        url = (
            bundle.settings.directory.base_url
            if p.category == "L1"
            else (f"https://{domain}" if domain else "")
        )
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

    ready_assets_data = asset_service.list_workspace_assets(db, ws.id, status=AssetStatus.READY.value)
    published_assets_data = asset_service.list_workspace_assets(db, ws.id, status=AssetStatus.PUBLISHED.value)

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
