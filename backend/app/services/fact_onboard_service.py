"""客户事实确认单导出与无手册 3 分钟快速表单建档子服务（从 fact_service 拆分）。"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import FactCard, FactCardStatus, ParseStatus, SourceDocument
from app.judges.unit_normalizer import normalize_fact_value
from app.services.fact_doc_service import _get_pack_for_workspace
from app.services.workspace_service import get_workspace

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"


def export_signoff_sheet(
    db: Session,
    workspace_id: str,
    export_format: Literal["html", "markdown"] = "html",
) -> dict[str, Any]:
    """导出《客户事实确认单》（强制仅含 verified 与 client_signed 事实卡）。"""
    from app.services.fact_service import CATEGORY_LABELS, STATUS_LABELS, sync_expired_fact_cards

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
    """无 PDF 手册 3 分钟快速表单/口头建档（物理锁定为 DRAFT，真实落盘 Markdown 原文快照）。"""
    ws = get_workspace(db, workspace_id)
    pack = _get_pack_for_workspace(ws)
    # 事实卡写入硬锁：所有非人工核验接口写入的事实卡一律物理锁定为 DRAFT
    target_status = FactCardStatus.DRAFT

    pending_rows: list[dict[str, Any]] = []

    def _queue_card(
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
        clean_subj = (subject or ws.name).strip()[:128]
        clean_attr = attribute.strip()[:128]
        clean_unit = (unit or "").strip()[:32] or None
        excerpt = f"快速表单建档：{clean_subj} {clean_attr}={clean_val}{clean_unit or ''}"
        pending_rows.append(
            {
                "category": category,
                "subject": clean_subj,
                "attribute": clean_attr,
                "raw_value": clean_val,
                "unit": clean_unit,
                "expires_at": expires_at,
                "source_excerpt": excerpt,
            }
        )

    origin_region = str(payload.get("origin_region") or "").strip()
    if origin_region:
        _queue_card("company_profile", ws.name, "生产基地与产地", origin_region)

    for app_item in payload.get("applications") or []:
        _queue_card("application", ws.name, "核心适用工况", str(app_item))

    for cert in payload.get("certifications") or []:
        if isinstance(cert, dict):
            _queue_card(
                "certification",
                ws.name,
                str(cert.get("name") or "企业资质"),
                str(cert.get("code_or_desc") or cert.get("value") or "已具备"),
                expires_at=cert.get("expires_at"),
            )
        else:
            _queue_card("certification", ws.name, "企业资质认证", str(cert))

    for model_item in payload.get("models") or []:
        if isinstance(model_item, dict):
            model_name = str(model_item.get("model_name") or "").strip()
            if not model_name:
                continue
            spec_text = str(model_item.get("spec_summary") or "").strip()
            if spec_text:
                _queue_card("product_spec", model_name, "核心规格参数", spec_text)
            for kv in model_item.get("params") or []:
                if isinstance(kv, dict) and kv.get("attribute") and kv.get("value"):
                    _queue_card(
                        "product_spec",
                        model_name,
                        str(kv["attribute"]),
                        str(kv["value"]),
                        unit=kv.get("unit"),
                    )
        else:
            _queue_card("product_spec", str(model_item), "主推型号", str(model_item))

    for hl in payload.get("highlights") or []:
        _queue_card("process", ws.name, "核心工艺与优势", str(hl))

    # 真实落盘至 uploads/<workspace_id>/quick_onboard.md，彻底废除 virtual:// 伪路径
    uploads_root = resolve_project_path(get_config_bundle().settings.paths.uploads_dir)
    ws_dir = uploads_root / ws.id
    ws_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = ws_dir / "quick_onboard.md"
    existing_text = snapshot_path.read_text(encoding="utf-8") if snapshot_path.exists() else f"# {ws.name} 快速建档原始记录\n\n"
    new_lines = "\n".join(f"- {row['source_excerpt']}" for row in pending_rows)
    updated_text = existing_text.rstrip() + "\n" + new_lines + "\n"
    snapshot_path.write_text(updated_text, encoding="utf-8")

    form_sha = hashlib.sha256(f"quick-form:{ws.id}".encode("utf-8")).hexdigest()
    doc = db.scalar(
        select(SourceDocument).where(
            SourceDocument.workspace_id == ws.id,
            SourceDocument.sha256 == form_sha,
        )
    )
    if doc is None:
        doc = SourceDocument(
            workspace_id=ws.id,
            filename="快速表单建档（口头确认）.md",
            storage_path=str(snapshot_path),
            sha256=form_sha,
            parser_used="quick-form",
            parse_status=ParseStatus.PARSED,
            page_count=1,
        )
        db.add(doc)
        db.flush()
    else:
        doc.storage_path = str(snapshot_path)
        doc.parse_status = ParseStatus.PARSED

    created_cards: list[FactCard] = []
    for row in pending_rows:
        norm = normalize_fact_value(row["attribute"], row["raw_value"], row["unit"], pack)
        card = FactCard(
            workspace_id=ws.id,
            category=row["category"],
            subject=row["subject"],
            attribute=row["attribute"],
            raw_value=row["raw_value"],
            unit=row["unit"],
            normalized_value=norm.normalized_value if norm else None,
            normalized_unit=norm.normalized_unit if norm else None,
            source_doc_id=doc.id,
            source_page=1,
            source_excerpt=row["source_excerpt"],
            status=target_status,
            expires_at=row["expires_at"],
            version=1,
        )
        db.add(card)
        created_cards.append(card)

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
