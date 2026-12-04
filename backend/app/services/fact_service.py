"""资料上传、文档异步解析、事实卡核验流转、到期预警与客户确认单导出服务。

严格遵循：
- 强制多租户硬隔离：所有资料文档与事实卡查询均校验并过滤 `workspace_id`；
- 配置零硬编码：文件大小限制、允许后缀、分类、证书预警天数、存储目录均读取 config/settings.yaml；
- 不可绕过状态机：draft -> verified -> client_signed，禁止草稿未核验直接签收。
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import FactCard, FactCardStatus, ParseStatus, SourceDocument, Workspace
from app.judges.unit_normalizer import normalize_fact_value
from app.services.fact_audit_service import (
    analyze_fact_conflicts_and_gaps,
    check_vague_fact_value,
    client_confirm_fact,
    export_facts_csv,
    flag_stale_assets_for_fact,
)
from app.services.fact_doc_service import (
    _get_doc_in_workspace,
    _get_pack_for_workspace,
    execute_document_parse,
    get_document_chunks,
    list_documents,
    trigger_document_parse,
    upload_document,
)
from app.services.fact_onboard_service import export_signoff_sheet, quick_onboard_facts
from app.services.workspace_service import get_workspace

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

CATEGORY_LABELS: dict[str, str] = {
    "product_spec": "产品规格参数",
    "certification": "资质认证与标准",
    "company_profile": "企业概况与产地",
    "application": "适用工况与应用",
    "process": "生产加工工艺",
    "case_study": "客户应用案例",
    "unsuitable_scene": "产品不适用场景（客观边界）",
}

STATUS_LABELS: dict[FactCardStatus, str] = {
    FactCardStatus.DRAFT: "待核验 (draft)",
    FactCardStatus.VERIFIED: "已核验 (verified)",
    FactCardStatus.CLIENT_SIGNED: "客户已签收 (client_signed)",
    FactCardStatus.REJECTED: "已驳回 (rejected)",
    FactCardStatus.EXPIRED: "已过期 (expired)",
}

ALLOWED_STATUS_TRANSITIONS: dict[FactCardStatus, set[FactCardStatus]] = {
    FactCardStatus.DRAFT: {FactCardStatus.VERIFIED, FactCardStatus.REJECTED},
    FactCardStatus.VERIFIED: {
        FactCardStatus.CLIENT_SIGNED,
        FactCardStatus.REJECTED,
        FactCardStatus.EXPIRED,
        FactCardStatus.DRAFT,
    },
    FactCardStatus.CLIENT_SIGNED: {FactCardStatus.EXPIRED},
    FactCardStatus.REJECTED: {FactCardStatus.DRAFT},
    FactCardStatus.EXPIRED: {FactCardStatus.DRAFT},
}


# 文档上传/解析/分段已拆至 fact_doc_service.py，此处保留同名导出以兼容全部历史调用方。


def _validate_category(category: str) -> str:
    allowed = get_config_bundle().settings.fact.allowed_categories
    cleaned = category.strip()
    if cleaned not in allowed:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"非法事实卡分类 '{cleaned}'，允许分类：{', '.join(allowed)}",
            http_status=400,
        )
    return cleaned


def _get_fact_in_workspace(db: Session, workspace_id: str, fact_id: str) -> FactCard:
    get_workspace(db, workspace_id)
    fact = db.scalar(
        select(FactCard).where(
            FactCard.id == fact_id,
            FactCard.workspace_id == workspace_id,
        )
    )
    if fact is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"事实卡 '{fact_id}' 不存在或不属于当前工作区",
            http_status=404,
        )
    return fact


def _compute_expiry_meta(
    fact: FactCard,
    today: date,
    warn_days: int,
) -> tuple[int | None, bool, bool]:
    if fact.expires_at is None:
        return None, False, False
    days_left = (fact.expires_at - today).days
    is_expired = days_left < 0 or fact.status == FactCardStatus.EXPIRED
    is_expiring_soon = (not is_expired) and (0 <= days_left <= warn_days)
    return days_left, is_expired, is_expiring_soon


def sync_expired_fact_cards(db: Session, workspace_id: str, today: date | None = None) -> int:
    """自动将已过有效期且非驳回状态的事实卡置为 expired。"""
    ref_today = today or date.today()
    candidates = list(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == workspace_id,
                FactCard.expires_at.is_not(None),
                FactCard.expires_at < ref_today,
                FactCard.status.in_(
                    [
                        FactCardStatus.DRAFT,
                        FactCardStatus.VERIFIED,
                        FactCardStatus.CLIENT_SIGNED,
                    ]
                ),
            )
        ).all()
    )
    for card in candidates:
        card.status = FactCardStatus.EXPIRED
    if candidates:
        db.commit()
    return len(candidates)


def list_fact_cards(
    db: Session,
    workspace_id: str,
    status_filter: FactCardStatus | None = None,
    category: str | None = None,
    source_doc_id: str | None = None,
    expiring_only: bool = False,
) -> list[dict[str, Any]]:
    """查询指定工作区的事实卡列表，自动同步过期状态并附加来源文件名与预警标记。"""
    get_workspace(db, workspace_id)
    warn_days = get_config_bundle().settings.fact.cert_expiry_warn_days
    today = date.today()
    sync_expired_fact_cards(db, workspace_id, today=today)

    stmt = select(FactCard).where(FactCard.workspace_id == workspace_id)
    if status_filter is not None:
        stmt = stmt.where(FactCard.status == status_filter)
    if category:
        stmt = stmt.where(FactCard.category == category)
    if source_doc_id:
        stmt = stmt.where(FactCard.source_doc_id == source_doc_id)

    stmt = stmt.order_by(FactCard.source_page.asc(), FactCard.created_at.desc())
    facts = list(db.scalars(stmt).all())

    doc_names = {
        doc.id: doc.filename
        for doc in db.scalars(
            select(SourceDocument).where(SourceDocument.workspace_id == workspace_id)
        ).all()
    }

    enriched: list[dict[str, Any]] = []
    for fact in facts:
        days_left, is_expired, is_expiring_soon = _compute_expiry_meta(fact, today, warn_days)
        if expiring_only and not (is_expired or is_expiring_soon):
            continue
        enriched.append(
            {
                "fact": fact,
                "source_filename": doc_names.get(fact.source_doc_id, "未知资料"),
                "days_until_expiry": days_left,
                "is_expired": is_expired,
                "is_expiring_soon": is_expiring_soon,
            }
        )
    return enriched


def create_fact_card(
    db: Session,
    workspace_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """人工补充一条带真实来源文档溯源的草稿事实卡并自动归一数值（物理锁定 DRAFT）。"""
    ws = get_workspace(db, workspace_id)
    pack = _get_pack_for_workspace(ws)
    category = _validate_category(payload["category"])

    subject = payload["subject"].strip()
    attribute = payload["attribute"].strip()
    raw_value = payload["raw_value"].strip()
    unit = payload.get("unit").strip() if payload.get("unit") else None
    check_vague_fact_value(category, raw_value, subject=subject, attribute=attribute)

    excerpt_text = (payload.get("source_excerpt") or "").strip() or f"{subject} {attribute}: {raw_value}{unit or ''}"

    source_doc_id = str(payload.get("source_doc_id") or "").strip()
    if source_doc_id:
        doc = _get_doc_in_workspace(db, workspace_id, source_doc_id)
    else:
        uploads_root = resolve_project_path(get_config_bundle().settings.paths.uploads_dir)
        ws_dir = uploads_root / workspace_id
        ws_dir.mkdir(parents=True, exist_ok=True)
        manual_path = ws_dir / "manual_facts.md"
        existing_md = manual_path.read_text(encoding="utf-8") if manual_path.exists() else f"# {ws.name} 人工补录企业资料\n\n"
        if excerpt_text not in existing_md:
            manual_path.write_text(existing_md.rstrip() + f"\n- {excerpt_text}\n", encoding="utf-8")

        manual_sha = hashlib.sha256(f"manual-fact:{workspace_id}".encode("utf-8")).hexdigest()
        doc = db.scalar(
            select(SourceDocument).where(
                SourceDocument.workspace_id == workspace_id,
                SourceDocument.sha256 == manual_sha,
            )
        )
        if doc is None:
            doc = SourceDocument(
                workspace_id=workspace_id,
                filename="人工补录企业资料.md",
                storage_path=str(manual_path),
                sha256=manual_sha,
                parser_used="manual",
                parse_status=ParseStatus.PARSED,
                page_count=1,
            )
            db.add(doc)
            db.flush()
        else:
            doc.storage_path = str(manual_path)
            doc.parse_status = ParseStatus.PARSED

    norm = normalize_fact_value(attribute, raw_value, unit, pack)
    # 事实卡写入硬锁：新建事实卡一律物理锁定为 DRAFT，仅人工核验接口可流转为 VERIFIED
    fact = FactCard(
        workspace_id=workspace_id,
        category=category,
        subject=subject,
        attribute=attribute,
        raw_value=raw_value,
        unit=unit,
        normalized_value=norm.normalized_value,
        normalized_unit=norm.normalized_unit,
        source_doc_id=doc.id,
        source_page=payload.get("source_page") or 1,
        source_excerpt=excerpt_text[:500],
        status=FactCardStatus.DRAFT,
        expires_at=payload.get("expires_at"),
        version=1,
    )
    db.add(fact)
    db.commit()
    db.refresh(fact)

    warn_days = get_config_bundle().settings.fact.cert_expiry_warn_days
    today = date.today()
    days_left, is_expired, is_expiring_soon = _compute_expiry_meta(fact, today, warn_days)
    return {
        "fact": fact,
        "source_filename": doc.filename,
        "days_until_expiry": days_left,
        "is_expired": is_expired,
        "is_expiring_soon": is_expiring_soon,
    }


def update_fact_card(
    db: Session,
    workspace_id: str,
    fact_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """更新事实卡内容、重算归一值或推进状态机（严格拦截非法状态跳转）。"""
    ws = get_workspace(db, workspace_id)
    fact = _get_fact_in_workspace(db, workspace_id, fact_id)
    pack = _get_pack_for_workspace(ws)

    content_changed = False
    if "category" in updates and updates["category"] is not None:
        fact.category = _validate_category(updates["category"])
        content_changed = True
    if "subject" in updates and updates["subject"] is not None:
        fact.subject = updates["subject"].strip()
        content_changed = True
    if "attribute" in updates and updates["attribute"] is not None:
        fact.attribute = updates["attribute"].strip()
        content_changed = True
    if "raw_value" in updates and updates["raw_value"] is not None:
        fact.raw_value = updates["raw_value"].strip()
        content_changed = True
    if "unit" in updates:
        fact.unit = updates["unit"].strip() if updates["unit"] else None
        content_changed = True
    if "source_page" in updates:
        fact.source_page = updates["source_page"]
    if "source_excerpt" in updates:
        fact.source_excerpt = updates["source_excerpt"]
    if "expires_at" in updates:
        fact.expires_at = updates["expires_at"]

    if content_changed:
        check_vague_fact_value(fact.category, fact.raw_value, subject=fact.subject, attribute=fact.attribute)
        norm = normalize_fact_value(fact.attribute, fact.raw_value, fact.unit, pack)
        fact.normalized_value = norm.normalized_value
        fact.normalized_unit = norm.normalized_unit
        fact.version += 1

    if "status" in updates and updates["status"] is not None:
        target_status = FactCardStatus(updates["status"])
        if target_status != fact.status:
            allowed_targets = ALLOWED_STATUS_TRANSITIONS.get(fact.status, set())
            if target_status not in allowed_targets:
                raise AppError(
                    code=ErrorCode.VALIDATION_ERROR,
                    message=f"不允许将事实卡状态从 '{fact.status.value}' 直接流转至 '{target_status.value}'",
                    http_status=400,
                )
            if target_status == FactCardStatus.VERIFIED:
                fact.signed_by = (updates.get("signed_by") or fact.signed_by or "人工核验员").strip()
                fact.signed_at = datetime.now(UTC)
            elif target_status == FactCardStatus.CLIENT_SIGNED:
                signer = (updates.get("signed_by") or "").strip()
                if not signer:
                    raise AppError(
                        code=ErrorCode.VALIDATION_ERROR,
                        message="客户签收必须填写签收人姓名 (signed_by)",
                        http_status=400,
                    )
                fact.signed_by = signer
                fact.signed_at = datetime.now(UTC)
            elif target_status in (FactCardStatus.DRAFT, FactCardStatus.REJECTED):
                fact.signed_by = None
                fact.signed_at = None
            fact.status = target_status

    db.commit()
    db.refresh(fact)

    if content_changed or ("status" in updates and updates["status"] is not None):
        flag_stale_assets_for_fact(db, workspace_id, fact.id)

    doc = db.get(SourceDocument, fact.source_doc_id)
    warn_days = get_config_bundle().settings.fact.cert_expiry_warn_days
    today = date.today()
    days_left, is_expired, is_expiring_soon = _compute_expiry_meta(fact, today, warn_days)
    return {
        "fact": fact,
        "source_filename": doc.filename if doc else "未知资料",
        "days_until_expiry": days_left,
        "is_expired": is_expired,
        "is_expiring_soon": is_expiring_soon,
    }


def scan_expiry_alerts(db: Session, workspace_id: str) -> dict[str, Any]:
    """扫描证书有效期，自动置过期并返回 cert_expiry_warn_days 天内到期提醒。"""
    get_workspace(db, workspace_id)
    warn_days = get_config_bundle().settings.fact.cert_expiry_warn_days
    today = date.today()
    auto_expired_count = sync_expired_fact_cards(db, workspace_id, today=today)

    all_items = list_fact_cards(db, workspace_id, expiring_only=True)
    expired_items = [item for item in all_items if item["is_expired"]]
    expiring_soon_items = [item for item in all_items if item["is_expiring_soon"]]

    return {
        "workspace_id": workspace_id,
        "warn_days": warn_days,
        "auto_expired_count": auto_expired_count,
        "expired_count": len(expired_items),
        "expiring_soon_count": len(expiring_soon_items),
        "items": all_items,
    }


_DIRTY_DATE_RE = re.compile(r"(?:20\d{2}[-/.]\d{1,2}(?:[-/.]\d{1,2})?|\d{4}年\d{1,2}月)")
_DIRTY_NOISE_WORDS = (
    "更多>>",
    "更多",
    "more",
    "您现在的位置",
    "当前位置",
    "阅读次数",
    "点击量",
    "浏览次数",
    "上一篇",
    "下一篇",
    "上一页",
    "下一页",
    "首页 >>",
    "版权所有",
    "备案号",
)


def is_dirty_fact_card(category: str, subject: str, attribute: str, raw_value: str) -> bool:
    """严格判定一条事实卡是否为老官网误抓的脏数据（新闻日期/更多>>/面包屑/假CE/SEO堆砌）。"""
    subj = (subject or "").strip()
    attr = (attribute or "").strip()
    val = (raw_value or "").strip()
    joined = f"{subj} {attr} {val}".lower()

    if not subj or not attr or not val:
        return True
    if val.lower() in ("more", "更多", "详情", "查看", "点击查看", "-", "--"):
        return True
    if any(w in joined for w in _DIRTY_NOISE_WORDS):
        return True
    if "->" in subj or ">>" in subj or ">>" in val:
        return True
    if category == "product_spec" and _DIRTY_DATE_RE.search(f"{attr} {val}"):
        return True
    # 剔除老站误判的孤立假 CE 认证（无真实证书说明或编号）
    if category == "certification" and val.upper() == "CE" and "CE认证" not in attr:
        return True
    # 剔除 SEO 关键词堆砌广告型简介
    if category == "company_profile" and ("咨询热线" in val or len(re.findall(r"[,，]", val)) >= 4 and "价格" in val and "厂家" in val):
        return True
    return False


def delete_fact_card(db: Session, workspace_id: str, fact_id: str) -> str:
    """校验租户归属后物理删除单条事实卡（根治 HTTP 405）。"""
    fact = _get_fact_in_workspace(db, workspace_id, fact_id)
    db.delete(fact)
    db.commit()
    return fact_id


def purge_dirty_fact_cards(db: Session, workspace_id: str) -> dict[str, Any]:
    """一键扫描并物理清理指定工作区中历史误抓的脏参数/脏简介/假资质。"""
    get_workspace(db, workspace_id)
    rows = list(db.scalars(select(FactCard).where(FactCard.workspace_id == workspace_id)).all())
    deleted_items: list[dict[str, str]] = []
    for fc in rows:
        if is_dirty_fact_card(fc.category, fc.subject, fc.attribute, fc.raw_value):
            deleted_items.append(
                {
                    "id": fc.id,
                    "category": fc.category,
                    "subject": fc.subject,
                    "attribute": fc.attribute,
                    "raw_value": fc.raw_value[:80],
                }
            )
            db.delete(fc)
    if deleted_items:
        db.commit()
    return {
        "workspace_id": workspace_id,
        "deleted_count": len(deleted_items),
        "remaining_count": len(rows) - len(deleted_items),
        "deleted_items": deleted_items,
    }
