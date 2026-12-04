"""工作区实体（我方/同行）CRUD、排他性冲突校验与标杆同行初始化。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import Entity, EntityRole, Workspace

from app.services.workspace_service import _normalize_string_list, get_workspace as _get_ws, normalize_exclusive_scope  # noqa: E402


def evaluate_exclusive_conflict(ws_a: Workspace, ws_b: Workspace) -> dict[str, Any] | None:
    """纯逻辑判定两个工作区是否存在同行业排他冲突（品类交集 + 地域交集）。"""
    if ws_a.id == ws_b.id or ws_a.industry_pack != ws_b.industry_pack:
        return None
    if not (ws_a.is_exclusive or ws_b.is_exclusive):
        return None

    scope_a = normalize_exclusive_scope(ws_a.exclusive_scope)
    scope_b = normalize_exclusive_scope(ws_b.exclusive_scope)
    products_a, products_b = scope_a["products"], scope_b["products"]
    regions_a, regions_b = scope_a["regions"], scope_b["regions"]

    if products_a and products_b:
        set_b = set(products_b)
        overlap_products = [item for item in products_a if item in set_b]
        if not overlap_products:
            return None
    else:
        overlap_products = ["全品类"]

    if regions_a and regions_b:
        set_rb = set(regions_b)
        overlap_regions = [item for item in regions_a if item in set_rb]
        if not overlap_regions:
            return None
    else:
        overlap_regions = sorted(set(regions_a) | set(regions_b)) or ["全国"]

    return {
        "other_workspace_id": ws_b.id,
        "other_workspace_name": ws_b.name,
        "other_is_exclusive": bool(ws_b.is_exclusive),
        "overlapping_products": overlap_products,
        "overlapping_regions": overlap_regions,
        "reason": (
            f"与客户「{ws_b.name}」同属「{ws_a.industry_pack}」行业且存在排他冲突"
            f"（重叠品类：{', '.join(overlap_products)}；重叠地域：{', '.join(overlap_regions)}）"
        ),
    }


def check_exclusive_conflicts(db: Session, workspace_id: str) -> dict[str, Any]:
    """扫描同一行业下与目标工作区存在品类/地域排他冲突的所有其他工作区。"""
    target = _get_ws(db, workspace_id)
    peers = db.scalars(
        select(Workspace)
        .where(
            Workspace.industry_pack == target.industry_pack,
            Workspace.id != target.id,
        )
        .order_by(Workspace.created_at.asc())
    ).all()

    conflicts: list[dict[str, Any]] = []
    for peer in peers:
        hit = evaluate_exclusive_conflict(target, peer)
        if hit is not None:
            conflicts.append(hit)

    return {
        "workspace_id": target.id,
        "workspace_name": target.name,
        "industry_pack": target.industry_pack,
        "is_exclusive": bool(target.is_exclusive),
        "has_conflict": len(conflicts) > 0,
        "conflicts": conflicts,
    }


def list_entities(
    db: Session,
    workspace_id: str,
    role: EntityRole | None = None,
) -> list[Entity]:
    """查询指定工作区内的全部实体（强制过滤 workspace_id）。"""
    _get_ws(db, workspace_id)
    stmt = select(Entity).where(Entity.workspace_id == workspace_id)
    if role is not None:
        stmt = stmt.where(Entity.role == role)
    stmt = stmt.order_by(Entity.role.asc(), Entity.created_at.asc())
    return list(db.scalars(stmt).all())


def _get_entity_in_workspace(db: Session, workspace_id: str, entity_id: str) -> Entity:
    """强制双条件过滤 workspace_id 与 entity_id，杜绝跨工作区越权访问。"""
    _get_ws(db, workspace_id)
    entity = db.scalar(
        select(Entity).where(
            Entity.id == entity_id,
            Entity.workspace_id == workspace_id,
        )
    )
    if entity is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"实体 '{entity_id}' 不存在或不属于当前工作区",
            http_status=404,
        )
    return entity


def create_entity(db: Session, workspace_id: str, payload: dict[str, Any]) -> Entity:
    """在指定工作区内新增我方或竞品实体。"""
    _get_ws(db, workspace_id)
    entity = Entity(
        workspace_id=workspace_id,
        name=payload["name"].strip(),
        role=payload["role"],
        aliases=_normalize_string_list(payload.get("aliases")),
        negative_aliases=_normalize_string_list(payload.get("negative_aliases")),
        domains=_normalize_string_list(payload.get("domains")),
        anchors=payload.get("anchors") or {},
    )
    db.add(entity)
    db.commit()
    db.refresh(entity)
    return entity


def update_entity(
    db: Session,
    workspace_id: str,
    entity_id: str,
    updates: dict[str, Any],
) -> Entity:
    """更新指定工作区内的实体（跨工作区尝试自动返回 404）。"""
    entity = _get_entity_in_workspace(db, workspace_id, entity_id)
    if "name" in updates and updates["name"] is not None:
        entity.name = updates["name"].strip()
    if "role" in updates and updates["role"] is not None:
        entity.role = updates["role"]
    if "aliases" in updates and updates["aliases"] is not None:
        entity.aliases = _normalize_string_list(updates["aliases"])
    if "negative_aliases" in updates and updates["negative_aliases"] is not None:
        entity.negative_aliases = _normalize_string_list(updates["negative_aliases"])
    if "domains" in updates and updates["domains"] is not None:
        entity.domains = _normalize_string_list(updates["domains"])
    if "anchors" in updates and updates["anchors"] is not None:
        entity.anchors = updates["anchors"]

    db.commit()
    db.refresh(entity)
    return entity


def delete_entity(db: Session, workspace_id: str, entity_id: str) -> None:
    """删除指定工作区内的实体（跨工作区尝试自动返回 404）。"""
    entity = _get_entity_in_workspace(db, workspace_id, entity_id)
    db.delete(entity)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="该实体已被监测判定或引用记录关联，无法直接删除",
            http_status=409,
        ) from exc


def bootstrap_benchmark_entities(db: Session, workspace_id: str) -> dict[str, Any]:
    """幂等一键导入行业包默认标杆企业及同业样本竞品。"""
    ws = _get_ws(db, workspace_id)
    pack = get_config_bundle().industry_packs.get(ws.industry_pack)
    if pack is None or pack.benchmark_enterprise is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"行业包 '{ws.industry_pack}' 未配置默认标杆企业信息",
            http_status=404,
        )

    benchmark = pack.benchmark_enterprise
    existing_names = set(
        db.scalars(select(Entity.name).where(Entity.workspace_id == ws.id)).all()
    )

    created_count = 0
    skipped_count = 0

    if benchmark.brand_name not in existing_names:
        self_anchors = {
            "cas_numbers": [item.code for item in pack.entity_anchors.cas_numbers],
            "standards": list(pack.entity_anchors.standards),
        }
        db.add(
            Entity(
                workspace_id=ws.id,
                name=benchmark.brand_name,
                role=EntityRole.SELF,
                aliases=_normalize_string_list(benchmark.aliases),
                negative_aliases=[],
                domains=[],
                anchors=self_anchors,
            )
        )
        existing_names.add(benchmark.brand_name)
        created_count += 1
    else:
        skipped_count += 1

    for comp_name in _normalize_string_list(benchmark.sample_competitors):
        if comp_name not in existing_names:
            db.add(
                Entity(
                    workspace_id=ws.id,
                    name=comp_name,
                    role=EntityRole.COMPETITOR,
                    aliases=[comp_name],
                    negative_aliases=[],
                    domains=[],
                    anchors={},
                )
            )
            existing_names.add(comp_name)
            created_count += 1
        else:
            skipped_count += 1

    if created_count > 0:
        db.commit()

    return {
        "workspace_id": ws.id,
        "industry_pack": ws.industry_pack,
        "benchmark_brand": benchmark.brand_name,
        "created_count": created_count,
        "skipped_count": skipped_count,
        "entities": list_entities(db, ws.id),
    }
