"""工作区、行业包、追踪实体与排他冲突检测业务逻辑（强制多租户隔离）。"""

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import Entity, EntityRole, Workspace, WorkspaceTier
from app.metrics.oa_dashboard import normalize_enabled_channels


def _normalize_string_list(values: list[str] | None) -> list[str]:
    """去除首尾空白、过滤空串并保序去重。"""
    if not values:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        cleaned = str(raw).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def normalize_exclusive_scope(raw_scope: dict[str, Any] | None) -> dict[str, list[str]]:
    """规范化排他范围字段结构为 {products: [...], regions: [...]}。"""
    scope = raw_scope or {}
    return {
        "products": _normalize_string_list(scope.get("products")),
        "regions": _normalize_string_list(scope.get("regions")),
    }


def list_industry_packs() -> list[dict[str, Any]]:
    """返回所有已校验加载的行业包配置详情。"""
    bundle = get_config_bundle()
    return [pack.model_dump() for pack in bundle.industry_packs.values()]


def get_industry_pack(pack_id: str) -> dict[str, Any]:
    """获取指定行业包配置，不存在时抛出 404 业务异常。"""
    bundle = get_config_bundle()
    pack = bundle.industry_packs.get(pack_id)
    if pack is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"行业包 '{pack_id}' 不存在",
            http_status=404,
        )
    return pack.model_dump()


def _ensure_valid_industry_pack(pack_id: str) -> None:
    bundle = get_config_bundle()
    if pack_id not in bundle.industry_packs:
        available = ", ".join(sorted(bundle.industry_packs.keys()))
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"未知行业包 '{pack_id}'，当前已配置行业包：{available}",
            http_status=400,
        )


def list_workspaces(db: Session) -> list[Workspace]:
    """按创建时间倒序查询所有工作区。"""
    stmt = select(Workspace).order_by(Workspace.created_at.desc(), Workspace.name.asc())
    return list(db.scalars(stmt).all())


def get_workspace(db: Session, workspace_id: str) -> Workspace:
    """按主键查询工作区，不存在时抛出 404。"""
    ws = db.get(Workspace, workspace_id)
    if ws is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"工作区 '{workspace_id}' 不存在",
            http_status=404,
        )
    return ws


def create_workspace(db: Session, payload: dict[str, Any]) -> Workspace:
    """创建新客户工作区（未指定月预算时从 settings.yaml 读取默认值）。"""
    _ensure_valid_industry_pack(payload["industry_pack"])
    default_budget = Decimal(str(get_config_bundle().settings.budget.monthly_default_cny))
    budget_value = payload.get("monthly_budget_cny")
    resolved_budget = Decimal(str(budget_value)) if budget_value is not None else default_budget

    ws = Workspace(
        name=payload["name"].strip(),
        industry_pack=payload["industry_pack"],
        tier=payload.get("tier", WorkspaceTier.AUDIT),
        is_exclusive=bool(payload.get("is_exclusive", False)),
        exclusive_scope=normalize_exclusive_scope(payload.get("exclusive_scope")),
        monthly_budget_cny=resolved_budget,
        contact_hook=payload.get("contact_hook") or {},
        whitelabel_config=payload.get("whitelabel_config") or {},
    )
    db.add(ws)
    db.commit()
    db.refresh(ws)
    return ws


def update_workspace(db: Session, workspace_id: str, updates: dict[str, Any]) -> Workspace:
    """更新客户工作区配置（含排他范围与联系钩子）。"""
    ws = get_workspace(db, workspace_id)
    if "industry_pack" in updates and updates["industry_pack"] is not None:
        _ensure_valid_industry_pack(updates["industry_pack"])
        ws.industry_pack = updates["industry_pack"]
    if "name" in updates and updates["name"] is not None:
        ws.name = updates["name"].strip()
    if "tier" in updates and updates["tier"] is not None:
        ws.tier = updates["tier"]
    if "is_exclusive" in updates and updates["is_exclusive"] is not None:
        ws.is_exclusive = bool(updates["is_exclusive"])
    if "exclusive_scope" in updates and updates["exclusive_scope"] is not None:
        ws.exclusive_scope = normalize_exclusive_scope(updates["exclusive_scope"])
    if "monthly_budget_cny" in updates and updates["monthly_budget_cny"] is not None:
        ws.monthly_budget_cny = Decimal(str(updates["monthly_budget_cny"]))
    if "contact_hook" in updates and updates["contact_hook"] is not None:
        ws.contact_hook = updates["contact_hook"]
    if "whitelabel_config" in updates and updates["whitelabel_config"] is not None:
        ws.whitelabel_config = updates["whitelabel_config"]

    db.commit()
    db.refresh(ws)
    return ws


from app.services.workspace_cleanup_service import (
    batch_delete_workspaces,
    cleanup_dirty_workspace_data,
    delete_workspace,
)



def get_workspace_enabled_channels(ws: Workspace) -> list[str]:
    """读取工作区在 whitelabel_config 中配置的弹性启用渠道列表。"""
    cfg = ws.whitelabel_config or {}
    return normalize_enabled_channels(cfg.get("enabled_channels"))


def update_workspace_channels(
    db: Session,
    workspace_id: str,
    enabled_channels: list[str],
) -> Workspace:
    """更新工作区弹性渠道开关（存储于 whitelabel_config，严守 21 表封顶）。"""
    ws = get_workspace(db, workspace_id)
    normalized = normalize_enabled_channels(enabled_channels)
    cfg = dict(ws.whitelabel_config or {})
    cfg["enabled_channels"] = normalized
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return ws


# ==============================================================================
# v4.1 后台审核发布闸门 / 企业业务边界与人工纠偏记忆 / 同行关键页监控
# （全部持久化在 Workspace.whitelabel_config JSON 中，严守 21 表封顶与租户隔离）
# ==============================================================================


def get_publish_gate(ws: Workspace) -> dict[str, Any]:
    """获取当前工作区的「草稿态 -> 审核发布到客户前台」闸门状态。"""
    cfg = ws.whitelabel_config or {}
    raw = cfg.get("publish_gate")
    if isinstance(raw, dict):
        return {
            "published_to_client": bool(raw.get("published_to_client", False)),
            "published_at": raw.get("published_at"),
            "published_by": str(raw.get("published_by") or "顾问操盘手"),
            "audit_note": str(raw.get("audit_note") or ""),
        }
    return {
        "published_to_client": False,
        "published_at": None,
        "published_by": "顾问操盘手",
        "audit_note": "",
    }


def update_publish_gate(
    db: Session,
    workspace_id: str,
    *,
    published_to_client: bool,
    published_by: str = "顾问操盘手",
    audit_note: str = "",
) -> dict[str, Any]:
    """切换当前工作区的前台发布闸门（未发布时客户前台仅显示待审核占位）。"""
    from datetime import datetime, timezone

    ws = get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    gate = {
        "published_to_client": bool(published_to_client),
        "published_at": datetime.now(timezone.utc).isoformat() if published_to_client else None,
        "published_by": published_by.strip() or "顾问操盘手",
        "audit_note": audit_note.strip(),
    }
    cfg["publish_gate"] = gate
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return {"workspace_id": ws.id, **gate}


def list_correction_memories(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """列出当前工作区的「企业业务边界与人工纠偏记忆」。"""
    ws = get_workspace(db, workspace_id)
    cfg = ws.whitelabel_config or {}
    items = cfg.get("correction_memories")
    return list(items) if isinstance(items, list) else []


def add_correction_memory(
    db: Session,
    workspace_id: str,
    *,
    category: str,
    content: str,
    source: str = "人工维护",
) -> dict[str, Any]:
    """新增一条企业业务边界或人工纠偏记忆（自动注入后续分析与资产生成）。"""
    from datetime import datetime, timezone
    import uuid

    ws = get_workspace(db, workspace_id)
    cleaned = content.strip()
    if not cleaned:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="纠偏记忆内容不能为空",
            http_status=400,
        )
    cfg = dict(ws.whitelabel_config or {})
    memories = list(cfg.get("correction_memories") or [])
    item = {
        "id": str(uuid.uuid4()),
        "category": category.strip() or "boundary",
        "content": cleaned,
        "source": source.strip() or "人工维护",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    memories.insert(0, item)
    cfg["correction_memories"] = memories
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return item


def update_correction_memory(
    db: Session,
    workspace_id: str,
    memory_id: str,
    *,
    category: str | None = None,
    content: str | None = None,
) -> dict[str, Any]:
    """修改指定的业务边界/人工纠偏记忆。"""
    ws = get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    memories = list(cfg.get("correction_memories") or [])
    target: dict[str, Any] | None = None
    for item in memories:
        if isinstance(item, dict) and item.get("id") == memory_id:
            if category is not None and category.strip():
                item["category"] = category.strip()
            if content is not None and content.strip():
                item["content"] = content.strip()
            target = item
            break
    if target is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"纠偏记忆 '{memory_id}' 不存在",
            http_status=404,
        )
    cfg["correction_memories"] = memories
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return target


def delete_correction_memory(db: Session, workspace_id: str, memory_id: str) -> str:
    """删除指定的业务边界/人工纠偏记忆。"""
    ws = get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    memories = list(cfg.get("correction_memories") or [])
    next_list = [m for m in memories if not (isinstance(m, dict) and m.get("id") == memory_id)]
    if len(next_list) == len(memories):
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"纠偏记忆 '{memory_id}' 不存在",
            http_status=404,
        )
    cfg["correction_memories"] = next_list
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return memory_id



from app.services.workspace_entities import (  # noqa: E402
    _get_entity_in_workspace,
    bootstrap_benchmark_entities,
    check_exclusive_conflicts,
    create_entity,
    delete_entity,
    evaluate_exclusive_conflict,
    list_entities,
    update_entity,
)
from app.services.workspace_competitor_ops import (  # noqa: E402
    add_competitor_watch,
    delete_competitor_watch,
    get_competitor_matrix,
    list_competitor_watches,
    sync_competitor_watches,
)
from app.services.workspace_competitor_dims import (  # noqa: E402
    get_question_competitor_comparison,
    update_competitor_dimensions,
    update_entity_matrix_values,
)
