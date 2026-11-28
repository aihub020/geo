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


def delete_workspace(db: Session, workspace_id: str) -> None:
    """删除客户工作区（若仍有关联子表数据则由外键拦截并返回明确提示）。"""
    ws = get_workspace(db, workspace_id)
    db.delete(ws)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="该工作区下仍有关联实体或业务数据，请先清理后再删除工作区",
            http_status=409,
        ) from exc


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
    target = get_workspace(db, workspace_id)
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
    get_workspace(db, workspace_id)
    stmt = select(Entity).where(Entity.workspace_id == workspace_id)
    if role is not None:
        stmt = stmt.where(Entity.role == role)
    stmt = stmt.order_by(Entity.role.asc(), Entity.created_at.asc())
    return list(db.scalars(stmt).all())


def _get_entity_in_workspace(db: Session, workspace_id: str, entity_id: str) -> Entity:
    """强制双条件过滤 workspace_id 与 entity_id，杜绝跨工作区越权访问。"""
    get_workspace(db, workspace_id)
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
    get_workspace(db, workspace_id)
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
    """幂等一键导入行业包默认标杆企业（硅藻土为「森大硅藻土」）及同业样本竞品。"""
    ws = get_workspace(db, workspace_id)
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


def list_competitor_watches(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """列出当前工作区配置的同行关键页监控清单（对接 changedetection.io）。"""
    ws = get_workspace(db, workspace_id)
    cfg = ws.whitelabel_config or {}
    items = cfg.get("competitor_watches")
    return list(items) if isinstance(items, list) else []


def add_competitor_watch(
    db: Session,
    workspace_id: str,
    *,
    entity_name: str,
    url: str,
    note: str = "",
) -> dict[str, Any]:
    """新增一条同行关键页监控 URL。"""
    from datetime import datetime, timezone
    import uuid

    ws = get_workspace(db, workspace_id)
    clean_url = url.strip()
    if not clean_url.startswith(("http://", "https://")):
        clean_url = f"https://{clean_url}"
    cfg = dict(ws.whitelabel_config or {})
    watches = list(cfg.get("competitor_watches") or [])
    entry = {
        "id": str(uuid.uuid4()),
        "entity_name": entity_name.strip() or "未命名同行",
        "url": clean_url,
        "note": note.strip(),
        "watch_uuid": None,
        "status": "pending",
        "last_checked_at": None,
        "last_diff": None,
        "diff_summary": "待首次同步 changedetection.io 变更记录",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    watches.insert(0, entry)
    cfg["competitor_watches"] = watches
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return entry


def delete_competitor_watch(db: Session, workspace_id: str, watch_id: str) -> str:
    """删除同行关键页监控条目。"""
    ws = get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    watches = list(cfg.get("competitor_watches") or [])
    next_list = [w for w in watches if not (isinstance(w, dict) and w.get("id") == watch_id)]
    if len(next_list) == len(watches):
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"监控条目 '{watch_id}' 不存在",
            http_status=404,
        )
    cfg["competitor_watches"] = next_list
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return watch_id


def sync_competitor_watches(
    db: Session,
    workspace_id: str,
    *,
    mode: str = "live",
) -> dict[str, Any]:
    """同步 changedetection.io 同行页面变动 Diff（严禁编造假网址或默认 mock 假变动）。"""
    from datetime import datetime, timezone
    import httpx

    ws = get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    cfg = dict(ws.whitelabel_config or {})
    watches = list(cfg.get("competitor_watches") or [])

    # 若尚未配置监控 URL，仅从有真实域名的竞品实体自动生成监控项（绝不编造假网址）
    if not watches:
        comp_entities = list_entities(db, workspace_id, role=EntityRole.COMPETITOR)
        for ce in comp_entities[:5]:
            domain = str((ce.domains or [""])[0] or "").strip()
            if not domain or "example-competitor.local" in domain:
                continue
            target_url = domain if domain.startswith(("http://", "https://")) else f"https://{domain}"
            watches.append(
                {
                    "id": ce.id,
                    "entity_name": ce.name,
                    "url": target_url,
                    "note": "自动关联同行真实官网",
                    "watch_uuid": None,
                    "status": "pending",
                    "last_checked_at": None,
                    "last_diff": None,
                    "diff_summary": "",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            )

    # 清理历史遗留的任何离线假监控网址
    watches = [w for w in watches if "example-competitor.local" not in str(w.get("url") or "")]

    now_iso = datetime.now(timezone.utc).isoformat()
    synced_count = 0
    changed_count = 0
    live_error: str | None = None
    live_watches_map: dict[str, Any] = {}

    base_url = (
        bundle.env.changedetection_base_url or bundle.settings.signals.changedetection.base_url
    ).rstrip("/")
    headers: dict[str, str] = {}
    if bundle.env.changedetection_api_key:
        headers["x-api-key"] = bundle.env.changedetection_api_key
    try:
        with httpx.Client(timeout=float(bundle.settings.signals.http_timeout_s)) as client:
            resp = client.get(f"{base_url}/api/v1/watch", headers=headers)
            resp.raise_for_status()
            raw_map = resp.json()
            if isinstance(raw_map, dict):
                live_watches_map = raw_map
    except Exception as exc:
        live_error = f"changedetection.io ({base_url}) 暂不可达：{exc}"

    for w in watches:
        w_url = str(w.get("url") or "").strip().lower()
        matched_uid = None
        matched_info: dict[str, Any] | None = None
        for uid, info in live_watches_map.items():
            if isinstance(info, dict) and str(info.get("url") or "").strip().lower().rstrip("/") == w_url.rstrip("/"):
                matched_uid = str(uid)
                matched_info = info
                break
        w["last_checked_at"] = now_iso
        if matched_info is not None:
            w["watch_uuid"] = matched_uid
            last_changed = int(matched_info.get("last_changed") or 0)
            w["status"] = "changed" if last_changed > 0 else "unchanged"
            w["diff_summary"] = (
                f"changedetection.io 监测到页面最近变更时间戳 {last_changed}"
                if last_changed > 0
                else "近周期页面无内容变动"
            )
            w["last_diff"] = {
                "before": "上一快照版本",
                "after": f"最新快照（监控 ID: {matched_uid}）",
                "added_lines": [f"+ 页面于时间戳 {last_changed} 发生内容变更"] if last_changed > 0 else [],
                "removed_lines": [],
                "source": "changedetection.io (真实容器)",
            }
            synced_count += 1
            if last_changed > 0:
                changed_count += 1
        else:
            w["status"] = "offline" if live_error else "untracked_in_service"
            w["diff_summary"] = live_error or "changedetection.io 容器中尚未添加该 URL 监控任务"

    cfg["competitor_watches"] = watches
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return {
        "workspace_id": ws.id,
        "mode": "live",
        "synced_count": synced_count,
        "changed_count": changed_count,
        "live_error": live_error,
        "items": watches,
    }


def _get_default_competitor_dimensions(industry_pack: str) -> list[dict[str, str]]:
    """从配置包读取默认同行对比维度列表（严禁硬编码）。"""
    bundle = get_config_bundle()
    pack = bundle.industry_packs.get(industry_pack) or bundle.industry_packs.get("general_b2b")
    if pack and pack.default_competitor_dimensions:
        return [{"key": d.key, "label": d.label} for d in pack.default_competitor_dimensions]
    general = bundle.industry_packs.get("general_b2b")
    if general and general.default_competitor_dimensions:
        return [{"key": d.key, "label": d.label} for d in general.default_competitor_dimensions]
    return [
        {"key": "biz_type", "label": "厂家性质(源头/贸易)"},
        {"key": "core_spec", "label": "核心技术参数公开度"},
        {"key": "certs", "label": "权威认证与检测报告"},
        {"key": "delivery", "label": "现货仓储与交期承诺"},
        {"key": "sample_policy", "label": "免费寄样/小试服务"},
    ]


def get_competitor_matrix(db: Session, workspace_id: str) -> dict[str, Any]:
    """获取当前企业千企千面可编辑《同行综合实力对比表》（严守 21 表上限，零新增表）。"""
    from app.db.models import AnswerMention, PresenceAudit

    ws = get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    dimensions = cfg.get("competitor_dimensions")
    if not isinstance(dimensions, list) or not dimensions:
        dimensions = _get_default_competitor_dimensions(ws.industry_pack)

    entities = list_entities(db, workspace_id)
    # 统计每个实体在 AI 回答中的真实推荐次数
    mention_rows = list(
        db.scalars(
            select(AnswerMention).where(AnswerMention.workspace_id == workspace_id)
        ).all()
    )
    ai_rec_counts: dict[str, int] = {}
    for m in mention_rows:
        if m.recommended:
            ai_rec_counts[m.entity_id] = ai_rec_counts.get(m.entity_id, 0) + 1

    # 统计全网平台覆盖数
    audits = list(
        db.scalars(
            select(PresenceAudit).where(PresenceAudit.workspace_id == workspace_id)
        ).all()
    )
    self_platform_covered = sum(1 for a in audits if (a.score or 0) >= 50)

    rows: list[dict[str, Any]] = []
    for ent in entities:
        anchors = dict(ent.anchors or {})
        dim_vals = dict(anchors.get("dimension_values") or {})
        crawl_summary = dict(anchors.get("crawl_summary") or {})
        rows.append(
            {
                "entity_id": ent.id,
                "name": ent.name,
                "role": ent.role.value,
                "domains": list(ent.domains or []),
                "objective_metrics": {
                    "covered_platforms": self_platform_covered if ent.role == EntityRole.SELF else int(anchors.get("covered_platforms") or 0),
                    "search_top_hits": int(anchors.get("search_top_hits") or 0),
                    "ai_recommended_count": ai_rec_counts.get(ent.id, 0),
                },
                "dimension_values": {d["key"]: str(dim_vals.get(d["key"]) or "") for d in dimensions},
                "crawl_summary": crawl_summary,
            }
        )

    # 我方排第一，其余同行按 AI 推荐次数与搜索命中降序
    rows.sort(
        key=lambda r: (
            0 if r["role"] == EntityRole.SELF.value else 1,
            -r["objective_metrics"]["ai_recommended_count"],
            -r["objective_metrics"]["search_top_hits"],
        )
    )
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "dimensions": dimensions,
        "rows": rows,
    }


def update_competitor_dimensions(
    db: Session,
    workspace_id: str,
    dimensions: list[dict[str, str]],
) -> dict[str, Any]:
    """自由增、删、改、排序指定企业的同行对比维度列（持久化至 whitelabel_config）。"""
    ws = get_workspace(db, workspace_id)
    cleaned: list[dict[str, str]] = []
    seen_keys: set[str] = set()
    for idx, d in enumerate(dimensions):
        label = str(d.get("label") or "").strip()
        if not label:
            continue
        key = str(d.get("key") or f"dim_{idx + 1}").strip()
        if not key or key in seen_keys:
            key = f"dim_{idx + 1}"
        seen_keys.add(key)
        cleaned.append({"key": key, "label": label})

    if not cleaned:
        raise AppError(ErrorCode.BAD_REQUEST, "至少保留 1 个同行对比指标列")

    cfg = dict(ws.whitelabel_config or {})
    cfg["competitor_dimensions"] = cleaned
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return get_competitor_matrix(db, workspace_id)


def update_entity_matrix_values(
    db: Session,
    workspace_id: str,
    entity_id: str,
    *,
    dimension_values: dict[str, str] | None = None,
    auto_extract: bool = False,
    target_url: str | None = None,
    fetcher: Any = None,
) -> dict[str, Any]:
    """在线修订任意同行/我方在对比指标上的内容，或自动爬取同行网页按当前列定义抽取填充。"""
    import re
    from app.providers.crawl.website_auditor import extract_competitor_page_markdown

    ws = get_workspace(db, workspace_id)
    ent = db.scalar(
        select(Entity).where(Entity.workspace_id == workspace_id, Entity.id == entity_id)
    )
    if ent is None:
        raise AppError(ErrorCode.NOT_FOUND, f"未找到实体：{entity_id}")

    anchors = dict(ent.anchors or {})
    dim_vals = dict(anchors.get("dimension_values") or {})

    if dimension_values:
        for k, v in dimension_values.items():
            dim_vals[str(k).strip()] = str(v).strip()

    extracted_meta: dict[str, Any] | None = None
    if auto_extract:
        url = (target_url or (ent.domains[0] if ent.domains else "")).strip()
        if not url:
            raise AppError(ErrorCode.BAD_REQUEST, "该实体尚未配置官网/参考网址，请先填写网址后再自动提取")
        crawled = extract_competitor_page_markdown(url, fetcher=fetcher)
        md_text = str(crawled.get("markdown") or "")
        extracted_meta = {
            "url": crawled.get("url"),
            "title": crawled.get("title"),
            "word_count": crawled.get("word_count", 0),
            "engine": crawled.get("engine"),
        }
        # 基于抓取到的纯文本按常见维度关键词启发式抽取
        cfg = dict(ws.whitelabel_config or {})
        dims = cfg.get("competitor_dimensions") or _get_default_competitor_dimensions(ws.industry_pack)
        for d in dims:
            k = d["key"]
            if dimension_values and k in dimension_values:
                continue
            label = d["label"]
            if any(w in label for w in ("性质", "源头", "工厂", "贸易")):
                if any(w in md_text for w in ("源头工厂", "生产厂家", "自有工厂", "制造基地", "生产基地")):
                    dim_vals[k] = "宣称源头生产厂家"
                elif any(w in md_text for w in ("贸易", "代理", "经销")):
                    dim_vals[k] = "贸易/经销型"
                else:
                    dim_vals[k] = "网页未明确注明厂家性质"
            elif any(w in label for w in ("参数", "规格", "指标")):
                nums = re.findall(r"\d+(?:\.\d+)?\s*(?:mm|μm|um|℃|MPa|kg|t|目|%|rpm|kW|V|Hz)", md_text, re.I)
                dim_vals[k] = f"公开 {len(nums)} 处具体数值指标" if nums else "未见纯文字规格参数表"
            elif any(w in label for w in ("认证", "资质", "检测", "专利")):
                certs = re.findall(r"(?:ISO\s*\d+|CE|RoHS|UL|SC|高新技术企业|专精特新|专利)", md_text, re.I)
                uniq = list(dict.fromkeys(certs))[:4]
                dim_vals[k] = "、".join(uniq) if uniq else "未检出明确认证标识"
            elif any(w in label for w in ("现货", "交期", "仓储", "发货")):
                m = re.search(r"([^。；;\n]{0,16}(?:现货|发货|交期|仓库)[^。；;\n]{0,18})", md_text)
                dim_vals[k] = m.group(1).strip() if m else "未写明现货/交期承诺"
            elif any(w in label for w in ("寄样", "小试", "样品", "售后", "质保")):
                m = re.search(r"([^。；;\n]{0,16}(?:寄样|样品|小试|质保|售后)[^。；;\n]{0,18})", md_text)
                dim_vals[k] = m.group(1).strip() if m else "未写明寄样/质保政策"
            else:
                dim_vals.setdefault(k, f"已抓取 {crawled.get('word_count', 0)} 字待人工核对")
        anchors["crawl_summary"] = extracted_meta

    anchors["dimension_values"] = dim_vals
    ent.anchors = anchors
    db.commit()
    db.refresh(ent)
    return {
        "entity_id": ent.id,
        "name": ent.name,
        "dimension_values": dim_vals,
        "extracted_meta": extracted_meta,
    }


def cleanup_dirty_workspace_data(db: Session) -> dict[str, Any]:
    """幂等清洗测试垃圾工作区、重复分身、自嗨/字典垃圾采购词及残缺/黄页假同行（阶段一 1.3）。"""
    from sqlalchemy import delete, func
    from app.db.models import (
        AnswerRecord,
        Base,
        Entity,
        Question,
    )

    dirty_names = {"模拟公司", "测试智能分选设备厂", "V6测试精密过滤厂", "森大硅藻 土"}
    primary_senda_id = "1c0f0d08-668a-4edd-9b6c-68202b7d9a00"

    all_ws = list(db.scalars(select(Workspace)).all())
    ws_to_delete: list[str] = []
    senda_candidates: list[Workspace] = []

    for w in all_ws:
        if w.name in dirty_names:
            ws_to_delete.append(w.id)
        elif w.name.strip() == "森大硅藻土":
            senda_candidates.append(w)

    # 合并「森大硅藻土」分身：保留主工作区（优先 1c0f0d08...，否则按 answer_records 最多）
    kept_senda: Workspace | None = None
    if senda_candidates:
        senda_candidates.sort(
            key=lambda w: (
                1 if w.id == primary_senda_id else 0,
                int(db.scalar(select(func.count(AnswerRecord.id)).where(AnswerRecord.workspace_id == w.id)) or 0),
            ),
            reverse=True,
        )
        kept_senda = senda_candidates[0]
        for dup in senda_candidates[1:]:
            ws_to_delete.append(dup.id)

        hook = dict(kept_senda.contact_hook or {})
        if not str(hook.get("website") or "").strip():
            hook["website"] = "http://chinagzt.com"
            kept_senda.contact_hook = hook

    deleted_ws_count = 0
    if ws_to_delete:
        # 按表拓扑逆序使用 Core SQL 清理废弃测试/分身工作区的全部子表（避免孤儿行与外键冲突）
        conn = db.connection()
        for tbl in reversed(Base.metadata.sorted_tables):
            if tbl.name == "workspaces":
                continue
            if "workspace_id" in tbl.c:
                conn.execute(tbl.delete().where(tbl.c.workspace_id.in_(ws_to_delete)))
            elif "question_id" in tbl.c:
                q_sub = select(Question.id).where(Question.workspace_id.in_(ws_to_delete))
                conn.execute(tbl.delete().where(tbl.c.question_id.in_(q_sub)))
        res = conn.execute(Workspace.__table__.delete().where(Workspace.__table__.c.id.in_(ws_to_delete)))
        deleted_ws_count = int(res.rowcount or len(ws_to_delete))

    # 清理剩余工作区中的自嗨词与字典/游戏垃圾词（仅删除未被 answer_records 引用的词，保护不可变存证）
    garbage_q_patterns = ("怎么读", "拼音", "新华字典", "古诗词", "森空岛", "汉典", "的硅藻土")
    deleted_q_ids: list[str] = []
    remaining_ws = list(db.scalars(select(Workspace)).all())
    ws_name_map = {w.id: w.name.replace(" ", "") for w in remaining_ws}
    referenced_q_ids = set(db.scalars(select(AnswerRecord.question_id).distinct()).all())

    for q in db.scalars(select(Question)).all():
        txt = (q.text or "").strip()
        wname = ws_name_map.get(q.workspace_id, "")
        is_self_hype = bool(wname and wname in txt)
        is_garbage = any(p in txt for p in garbage_q_patterns)
        if (is_self_hype or is_garbage) and q.id not in referenced_q_ids:
            deleted_q_ids.append(q.id)

    deleted_q_count = 0
    if deleted_q_ids:
        res_q = db.execute(delete(Question).where(Question.id.in_(deleted_q_ids)))
        deleted_q_count = int(res_q.rowcount or len(deleted_q_ids))

    # 清理残缺假同行名与黄页混杂假域名
    bad_entity_names = {"材料有限公司", "硅藻土材料有限公司", "有限公司", "科技有限公司"}
    bad_domain_tokens = ("sogou.com/link", "steelcn.cn", "51sole.com", "007swz.com", "baidu.com/link")
    deleted_e_count = 0
    cleaned_domains_count = 0

    for ent in list(db.scalars(select(Entity)).all()):
        ename = (ent.name or "").strip()
        if ename in bad_entity_names or (ent.role == EntityRole.COMPETITOR and len(ename) < 3):
            db.delete(ent)
            deleted_e_count += 1
            continue
        if ent.domains:
            new_domains = [
                d for d in ent.domains if not any(tok in str(d).lower() for tok in bad_domain_tokens)
            ]
            if len(new_domains) != len(ent.domains):
                ent.domains = new_domains
                cleaned_domains_count += 1

    db.commit()
    return {
        "deleted_workspaces": deleted_ws_count,
        "deleted_questions": deleted_q_count,
        "deleted_entities": deleted_e_count,
        "cleaned_entity_domains": cleaned_domains_count,
        "kept_primary_workspace_id": kept_senda.id if kept_senda else None,
    }


def get_question_competitor_comparison(
    db: Session,
    workspace_id: str,
    question_id: str,
) -> dict[str, Any]:
    """按采购问题查询各 AI 通道的最新推荐对比：我方排名、被推荐同行、原话片段及引用网址（阶段三 3.4）。"""
    from app.db.models import (
        AnswerRecord,
        Channel,
        Citation,
        MonitoringRun,
        Question,
    )
    from app.judges.entity_judge import judge_entities_in_answer

    ws = get_workspace(db, workspace_id)
    question = db.scalar(
        select(Question).where(Question.workspace_id == workspace_id, Question.id == question_id)
    )
    if question is None:
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND, f"未找到采购问题：{question_id}", http_status=404)

    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == workspace_id)).all())
    self_ids = {e.id for e in entities if e.role == EntityRole.SELF}
    comp_ents = [e for e in entities if e.role == EntityRole.COMPETITOR]
    ent_dicts = [
        {
            "id": e.id,
            "name": e.name,
            "aliases": list(e.aliases or []),
            "negative_aliases": list(e.negative_aliases or []),
        }
        for e in entities
    ]

    rows = db.execute(
        select(AnswerRecord, MonitoringRun, Channel)
        .join(MonitoringRun, AnswerRecord.run_id == MonitoringRun.id)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .where(
            AnswerRecord.workspace_id == workspace_id,
            AnswerRecord.question_id == question_id,
            AnswerRecord.is_valid.is_(True),
        )
        .order_by(AnswerRecord.created_at.desc())
    ).all()

    latest_by_channel: dict[str, tuple[AnswerRecord, MonitoringRun, Channel]] = {}
    for ar, run, ch in rows:
        params = ch.params_json or {}
        ck = str(params.get("channel_key") or ch.provider)
        if ck not in latest_by_channel:
            latest_by_channel[ck] = (ar, run, ch)

    channel_results: list[dict[str, Any]] = []
    for ck, (ar, _run, ch) in latest_by_channel.items():
        params = ch.params_json or {}
        cname = str(params.get("name") or f"{ch.provider}/{ch.model_id}")
        answer_text = ar.answer_text or ""

        # 提取我方与同行推荐判定
        self_rank: int | None = None
        self_mentioned = False
        self_recommended = False
        if self_ids and ent_dicts:
            judgments = judge_entities_in_answer(answer_text, ent_dicts)
            for j in judgments:
                if j.entity_id in self_ids:
                    self_mentioned = self_mentioned or bool(j.is_mentioned)
                    self_recommended = self_recommended or bool(j.is_recommended)
                    if j.rank_position is not None and (self_rank is None or j.rank_position < self_rank):
                        self_rank = j.rank_position

        recommended_comps: list[str] = []
        for comp in comp_ents:
            terms = [comp.name, *(comp.aliases or [])]
            if any(t and t.lower() in answer_text.lower() for t in terms):
                recommended_comps.append(comp.name)

        cits = list(db.scalars(select(Citation).where(Citation.answer_record_id == ar.id)).all())
        cit_list = [
            {"domain": c.domain, "url": c.normalized_url or c.raw_url}
            for c in cits[:6]
        ]

        channel_results.append(
            {
                "channel_key": ck,
                "channel_name": cname,
                "answer_record_id": ar.id,
                "created_at": ar.created_at.isoformat() if ar.created_at else None,
                "self_mentioned": self_mentioned,
                "self_recommended": self_recommended,
                "self_rank": self_rank,
                "recommended_competitors": recommended_comps,
                "answer_excerpt": answer_text[:450],
                "citations": cit_list,
            }
        )

    return {
        "workspace_id": workspace_id,
        "workspace_name": ws.name,
        "question_id": question.id,
        "question_text": question.text,
        "channels": channel_results,
    }
