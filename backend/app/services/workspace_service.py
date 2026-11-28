"""工作区、行业包、追踪实体与排他冲突检测业务逻辑（强制多租户隔离）。"""

from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import Entity, EntityRole, Workspace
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
        tier=payload["tier"],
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
    mode: str = "mock",
) -> dict[str, Any]:
    """同步 changedetection.io 同行页面每周变动 Diff（支持离线 mock 与真实容器 live 双模式）。"""
    from datetime import datetime, timezone
    import httpx

    ws = get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    cfg = dict(ws.whitelabel_config or {})
    watches = list(cfg.get("competitor_watches") or [])

    # 若尚未配置监控 URL，自动从当前工作区竞品实体的 domains 生成初始监控项
    if not watches:
        comp_entities = list_entities(db, workspace_id, role=EntityRole.COMPETITOR)
        for ce in comp_entities[:3]:
            domain = (ce.domains or [""])[0]
            target_url = (
                domain
                if domain.startswith(("http://", "https://"))
                else (f"https://{domain}" if domain else f"https://example-competitor.local/{ce.id[:8]}")
            )
            watches.append(
                {
                    "id": ce.id,
                    "entity_name": ce.name,
                    "url": target_url,
                    "note": "自动关联同行实体",
                    "watch_uuid": None,
                    "status": "pending",
                    "last_checked_at": None,
                    "last_diff": None,
                    "diff_summary": "",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            )

    now_iso = datetime.now(timezone.utc).isoformat()
    synced_count = 0
    changed_count = 0
    live_error: str | None = None
    live_watches_map: dict[str, Any] = {}

    if mode == "live":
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
            live_error = f"changedetection.io ({base_url}) 暂不可达，已保持本地状态：{exc}"

    for w in watches:
        w_url = str(w.get("url") or "").strip().lower()
        entity_name = str(w.get("entity_name") or "同行")
        if mode == "mock":
            w["status"] = "changed"
            w["last_checked_at"] = now_iso
            w["diff_summary"] = f"{entity_name} 产品参数页更新了 2 处规格说明与交付周期承诺"
            w["last_diff"] = {
                "before": f"{entity_name} 标准型产品：常规交期 7-10 天，支持常规工况咨询。",
                "after": f"{entity_name} 标准型/定制型产品：新增 2026 批次质检参数表，常规现货 48 小时发货，新增在线寄样入口。",
                "added_lines": [
                    "+ 新增 2026 批次质检参数表（纯文本 HTML 表格）",
                    "+ 常规现货 48 小时发货，新增在线寄样入口",
                ],
                "removed_lines": [
                    "- 常规交期 7-10 天",
                ],
                "source": "changedetection.io (离线演练样本)",
            }
            synced_count += 1
            changed_count += 1
        else:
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
                w["status"] = "untracked_in_service"
                w["diff_summary"] = live_error or "changedetection.io 容器中尚未添加该 URL 监控任务"

    cfg["competitor_watches"] = watches
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return {
        "workspace_id": ws.id,
        "mode": mode,
        "synced_count": synced_count,
        "changed_count": changed_count,
        "live_error": live_error,
        "items": watches,
    }
