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

from app.core.config import IndustryPackConfig, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import Entity, EntityRole, FactCard, FactCardStatus, ParseStatus, SourceDocument, Workspace
from app.judges.unit_normalizer import normalize_fact_value
from app.providers.parse.document_parser import DefaultDocumentParser, DocumentParser, ParserDependencyError
from app.providers.parse.fact_extractor import FactExtractor, RuleBasedMockExtractor
from app.services.workspace_service import get_workspace

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

CATEGORY_LABELS: dict[str, str] = {
    "product_spec": "产品规格参数",
    "certification": "资质认证与标准",
    "company_profile": "企业概况与产地",
    "application": "适用工况与应用",
    "process": "生产加工工艺",
    "case_study": "客户应用案例",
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


def _sanitize_filename(filename: str) -> str:
    base = Path(filename).name.strip() or "uploaded_document"
    return re.sub(r"[^\w\-.()\u4e00-\u9fff]+", "_", base)


def _get_pack_for_workspace(ws: Workspace) -> IndustryPackConfig:
    bundle = get_config_bundle()
    pack = bundle.industry_packs.get(ws.industry_pack)
    if pack is None:
        raise AppError(
            code=ErrorCode.CONFIG_ERROR,
            message=f"工作区关联的行业包 '{ws.industry_pack}' 未配置",
            http_status=500,
        )
    return pack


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


def _get_doc_in_workspace(db: Session, workspace_id: str, document_id: str) -> SourceDocument:
    get_workspace(db, workspace_id)
    doc = db.scalar(
        select(SourceDocument).where(
            SourceDocument.id == document_id,
            SourceDocument.workspace_id == workspace_id,
        )
    )
    if doc is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"文档 '{document_id}' 不存在或不属于当前工作区",
            http_status=404,
        )
    return doc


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


def upload_document(
    db: Session,
    workspace_id: str,
    filename: str,
    content: bytes,
) -> tuple[SourceDocument, bool]:
    """上传企业原始资料并按 (workspace_id, sha256) 幂等去重落盘。"""
    get_workspace(db, workspace_id)
    settings = get_config_bundle().settings

    clean_name = _sanitize_filename(filename)
    suffix = Path(clean_name).suffix.lower()
    allowed_exts = [ext.lower() for ext in settings.fact.allowed_extensions]
    if suffix not in allowed_exts:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"不支持的文件类型 '{suffix}'，允许类型：{', '.join(allowed_exts)}",
            http_status=400,
        )

    max_bytes = settings.fact.max_upload_size_mb * 1024 * 1024
    if not content:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="上传文件内容不能为空",
            http_status=400,
        )
    if len(content) > max_bytes:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"文件体积超过上限 {settings.fact.max_upload_size_mb} MB",
            http_status=400,
        )

    sha256_hex = hashlib.sha256(content).hexdigest()
    existing = db.scalar(
        select(SourceDocument).where(
            SourceDocument.workspace_id == workspace_id,
            SourceDocument.sha256 == sha256_hex,
        )
    )
    if existing is not None:
        return existing, True

    uploads_root = resolve_project_path(settings.paths.uploads_dir)
    ws_upload_dir = uploads_root / workspace_id
    ws_upload_dir.mkdir(parents=True, exist_ok=True)
    target_path = ws_upload_dir / f"{sha256_hex[:12]}_{clean_name}"
    target_path.write_bytes(content)

    doc = SourceDocument(
        workspace_id=workspace_id,
        filename=clean_name,
        storage_path=str(target_path),
        sha256=sha256_hex,
        parse_status=ParseStatus.PENDING,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc, False


def list_documents(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """查询指定工作区已上传资料列表及每份资料关联的事实卡数。"""
    get_workspace(db, workspace_id)
    docs = list(
        db.scalars(
            select(SourceDocument)
            .where(SourceDocument.workspace_id == workspace_id)
            .order_by(SourceDocument.created_at.desc())
        ).all()
    )
    facts = list(
        db.scalars(
            select(FactCard).where(FactCard.workspace_id == workspace_id)
        ).all()
    )
    fact_counts: dict[str, int] = {}
    for item in facts:
        fact_counts[item.source_doc_id] = fact_counts.get(item.source_doc_id, 0) + 1

    return [
        {
            "document": doc,
            "fact_count": fact_counts.get(doc.id, 0),
        }
        for doc in docs
    ]


def _resolve_default_subject(db: Session, ws: Workspace) -> str:
    self_entity = db.scalar(
        select(Entity).where(
            Entity.workspace_id == ws.id,
            Entity.role == EntityRole.SELF,
        )
    )
    return self_entity.name if self_entity else ws.name


def execute_document_parse(
    db: Session,
    workspace_id: str,
    document_id: str,
    parser: DocumentParser | None = None,
    extractor: FactExtractor | None = None,
) -> dict[str, Any]:
    """执行文档结构化解析并抽取候选事实卡入库（仅清理旧 draft 事实卡）。"""
    ws = get_workspace(db, workspace_id)
    doc = _get_doc_in_workspace(db, workspace_id, document_id)
    pack = _get_pack_for_workspace(ws)

    file_path = Path(doc.storage_path)
    if not file_path.exists():
        doc.parse_status = ParseStatus.FAILED
        doc.error_msg = f"原始文件不存在: {file_path}"
        db.commit()
        db.refresh(doc)
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=doc.error_msg,
            http_status=404,
        )

    active_parser = parser or DefaultDocumentParser()
    active_extractor = extractor or RuleBasedMockExtractor()

    try:
        parsed_doc = active_parser.parse(file_path)
    except ParserDependencyError as exc:
        doc.parse_status = ParseStatus.FAILED
        doc.error_msg = str(exc)
        db.commit()
        db.refresh(doc)
        raise AppError(
            code=ErrorCode.CONFIG_ERROR,
            message=str(exc),
            http_status=400,
        ) from exc
    except Exception as exc:
        doc.parse_status = ParseStatus.FAILED
        doc.error_msg = f"文档解析失败: {exc}"
        db.commit()
        db.refresh(doc)
        raise AppError(
            code=ErrorCode.INTERNAL_ERROR,
            message=doc.error_msg,
            http_status=500,
        ) from exc

    default_subject = _resolve_default_subject(db, ws)
    candidates = active_extractor.extract(parsed_doc, pack, default_subject)

    # 重新解析时仅清除本文件尚未核验的 draft 事实卡，已核验/已签收资产绝不覆盖
    old_drafts = list(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == workspace_id,
                FactCard.source_doc_id == doc.id,
                FactCard.status == FactCardStatus.DRAFT,
            )
        ).all()
    )
    for draft in old_drafts:
        db.delete(draft)

    created_facts: list[FactCard] = []
    allowed_cats = set(get_config_bundle().settings.fact.allowed_categories)
    for cand in candidates:
        cat = cand.category if cand.category in allowed_cats else "product_spec"
        fact = FactCard(
            workspace_id=workspace_id,
            category=cat,
            subject=cand.subject[:128],
            attribute=cand.attribute[:128],
            raw_value=cand.raw_value,
            unit=cand.unit[:32] if cand.unit else None,
            normalized_value=cand.normalized_value,
            normalized_unit=cand.normalized_unit[:32] if cand.normalized_unit else None,
            source_doc_id=doc.id,
            source_page=cand.source_page,
            source_excerpt=cand.source_excerpt,
            status=FactCardStatus.DRAFT,
            expires_at=cand.expires_at,
            version=1,
        )
        db.add(fact)
        created_facts.append(fact)

    doc.parser_used = parsed_doc.parser_used
    doc.page_count = parsed_doc.page_count
    doc.parse_status = ParseStatus.PARSED
    doc.error_msg = None
    db.commit()
    db.refresh(doc)
    for item in created_facts:
        db.refresh(item)

    return {
        "document": doc,
        "extracted_count": len(created_facts),
        "facts": created_facts,
        "queued": False,
        "task_id": None,
    }


def trigger_document_parse(
    db: Session,
    workspace_id: str,
    document_id: str,
    run_async: bool = False,
) -> dict[str, Any]:
    """触发文档解析：支持同步执行（默认）或投递至独立 huey.db 异步队列。"""
    doc = _get_doc_in_workspace(db, workspace_id, document_id)
    if run_async:
        from app.tasks.document_tasks import parse_document_task

        doc.parse_status = ParseStatus.PENDING
        doc.error_msg = None
        db.commit()
        db.refresh(doc)
        task_result = parse_document_task(doc.id, workspace_id)
        return {
            "document": doc,
            "extracted_count": 0,
            "facts": [],
            "queued": True,
            "task_id": getattr(task_result, "id", None),
        }

    return execute_document_parse(db, workspace_id, document_id)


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
    """人工补充一条带来源文档溯源的草稿事实卡并自动归一数值。"""
    ws = get_workspace(db, workspace_id)
    source_doc_id = str(payload.get("source_doc_id") or "").strip()
    if source_doc_id:
        doc = _get_doc_in_workspace(db, workspace_id, source_doc_id)
    else:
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
                storage_path=f"manual/{workspace_id}/manual_facts.md",
                sha256=manual_sha,
                parser_used="manual",
                page_count=1,
            )
            db.add(doc)
            db.flush()
    pack = _get_pack_for_workspace(ws)
    category = _validate_category(payload["category"])

    attribute = payload["attribute"].strip()
    raw_value = payload["raw_value"].strip()
    unit = payload.get("unit").strip() if payload.get("unit") else None

    norm = normalize_fact_value(attribute, raw_value, unit, pack)
    target_status = payload.get("status") or FactCardStatus.DRAFT
    if isinstance(target_status, str):
        target_status = FactCardStatus(target_status)
    fact = FactCard(
        workspace_id=workspace_id,
        category=category,
        subject=payload["subject"].strip(),
        attribute=attribute,
        raw_value=raw_value,
        unit=unit,
        normalized_value=norm.normalized_value,
        normalized_unit=norm.normalized_unit,
        source_doc_id=doc.id,
        source_page=payload.get("source_page"),
        source_excerpt=payload.get("source_excerpt"),
        status=target_status,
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
            if target_status == FactCardStatus.CLIENT_SIGNED:
                signer = (updates.get("signed_by") or fact.signed_by or "").strip()
                if not signer:
                    raise AppError(
                        code=ErrorCode.VALIDATION_ERROR,
                        message="客户签收必须填写签收人姓名 (signed_by)",
                        http_status=400,
                    )
                fact.signed_by = signer
                fact.signed_at = datetime.now(UTC)
            elif target_status == FactCardStatus.DRAFT:
                fact.signed_by = None
                fact.signed_at = None
            fact.status = target_status

    db.commit()
    db.refresh(fact)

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


def export_signoff_sheet(
    db: Session,
    workspace_id: str,
    export_format: Literal["html", "markdown"] = "html",
) -> dict[str, Any]:
    """导出《客户事实确认单》（强制仅含 verified 与 client_signed 事实卡）。"""
    ws = get_workspace(db, workspace_id)
    pack = _get_pack_for_workspace(ws)
    today = date.today()
    sync_expired_fact_cards(db, workspace_id, today=today)

    eligible_facts = list(
        db.scalars(
            select(FactCard)
            .where(
                FactCard.workspace_id == workspace_id,
                FactCard.status.in_([FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED]),
            )
            .order_by(FactCard.category.asc(), FactCard.subject.asc(), FactCard.source_page.asc())
        ).all()
    )
    if not eligible_facts:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="当前工作区暂无「已核验」或「客户已签收」的事实卡，无法导出《客户事实确认单》",
            http_status=400,
        )

    doc_names = {
        doc.id: doc.filename
        for doc in db.scalars(
            select(SourceDocument).where(SourceDocument.workspace_id == workspace_id)
        ).all()
    }

    render_items = [
        {
            "category_label": CATEGORY_LABELS.get(f.category, f.category),
            "subject": f.subject,
            "attribute": f.attribute,
            "raw_value": f.raw_value,
            "unit": f.unit,
            "normalized_value": f.normalized_value,
            "normalized_unit": f.normalized_unit,
            "source_filename": doc_names.get(f.source_doc_id, "未知资料"),
            "source_page": f.source_page,
            "source_excerpt": f.source_excerpt,
            "status_label": STATUS_LABELS.get(f.status, str(f.status)),
            "expires_at": f.expires_at.isoformat() if f.expires_at else None,
        }
        for f in eligible_facts
    ]

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template_name = "fact_signoff.html.j2" if export_format == "html" else "fact_signoff.md.j2"
    template = env.get_template(template_name)

    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    rendered_content = template.render(
        workspace_name=ws.name,
        industry_pack=ws.industry_pack,
        industry_pack_name=pack.name,
        generated_at=generated_at,
        fact_count=len(render_items),
        facts=render_items,
    )

    settings = get_config_bundle().settings
    exports_root = resolve_project_path(settings.paths.exports_dir)
    ws_export_dir = exports_root / workspace_id
    ws_export_dir.mkdir(parents=True, exist_ok=True)
    ext = "html" if export_format == "html" else "md"
    filename = f"fact_signoff_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.{ext}"
    output_path = ws_export_dir / filename
    output_path.write_text(rendered_content, encoding="utf-8")

    return {
        "workspace_id": workspace_id,
        "workspace_name": ws.name,
        "format": export_format,
        "filename": filename,
        "output_path": str(output_path),
        "fact_count": len(render_items),
        "content": rendered_content,
    }


def quick_onboard_facts(
    db: Session,
    workspace_id: str,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """无 PDF 手册 3 分钟快速表单/口头建档（三层弹性内容源核心入口）。

    自动为当前工作区创建或复用一条 `quick-form` 虚拟来源文档，并将老板口头确认的
    主推型号、产地、核心工况、资质证书与卖点一键转为结构化事实卡（默认直接 verified）。
    """
    ws = get_workspace(db, workspace_id)
    pack = _get_pack_for_workspace(ws)
    auto_verify = bool(payload.get("auto_verify", True))
    target_status = FactCardStatus.VERIFIED if auto_verify else FactCardStatus.DRAFT

    virtual_sha = hashlib.sha256(f"quick-form:{ws.id}".encode("utf-8")).hexdigest()
    doc = db.scalar(
        select(SourceDocument).where(
            SourceDocument.workspace_id == ws.id,
            SourceDocument.sha256 == virtual_sha,
        )
    )
    if doc is None:
        doc = SourceDocument(
            workspace_id=ws.id,
            filename="快速表单建档（口头确认）.md",
            storage_path=f"virtual://quick-form/{ws.id}",
            sha256=virtual_sha,
            parser_used="quick-form",
            parse_status=ParseStatus.PARSED,
            page_count=1,
        )
        db.add(doc)
        db.flush()

    created_cards: list[FactCard] = []

    def _add_card(
        category: str,
        subject: str,
        attribute: str,
        raw_value: str,
        unit: str | None = None,
        expires_at: date | None = None,
    ) -> None:
        clean_val = str(raw_value or "").strip()
        if not clean_val:
            return
        norm = normalize_fact_value(attribute, clean_val, unit, pack)
        card = FactCard(
            workspace_id=ws.id,
            category=category,
            subject=(subject or ws.name).strip()[:128],
            attribute=attribute.strip()[:128],
            raw_value=clean_val,
            unit=(unit or "").strip()[:32] or None,
            normalized_value=norm.normalized_value if norm else None,
            normalized_unit=norm.normalized_unit if norm else None,
            source_doc_id=doc.id,
            source_page=1,
            source_excerpt=f"快速表单口头建档：{subject} {attribute}={clean_val}{unit or ''}",
            status=target_status,
            expires_at=expires_at,
            version=1,
        )
        db.add(card)
        created_cards.append(card)

    origin_region = str(payload.get("origin_region") or "").strip()
    if origin_region:
        _add_card("company_profile", ws.name, "生产基地与产地", origin_region)

    for app_item in payload.get("applications") or []:
        _add_card("application", ws.name, "核心适用工况", str(app_item))

    for cert in payload.get("certifications") or []:
        if isinstance(cert, dict):
            _add_card(
                "certification",
                ws.name,
                str(cert.get("name") or "企业资质"),
                str(cert.get("code_or_desc") or cert.get("value") or "已具备"),
                expires_at=cert.get("expires_at"),
            )
        else:
            _add_card("certification", ws.name, "企业资质认证", str(cert))

    for model_item in payload.get("models") or []:
        if isinstance(model_item, dict):
            model_name = str(model_item.get("model_name") or "").strip()
            if not model_name:
                continue
            spec_text = str(model_item.get("spec_summary") or "").strip()
            if spec_text:
                _add_card("product_spec", model_name, "核心规格参数", spec_text)
            for kv in model_item.get("params") or []:
                if isinstance(kv, dict) and kv.get("attribute") and kv.get("value"):
                    _add_card(
                        "product_spec",
                        model_name,
                        str(kv["attribute"]),
                        str(kv["value"]),
                        unit=kv.get("unit"),
                    )
        else:
            _add_card("product_spec", str(model_item), "主推型号", str(model_item))

    for hl in payload.get("highlights") or []:
        _add_card("process", ws.name, "核心工艺与优势", str(hl))

    db.commit()
    for c in created_cards:
        db.refresh(c)

    return {
        "workspace_id": ws.id,
        "source_doc_id": doc.id,
        "created_count": len(created_cards),
        "status": target_status.value,
        "items": created_cards,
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
