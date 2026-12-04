"""企业文档上传、分段索引与解析子服务（从 fact_service 拆分，保持单文件 <= 500 行）。"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import IndustryPackConfig, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import Entity, EntityRole, FactCard, FactCardStatus, ParseStatus, SourceDocument, Workspace
from app.providers.parse.document_parser import DefaultDocumentParser, DocumentParser, ParsedDocument, ParserDependencyError
from app.providers.parse.fact_extractor import FactExtractor, RuleBasedMockExtractor
from app.services.workspace_service import get_workspace


_TEXT_SNAPSHOT_EXTS = {".txt", ".md", ".html", ".htm", ".json", ".csv", ".xml", ".yaml", ".yml"}


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def excerpt_exists_in_text(excerpt: str | None, source_text: str) -> bool:
    """强校验：source_excerpt 必须在原始文档文本中逐字存在（允许空白折叠）。"""
    norm_ex = _norm_ws(excerpt or "")
    if not norm_ex or not source_text:
        return False
    return norm_ex in _norm_ws(source_text)


def _find_verbatim_line(source_text: str, *tokens: str) -> str | None:
    """在原始文本中定位同时包含关键 token 的真实原句（用于表格行溯源校核）。"""
    clean_tokens = [_norm_ws(t) for t in tokens if _norm_ws(t)]
    if not clean_tokens or not source_text:
        return None
    for raw_line in source_text.splitlines():
        line = _norm_ws(raw_line)
        if not line:
            continue
        if all(tok in line for tok in clean_tokens):
            return line[:500]
    return None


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


def _chunks_sidecar_path(storage_path: str) -> Path:
    return Path(storage_path).with_suffix(".chunks.json")


def _build_chunks_from_parsed(parsed_doc: ParsedDocument) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    idx = 0
    for page in parsed_doc.pages:
        for para in page.paragraphs:
            text = para.strip()
            if not text:
                continue
            idx += 1
            is_heading = len(text) <= 40 and not text.endswith(("。", ".", "；", ";"))
            chunks.append(
                {
                    "chunk_id": f"p{page.page_number}_{idx}",
                    "kind": "heading" if is_heading else "paragraph",
                    "page": page.page_number,
                    "title": text if is_heading else f"第 {page.page_number} 页段落 #{idx}",
                    "text": text,
                }
            )
        for tbl in page.tables:
            idx += 1
            headers = tbl.headers or []
            rows_preview = [" | ".join(r) for r in (tbl.rows or [])[:15]]
            table_text = (" | ".join(headers) + "\n" if headers else "") + "\n".join(rows_preview)
            chunks.append(
                {
                    "chunk_id": f"t{page.page_number}_{tbl.table_index}",
                    "kind": "table",
                    "page": page.page_number,
                    "title": f"第 {page.page_number} 页参数表 #{tbl.table_index}",
                    "headers": headers,
                    "rows": tbl.rows or [],
                    "text": table_text.strip(),
                }
            )
    return chunks


def upload_document(
    db: Session,
    workspace_id: str,
    filename: str,
    content: bytes,
) -> tuple[SourceDocument, bool]:
    """上传原始文档并落盘，按 (workspace_id, sha256) 执行幂等去重。"""
    get_workspace(db, workspace_id)
    fact_cfg = get_config_bundle().settings.fact

    ext = Path(filename).suffix.lower()
    if ext not in {item.lower() for item in fact_cfg.allowed_extensions}:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"不支持的文件格式 '{ext}'，仅允许：{', '.join(fact_cfg.allowed_extensions)}",
            http_status=400,
        )

    max_bytes = fact_cfg.max_upload_size_mb * 1024 * 1024
    if not content:
        raise AppError(code=ErrorCode.VALIDATION_ERROR, message="上传文件内容不能为空", http_status=400)
    if len(content) > max_bytes:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"文件体积超过限制 ({fact_cfg.max_upload_size_mb} MB)",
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

    uploads_root = resolve_project_path(get_config_bundle().settings.paths.uploads_dir)
    ws_dir = uploads_root / workspace_id
    ws_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _sanitize_filename(filename)
    target_path = ws_dir / f"{sha256_hex[:12]}_{safe_name}"
    target_path.write_bytes(content)

    doc = SourceDocument(
        workspace_id=workspace_id,
        filename=Path(filename).name.strip() or safe_name,
        storage_path=str(target_path),
        sha256=sha256_hex,
        parse_status=ParseStatus.PENDING,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc, False


def list_documents(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """查询指定工作区已上传资料列表及关联事实卡数、分段数量。"""
    get_workspace(db, workspace_id)
    docs = list(
        db.scalars(
            select(SourceDocument)
            .where(SourceDocument.workspace_id == workspace_id)
            .order_by(SourceDocument.created_at.desc())
        ).all()
    )
    facts = list(db.scalars(select(FactCard).where(FactCard.workspace_id == workspace_id)).all())
    fact_counts: dict[str, int] = {}
    for item in facts:
        fact_counts[item.source_doc_id] = fact_counts.get(item.source_doc_id, 0) + 1

    result: list[dict[str, Any]] = []
    for doc in docs:
        chunk_count = 0
        sidecar = _chunks_sidecar_path(doc.storage_path)
        if sidecar.exists():
            try:
                chunk_count = len(json.loads(sidecar.read_text(encoding="utf-8")))
            except Exception:
                chunk_count = 0
        result.append(
            {
                "document": doc,
                "fact_count": fact_counts.get(doc.id, 0),
                "chunk_count": chunk_count,
            }
        )
    return result


def get_document_chunks(db: Session, workspace_id: str, document_id: str) -> dict[str, Any]:
    """读取指定已解析文档的分段原文片段与表格索引。"""
    doc = _get_doc_in_workspace(db, workspace_id, document_id)
    sidecar = _chunks_sidecar_path(doc.storage_path)
    chunks: list[dict[str, Any]] = []
    if sidecar.exists():
        try:
            loaded = json.loads(sidecar.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                chunks = loaded
        except Exception:
            chunks = []
    return {
        "document_id": doc.id,
        "filename": doc.filename,
        "parse_status": doc.parse_status.value,
        "page_count": doc.page_count,
        "chunks": chunks,
    }


def _resolve_default_subject(db: Session, ws: Workspace) -> str:
    self_entity = db.scalar(
        select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.SELF)
    )
    return self_entity.name if self_entity else ws.name


def execute_document_parse(
    db: Session,
    workspace_id: str,
    document_id: str,
    parser: DocumentParser | None = None,
    extractor: FactExtractor | None = None,
) -> dict[str, Any]:
    """执行文档结构化解析、保存分段原文片段并抽取候选事实卡入库。"""
    ws = get_workspace(db, workspace_id)
    doc = _get_doc_in_workspace(db, workspace_id, document_id)
    pack = _get_pack_for_workspace(ws)

    file_path = Path(doc.storage_path)
    if not file_path.exists():
        doc.parse_status = ParseStatus.FAILED
        doc.error_msg = f"原始文件不存在: {file_path}"
        db.commit()
        db.refresh(doc)
        raise AppError(code=ErrorCode.RESOURCE_NOT_FOUND, message=doc.error_msg, http_status=404)

    active_parser = parser or DefaultDocumentParser()
    active_extractor = extractor or RuleBasedMockExtractor()

    try:
        parsed_doc = active_parser.parse(file_path)
    except ParserDependencyError as exc:
        doc.parse_status = ParseStatus.FAILED
        doc.error_msg = str(exc)
        db.commit()
        db.refresh(doc)
        raise AppError(code=ErrorCode.CONFIG_ERROR, message=str(exc), http_status=400) from exc
    except Exception as exc:
        doc.parse_status = ParseStatus.FAILED
        doc.error_msg = f"文档解析失败: {exc}"
        db.commit()
        db.refresh(doc)
        raise AppError(code=ErrorCode.INTERNAL_ERROR, message=doc.error_msg, http_status=500) from exc

    # 保存分段索引至同目录 .chunks.json，供左右对照核验台读取
    chunks = _build_chunks_from_parsed(parsed_doc)
    try:
        _chunks_sidecar_path(doc.storage_path).write_text(
            json.dumps(chunks, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass

    default_subject = _resolve_default_subject(db, ws)
    candidates = active_extractor.extract(parsed_doc, pack, default_subject)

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

    # 构建原始文档文本用于入库前 source_excerpt 逐字存在性硬校验
    if file_path.suffix.lower() in _TEXT_SNAPSHOT_EXTS:
        doc_source_text = file_path.read_text(encoding="utf-8", errors="ignore")
    else:
        raw_parts: list[str] = []
        for pg in parsed_doc.pages:
            raw_parts.extend(pg.paragraphs or [])
            for tbl in pg.tables or []:
                if tbl.headers:
                    raw_parts.append(" | ".join(tbl.headers))
                for r in tbl.rows or []:
                    raw_parts.append(" | ".join(r))
        doc_source_text = "\n".join(raw_parts)

    created_facts: list[FactCard] = []
    dropped_unverified_excerpts = 0
    allowed_cats = set(get_config_bundle().settings.fact.allowed_categories)
    for cand in candidates:
        excerpt = (cand.source_excerpt or "").strip()
        if not excerpt_exists_in_text(excerpt, doc_source_text):
            # 表格抽取若拼接了非原文字段，尝试在原文中定位包含 subject+raw_value 的逐字原行；找不到直接丢弃
            matched_line = _find_verbatim_line(doc_source_text, cand.subject, cand.raw_value) or _find_verbatim_line(
                doc_source_text, cand.raw_value
            )
            if matched_line and excerpt_exists_in_text(matched_line, doc_source_text):
                excerpt = matched_line
            else:
                dropped_unverified_excerpts += 1
                continue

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
            source_excerpt=excerpt[:500],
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
        "chunk_count": len(chunks),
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
    """触发文档解析：支持同步执行或投递至 Huey 异步队列。"""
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
