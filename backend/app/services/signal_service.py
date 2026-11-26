"""多源商情与蓝海信号采集、幂等去重与多租户安全查询服务。"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
from typing import Any, Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import MarketSignal
from app.providers.signals import (
    CollectedSignal,
    FetchMode,
    SignalFetchContext,
    list_signal_providers,
    resolve_selected_providers,
)
from app.services import workspace_service


def _build_dedup_key(
    item: CollectedSignal,
    *,
    industry_pack: str,
    workspace_id: str | None,
) -> str:
    """生成稳定去重指纹（同一信号源重复拉取幂等跳过）。"""
    scope_tag = f"ws:{workspace_id}" if item.scope == "workspace" and workspace_id else f"public:{industry_pack}"
    if item.provider == "competitor_sov_spike":
        entity_id = str(item.raw_payload.get("entity_id") or "")
        prev_run = str(item.raw_payload.get("prev_run_id") or "")
        curr_run = str(item.raw_payload.get("curr_run_id") or "")
        identity = f"{entity_id}|{prev_run}|{curr_run}"
    else:
        identity = (item.url or item.title).strip().lower()
    raw_token = f"{item.provider}|{scope_tag}|{identity}"
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def serialize_market_signal(row: MarketSignal) -> dict[str, Any]:
    """将 MarketSignal ORM 行序列化为前端友好的字典结构。"""
    raw = row.raw_json or {}
    return {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "scope": "workspace" if row.workspace_id else "public",
        "industry_pack": row.industry_pack,
        "provider": row.provider,
        "signal_type": row.signal_type,
        "title": row.title,
        "url": row.url,
        "summary": str(raw.get("summary") or ""),
        "published_at": raw.get("published_at"),
        "source_name": raw.get("source_name") or row.provider,
        "is_simulated": bool(raw.get("is_simulated", False)),
        "fetched_at": row.fetched_at.isoformat() if row.fetched_at else None,
        "raw_json": raw,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def list_provider_metas() -> list[dict[str, Any]]:
    """返回所有已注册信号源插件的元信息与配置摘要。"""
    bundle = get_config_bundle()
    return [provider.meta(bundle) for provider in list_signal_providers()]


def fetch_and_store_signals(
    db: Session,
    *,
    industry_pack: str | None = None,
    workspace_id: str | None = None,
    providers: list[str] | None = None,
    mode: FetchMode = "mock",
) -> dict[str, Any]:
    """执行多源商情信号采集、幂等去重并按多租户隔离规则落库。"""
    bundle = get_config_bundle()
    ws = workspace_service.get_workspace(db, workspace_id) if workspace_id else None

    if ws is not None and industry_pack and industry_pack != ws.industry_pack:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"工作区 '{ws.name}' 所属行业包为 '{ws.industry_pack}'，与请求行业包 '{industry_pack}' 不一致",
            http_status=400,
        )

    pack_id = industry_pack or (ws.industry_pack if ws is not None else bundle.settings.app.default_industry_pack)
    pack = bundle.industry_packs.get(pack_id)
    if pack is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"行业包 '{pack_id}' 不存在",
            http_status=404,
        )

    selected_providers = resolve_selected_providers(providers)
    context = SignalFetchContext(
        bundle=bundle,
        industry_pack_id=pack_id,
        pack=pack,
        mode=mode,
        workspace_id=workspace_id,
        db=db,
    )

    now_utc = datetime.now(timezone.utc)
    total_fetched = 0
    total_inserted = 0
    total_skipped = 0
    provider_reports: list[dict[str, Any]] = []
    inserted_rows: list[MarketSignal] = []

    for provider in selected_providers:
        result = provider.fetch(context)
        fetched_count = len(result.items)
        total_fetched += fetched_count

        target_ws_id = workspace_id if provider.scope == "workspace" else None
        existing_stmt = select(MarketSignal.raw_json).where(
            MarketSignal.industry_pack == pack_id,
            MarketSignal.provider == provider.provider_key,
        )
        if target_ws_id is None:
            existing_stmt = existing_stmt.where(MarketSignal.workspace_id.is_(None))
        else:
            existing_stmt = existing_stmt.where(MarketSignal.workspace_id == target_ws_id)

        known_keys: set[str] = {
            str(raw.get("dedup_key"))
            for raw in db.scalars(existing_stmt).all()
            if isinstance(raw, dict) and raw.get("dedup_key")
        }

        provider_inserted = 0
        provider_skipped = 0
        for item in result.items:
            dedup_key = _build_dedup_key(
                item,
                industry_pack=pack_id,
                workspace_id=target_ws_id,
            )
            if dedup_key in known_keys:
                provider_skipped += 1
                continue
            known_keys.add(dedup_key)

            raw_json = {
                **(item.raw_payload or {}),
                "dedup_key": dedup_key,
                "summary": item.summary,
                "published_at": item.published_at,
                "scope": item.scope,
            }
            signal_row = MarketSignal(
                workspace_id=target_ws_id,
                provider=item.provider,
                signal_type=item.signal_type,
                title=item.title[:512],
                url=item.url,
                fetched_at=now_utc,
                raw_json=raw_json,
                industry_pack=pack_id,
            )
            db.add(signal_row)
            inserted_rows.append(signal_row)
            provider_inserted += 1

        total_inserted += provider_inserted
        total_skipped += provider_skipped
        provider_reports.append(
            {
                "provider": result.provider,
                "display_name": result.display_name,
                "signal_type": result.signal_type,
                "scope": result.scope,
                "status": result.status,
                "message": result.message,
                "fetched_count": fetched_count,
                "inserted_count": provider_inserted,
                "skipped_duplicate_count": provider_skipped,
            }
        )

    db.commit()
    for row in inserted_rows:
        db.refresh(row)

    return {
        "industry_pack": pack_id,
        "workspace_id": workspace_id,
        "mode": mode,
        "total_fetched": total_fetched,
        "inserted_count": total_inserted,
        "skipped_duplicate_count": total_skipped,
        "provider_results": provider_reports,
        "new_signals": [serialize_market_signal(row) for row in inserted_rows],
    }


def list_signals(
    db: Session,
    *,
    industry_pack: str | None = None,
    workspace_id: str | None = None,
    provider: str | None = None,
    signal_type: str | None = None,
    scope: Literal["all", "public", "workspace"] = "all",
    keyword: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """按多租户隔离规则查询已入库商情信号并返回聚合统计。"""
    bundle = get_config_bundle()
    ws = workspace_service.get_workspace(db, workspace_id) if workspace_id else None
    pack_id = industry_pack or (ws.industry_pack if ws is not None else bundle.settings.app.default_industry_pack)
    if pack_id not in bundle.industry_packs:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"行业包 '{pack_id}' 不存在",
            http_status=404,
        )

    # 基础多租户隔离条件：仅允许同行业公开信号（workspace_id=NULL）+ 当前工作区私有信号
    base_conditions = [MarketSignal.industry_pack == pack_id]
    if workspace_id:
        base_conditions.append(
            or_(
                MarketSignal.workspace_id.is_(None),
                MarketSignal.workspace_id == workspace_id,
            )
        )
    else:
        base_conditions.append(MarketSignal.workspace_id.is_(None))

    all_accessible_rows = list(
        db.scalars(
            select(MarketSignal)
            .where(*base_conditions)
            .order_by(MarketSignal.fetched_at.desc(), MarketSignal.created_at.desc())
        ).all()
    )

    public_count = sum(1 for r in all_accessible_rows if r.workspace_id is None)
    private_count = sum(1 for r in all_accessible_rows if r.workspace_id is not None)
    by_provider = dict(Counter(r.provider for r in all_accessible_rows))
    by_signal_type = dict(Counter(r.signal_type for r in all_accessible_rows))

    # 应用界面筛选条件
    if scope == "workspace" and not workspace_id:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="筛选工作区私有信号时必须提供 workspace_id",
            http_status=400,
        )

    kw_lower = keyword.strip().lower() if keyword and keyword.strip() else None
    filtered: list[MarketSignal] = []
    for row in all_accessible_rows:
        if scope == "public" and row.workspace_id is not None:
            continue
        if scope == "workspace" and row.workspace_id != workspace_id:
            continue
        if provider and row.provider != provider:
            continue
        if signal_type and row.signal_type != signal_type:
            continue
        if kw_lower:
            summary_text = str((row.raw_json or {}).get("summary") or "")
            if kw_lower not in row.title.lower() and kw_lower not in summary_text.lower():
                continue
        filtered.append(row)

    paged = filtered[offset : offset + limit]
    return {
        "industry_pack": pack_id,
        "workspace_id": workspace_id,
        "total_filtered": len(filtered),
        "summary": {
            "total_count": len(all_accessible_rows),
            "public_count": public_count,
            "workspace_private_count": private_count,
            "by_provider": by_provider,
            "by_signal_type": by_signal_type,
        },
        "items": [serialize_market_signal(row) for row in paged],
    }
