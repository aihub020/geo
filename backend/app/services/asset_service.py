"""交付物资产存储、合规闸门编排与状态机硬锁死服务（T-14）。

硬红线：
1. 强制 workspace_id 多租户隔离；
2. 任何含 [待确认] 或未通过合规闸门检查的资产，代码层严禁流转至 ready / published；
3. 纯机器结构化代码文件（json_ld / catalog_json / robots_txt / sitemap_xml）严禁被注入自然语言声明。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import AssetStatus, AssetType, FactCard, GeneratedAsset
from app.generators.compliance_gate import AssetContentFormat, run_compliance_gate
from app.services import workspace_service

_EXT_MAP: dict[str, str] = {
    "markdown": "md",
    "html": "html",
    "text": "txt",
    "json_ld": "json",
    "catalog_json": "json",
    "robots_txt": "txt",
    "sitemap_xml": "xml",
}


def _resolve_asset_file_path(workspace_id: str, asset_id: str, content_format: str) -> Path:
    bundle = get_config_bundle()
    assets_root = resolve_project_path(bundle.settings.paths.assets_dir, base_root=REPO_ROOT)
    ws_dir = (assets_root / workspace_id).resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)
    ext = _EXT_MAP.get(content_format, "txt")
    return (ws_dir / f"{asset_id}.{ext}").resolve()


def _read_asset_text(asset: GeneratedAsset) -> str:
    if not asset.output_path:
        return ""
    path = Path(asset.output_path)
    if path.suffix.lower() == ".pdf":
        html_sibling = path.with_suffix(".html")
        if html_sibling.exists():
            return html_sibling.read_text(encoding="utf-8")
        return ""
    if path.exists() and path.is_file():
        return path.read_text(encoding="utf-8")
    return ""


def _serialize_asset(asset: GeneratedAsset, *, include_content: bool = False) -> dict[str, Any]:
    report = dict(asset.compliance_report or {})
    title = str(report.get("title") or f"{asset.asset_type.value} ({asset.id[:8]})")
    content_format = str(report.get("content_format") or "markdown")
    require_interest_disclosure = bool(report.get("require_interest_disclosure", False))

    payload: dict[str, Any] = {
        "id": asset.id,
        "workspace_id": asset.workspace_id,
        "title": title,
        "asset_type": asset.asset_type.value,
        "template_version": asset.template_version,
        "content_format": content_format,
        "require_interest_disclosure": require_interest_disclosure,
        "fact_card_ids": list(asset.fact_card_ids or []),
        "has_unconfirmed_placeholder": bool(asset.has_unconfirmed_placeholder),
        "compliance_report": report,
        "status": asset.status.value,
        "output_path": asset.output_path,
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
        "updated_at": asset.updated_at.isoformat() if asset.updated_at else None,
    }
    if include_content:
        payload["content"] = _read_asset_text(asset)
    return payload


def create_asset_draft(
    db: Session,
    workspace_id: str,
    *,
    title: str,
    asset_type: str,
    content: str,
    content_format: AssetContentFormat = "markdown",
    fact_card_ids: list[str] | None = None,
    require_interest_disclosure: bool = False,
    template_version: str = "v1.0.0",
    run_check_immediately: bool = True,
) -> dict[str, Any]:
    """新建交付物草稿资产并可选立即过合规闸门。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    rules = bundle.compliance_rules

    has_unconfirmed = any(m.lower() in (content or "").lower() for m in rules.unconfirmed_markers)
    asset = GeneratedAsset(
        workspace_id=ws.id,
        asset_type=AssetType(asset_type),
        template_version=template_version,
        fact_card_ids=list(fact_card_ids or []),
        has_unconfirmed_placeholder=has_unconfirmed,
        compliance_report={
            "title": title.strip(),
            "content_format": content_format,
            "require_interest_disclosure": require_interest_disclosure,
            "passed": False,
        },
        status=AssetStatus.DRAFT,
    )
    db.add(asset)
    db.flush()

    file_path = _resolve_asset_file_path(ws.id, asset.id, content_format)
    file_path.write_text(content or "", encoding="utf-8")
    asset.output_path = str(file_path)
    db.commit()
    db.refresh(asset)

    if run_check_immediately:
        return run_asset_compliance_check(db, asset.id, workspace_id=ws.id)
    return _serialize_asset(asset, include_content=True)


def run_asset_compliance_check(
    db: Session,
    asset_id: str,
    *,
    workspace_id: str | None = None,
    updated_content: str | None = None,
    fact_card_ids: list[str] | None = None,
    content_format: AssetContentFormat | None = None,
    require_interest_disclosure: bool | None = None,
) -> dict[str, Any]:
    """对指定资产执行（或复检）合规闸门，更新状态与 compliance_report。"""
    stmt = select(GeneratedAsset).where(GeneratedAsset.id == asset_id)
    if workspace_id:
        workspace_service.get_workspace(db, workspace_id)
        stmt = stmt.where(GeneratedAsset.workspace_id == workspace_id)
    asset = db.scalar(stmt)
    if asset is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"交付资产 '{asset_id}' 不存在",
            http_status=404,
        )

    prev_report = dict(asset.compliance_report or {})
    title = str(prev_report.get("title") or f"{asset.asset_type.value} ({asset.id[:8]})")
    resolved_format: AssetContentFormat = (
        content_format or prev_report.get("content_format") or "markdown"
    )  # type: ignore[assignment]
    resolved_disclosure = (
        require_interest_disclosure
        if require_interest_disclosure is not None
        else bool(prev_report.get("require_interest_disclosure", False))
    )

    if fact_card_ids is not None:
        asset.fact_card_ids = list(fact_card_ids)

    if updated_content is not None:
        target_path = (
            Path(asset.output_path)
            if asset.output_path and Path(asset.output_path).suffix.lower() != ".pdf"
            else _resolve_asset_file_path(asset.workspace_id, asset.id, resolved_format)
        )
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(updated_content, encoding="utf-8")
        asset.output_path = str(target_path)
        raw_content = updated_content
    else:
        raw_content = _read_asset_text(asset)

    # 校验关联事实卡是否全部已核验/签收（严格限定同一工作区）
    fact_statuses: dict[str, str] = {}
    if asset.fact_card_ids:
        found_facts = {
            f.id: f.status.value
            for f in db.scalars(
                select(FactCard).where(
                    FactCard.workspace_id == asset.workspace_id,
                    FactCard.id.in_(asset.fact_card_ids),
                )
            ).all()
        }
        for fid in asset.fact_card_ids:
            fact_statuses[fid] = found_facts.get(fid, "missing")

    bundle = get_config_bundle()
    gate_res = run_compliance_gate(
        content=raw_content,
        asset_type=asset.asset_type.value,
        content_format=resolved_format,
        banned_words=bundle.banned_words,
        rules=bundle.compliance_rules,
        fact_card_statuses=fact_statuses,
        require_interest_disclosure=resolved_disclosure,
        auto_append_disclosure=True,
    )

    processed_content = str(gate_res.pop("processed_content", raw_content))
    if gate_res["passed"] and processed_content != raw_content and asset.output_path:
        path = Path(asset.output_path)
        if path.suffix.lower() != ".pdf":
            path.write_text(processed_content, encoding="utf-8")

    asset.has_unconfirmed_placeholder = bool(gate_res["has_unconfirmed_placeholder"])
    asset.compliance_report = {
        "title": title,
        "content_format": resolved_format,
        "require_interest_disclosure": resolved_disclosure,
        **gate_res,
    }
    asset.status = AssetStatus.READY if gate_res["passed"] else AssetStatus.COMPLIANCE_FAILED

    db.commit()
    db.refresh(asset)
    return _serialize_asset(asset, include_content=True)


def transition_asset_status(
    db: Session,
    workspace_id: str,
    asset_id: str,
    target_status: str,
) -> dict[str, Any]:
    """资产状态流转（代码层硬拦截：含 [待确认] 或未过合规闸门严禁进入 ready / published）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    asset = db.scalar(
        select(GeneratedAsset).where(
            GeneratedAsset.id == asset_id,
            GeneratedAsset.workspace_id == ws.id,
        )
    )
    if asset is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在交付资产 '{asset_id}'",
            http_status=404,
        )

    if target_status in {AssetStatus.READY.value, AssetStatus.PUBLISHED.value}:
        report = asset.compliance_report or {}
        if asset.has_unconfirmed_placeholder or not bool(report.get("passed", False)):
            reasons = report.get("blocked_reasons") or ["尚未通过合规闸门或包含 [待确认] 未核验占位符"]
            raise AppError(
                code=ErrorCode.COMPLIANCE_BLOCKED,
                message=f"合规闸门硬拦截：资产未通过安检，严禁流转至 {target_status}（原因：{'；'.join(reasons)}）",
                http_status=400,
                data={"blocked_reasons": reasons},
            )

    asset.status = AssetStatus(target_status)
    db.commit()
    db.refresh(asset)
    return _serialize_asset(asset, include_content=True)


def list_workspace_assets(
    db: Session,
    workspace_id: str,
    *,
    asset_type: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    """按 workspace_id 隔离列出工作区全部交付资产。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    stmt = (
        select(GeneratedAsset)
        .where(GeneratedAsset.workspace_id == ws.id)
        .order_by(GeneratedAsset.created_at.desc())
    )
    if asset_type:
        stmt = stmt.where(GeneratedAsset.asset_type == AssetType(asset_type))
    if status:
        stmt = stmt.where(GeneratedAsset.status == AssetStatus(status))
    rows = list(db.scalars(stmt).all())
    return {
        "workspace_id": ws.id,
        "total_count": len(rows),
        "ready_count": sum(1 for r in rows if r.status == AssetStatus.READY),
        "failed_count": sum(1 for r in rows if r.status == AssetStatus.COMPLIANCE_FAILED),
        "published_count": sum(1 for r in rows if r.status == AssetStatus.PUBLISHED),
        "assets": [_serialize_asset(r, include_content=False) for r in rows],
    }


def get_workspace_asset_detail(
    db: Session,
    workspace_id: str,
    asset_id: str,
) -> dict[str, Any]:
    """获取单条资产详情及完整正文。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    asset = db.scalar(
        select(GeneratedAsset).where(
            GeneratedAsset.id == asset_id,
            GeneratedAsset.workspace_id == ws.id,
        )
    )
    if asset is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在交付资产 '{asset_id}'",
            http_status=404,
        )
    return _serialize_asset(asset, include_content=True)
