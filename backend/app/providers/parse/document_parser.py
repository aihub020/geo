"""企业资料文档解析适配器（支持 python-docx、Docling + RapidOCR、Markdown/TXT）。

严格遵循：
- 保留 1-indexed 页码与逐字原文摘录，支撑事实卡溯源；
- PDF 解析优先使用 Docling + RapidOCR（启用表格结构识别与扫描件 OCR）；
- 当环境未安装重型可选依赖 docling 时抛出明确提示，不静默返回假数据。
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

import httpx
from docx import Document as DocxDocument
from docx.oxml.ns import qn
from pydantic import BaseModel, Field

from app.core.config import get_config_bundle


class ParserDependencyError(RuntimeError):
    """缺少重型按需解析依赖（如 docling / rapidocr-onnxruntime）时抛出。"""


class ParsedTable(BaseModel):
    """解析提取的结构化表格。"""

    table_index: int
    page_number: int = 1
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class ParsedPage(BaseModel):
    """按页聚合的文档文本与表格片段。"""

    page_number: int
    paragraphs: list[str] = Field(default_factory=list)
    tables: list[ParsedTable] = Field(default_factory=list)


class ParsedDocument(BaseModel):
    """文档统一解析结果模型。"""

    filename: str
    parser_used: str
    page_count: int
    pages: list[ParsedPage] = Field(default_factory=list)


class DocumentParser(Protocol):
    """文档解析器协议，便于测试环境注入 MockParser。"""

    def parse(self, file_path: Path) -> ParsedDocument:
        ...


def _paragraph_has_page_break(paragraph: object) -> bool:
    """检测 Word 段落 XML 中是否包含显式分页符或分节渲染分页符。"""
    p_elem = getattr(paragraph, "_p", None)
    if p_elem is None:
        return False
    for br in p_elem.iter(qn("w:br")):
        if br.get(qn("w:type")) == "page":
            return True
    for _ in p_elem.iter(qn("w:lastRenderedPageBreak")):
        return True
    return False


def _ensure_page(pages_map: dict[int, ParsedPage], page_number: int) -> ParsedPage:
    if page_number not in pages_map:
        pages_map[page_number] = ParsedPage(page_number=page_number)
    return pages_map[page_number]


def parse_docx_document(file_path: Path) -> ParsedDocument:
    """使用 python-docx 解析 Word 手册/参数表，支持分页符页码追踪。"""
    doc = DocxDocument(str(file_path))
    pages_map: dict[int, ParsedPage] = {1: ParsedPage(page_number=1)}
    current_page = 1
    table_seq = 0

    body = doc.element.body
    para_lookup = {p._p: p for p in doc.paragraphs}
    table_lookup = {t._tbl: t for t in doc.tables}

    for child in body:
        if child in para_lookup:
            para = para_lookup[child]
            if _paragraph_has_page_break(para) and (
                pages_map[current_page].paragraphs or pages_map[current_page].tables
            ):
                current_page += 1
                _ensure_page(pages_map, current_page)
            text = para.text.strip()
            if text:
                _ensure_page(pages_map, current_page).paragraphs.append(text)
        elif child in table_lookup:
            tbl = table_lookup[child]
            matrix = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
            if not matrix:
                continue
            table_seq += 1
            _ensure_page(pages_map, current_page).tables.append(
                ParsedTable(
                    table_index=table_seq,
                    page_number=current_page,
                    headers=matrix[0],
                    rows=matrix[1:],
                )
            )

    pages = [pages_map[idx] for idx in sorted(pages_map.keys())]
    return ParsedDocument(
        filename=file_path.name,
        parser_used="python-docx",
        page_count=len(pages),
        pages=pages,
    )


def _parse_markdown_tables(text: str, page_number: int, start_table_idx: int) -> tuple[list[str], list[ParsedTable]]:
    """从纯文本/Markdown 片段中分离普通段落与 Markdown 表格。"""
    lines = text.splitlines()
    paragraphs: list[str] = []
    tables: list[ParsedTable] = []
    table_idx = start_table_idx

    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if line.startswith("|") and line.endswith("|") and idx + 1 < len(lines):
            next_line = lines[idx + 1].strip()
            if re.match(r"^\|[\s:\-\|]+\|$", next_line):
                headers = [cell.strip() for cell in line.strip("|").split("|")]
                rows: list[list[str]] = []
                idx += 2
                while idx < len(lines):
                    row_line = lines[idx].strip()
                    if not (row_line.startswith("|") and row_line.endswith("|")):
                        break
                    rows.append([cell.strip() for cell in row_line.strip("|").split("|")])
                    idx += 1
                table_idx += 1
                tables.append(
                    ParsedTable(
                        table_index=table_idx,
                        page_number=page_number,
                        headers=headers,
                        rows=rows,
                    )
                )
                continue
        if line:
            paragraphs.append(line)
        idx += 1

    return paragraphs, tables


def parse_text_document(file_path: Path) -> ParsedDocument:
    """解析 TXT / Markdown 文本资料，支持 \\f 分页符与 Markdown 参数表格。"""
    content = file_path.read_text(encoding="utf-8")
    raw_pages = content.split("\f") if "\f" in content else [content]
    pages: list[ParsedPage] = []
    table_seq = 0
    for page_no, chunk in enumerate(raw_pages, start=1):
        paragraphs, tables = _parse_markdown_tables(chunk, page_no, table_seq)
        table_seq += len(tables)
        pages.append(ParsedPage(page_number=page_no, paragraphs=paragraphs, tables=tables))

    return ParsedDocument(
        filename=file_path.name,
        parser_used="markdown-text",
        page_count=max(len(pages), 1),
        pages=pages,
    )


def parse_pdf_with_docling(file_path: Path) -> ParsedDocument:
    """使用 Docling + RapidOCR 解析 PDF 画册与扫描检测报告（含真实页码与表格）。"""
    try:
        from docling.datamodel.base_models import InputFormat  # type: ignore[import-not-found]
        from docling.datamodel.pipeline_options import (  # type: ignore[import-not-found]
            PdfPipelineOptions,
            RapidOcrOptions,
        )
        from docling.document_converter import (  # type: ignore[import-not-found]
            DocumentConverter,
            PdfFormatOption,
        )
    except ImportError as exc:
        raise ParserDependencyError(
            "当前环境未安装重型 PDF/OCR 解析依赖（docling / rapidocr-onnxruntime）。"
            "请执行 `pip install docling rapidocr-onnxruntime` 后再解析 PDF 文件，"
            "或先上传 .docx / .md / .txt 格式企业规格书。"
        ) from exc

    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = True
    pipeline_options.do_table_structure = True
    pipeline_options.ocr_options = RapidOcrOptions()

    converter = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
        }
    )
    conv_res = converter.convert(str(file_path))
    doc = conv_res.document

    pages_map: dict[int, ParsedPage] = {}

    for text_item in getattr(doc, "texts", []):
        raw_text = (getattr(text_item, "text", "") or "").strip()
        if not raw_text:
            continue
        prov = getattr(text_item, "prov", None) or []
        page_no = int(getattr(prov[0], "page_no", 1)) if prov else 1
        _ensure_page(pages_map, page_no).paragraphs.append(raw_text)

    for t_idx, tbl in enumerate(getattr(doc, "tables", []), start=1):
        prov = getattr(tbl, "prov", None) or []
        page_no = int(getattr(prov[0], "page_no", 1)) if prov else 1
        df = tbl.export_to_dataframe()
        headers = [str(col).strip() for col in df.columns.tolist()]
        rows = [[str(cell).strip() for cell in row] for row in df.values.tolist()]
        _ensure_page(pages_map, page_no).tables.append(
            ParsedTable(
                table_index=t_idx,
                page_number=page_no,
                headers=headers,
                rows=rows,
            )
        )

    if not pages_map:
        md_text = doc.export_to_markdown()
        paragraphs, tables = _parse_markdown_tables(md_text, 1, 0)
        pages_map[1] = ParsedPage(page_number=1, paragraphs=paragraphs, tables=tables)

    total_pages = max(
        len(getattr(doc, "pages", {}) or {}),
        max(pages_map.keys(), default=1),
    )
    for page_no in range(1, total_pages + 1):
        _ensure_page(pages_map, page_no)

    return ParsedDocument(
        filename=file_path.name,
        parser_used="docling+rapidocr",
        page_count=total_pages,
        pages=[pages_map[idx] for idx in sorted(pages_map.keys())],
    )


def parse_pdf_with_mineru(
    file_path: Path,
    *,
    backend: str = "pipeline",
    api_url: str = "",
) -> ParsedDocument:
    """使用 MinerU（OpenDataLab）高精度解析中文双栏工业画册、跨页表格与盖章扫描件。

    支持双模式：
    1. 远程/本地 MinerU HTTP API（配置 fact.mineru_api_url 时零显存占用）；
    2. 本地 CLI（mineru / magic-pdf，默认使用 pipeline 轻量模式适配 4GB 显存）。
    """
    clean_api = (api_url or "").strip().rstrip("/")
    if clean_api:
        try:
            with file_path.open("rb") as fp:
                resp = httpx.post(
                    f"{clean_api}/file_parse",
                    files={"files": (file_path.name, fp, "application/pdf")},
                    data={"backend": backend},
                    timeout=180.0,
                )
            resp.raise_for_status()
            payload = resp.json()
            md_text = str(
                payload.get("markdown")
                or payload.get("md_content")
                or (payload.get("results") or {}).get(file_path.stem, {}).get("md_content")
                or ""
            ).strip()
            if md_text:
                raw_pages = md_text.split("\f") if "\f" in md_text else [md_text]
                pages: list[ParsedPage] = []
                table_seq = 0
                for pno, chunk in enumerate(raw_pages, start=1):
                    paras, tbls = _parse_markdown_tables(chunk, pno, table_seq)
                    table_seq += len(tbls)
                    pages.append(ParsedPage(page_number=pno, paragraphs=paras, tables=tbls))
                return ParsedDocument(
                    filename=file_path.name,
                    parser_used="mineru-api",
                    page_count=max(len(pages), 1),
                    pages=pages,
                )
        except Exception as exc:
            raise ParserDependencyError(f"MinerU 远程解析服务调用失败：{exc}") from exc

    cli_bin = shutil.which("mineru") or shutil.which("magic-pdf")
    if not cli_bin:
        raise ParserDependencyError(
            "当前环境未安装 MinerU（mineru / magic-pdf），也未配置 fact.mineru_api_url。"
            "可执行 `pip install -U mineru` 启用中文工业画册高精度解析。"
        )

    with tempfile.TemporaryDirectory(prefix="geo_mineru_") as tmp_dir:
        out_dir = Path(tmp_dir)
        cmd = (
            [cli_bin, "-p", str(file_path), "-o", str(out_dir), "-b", backend]
            if Path(cli_bin).stem.lower() == "mineru"
            else [cli_bin, "-p", str(file_path), "-o", str(out_dir), "-m", "auto"]
        )
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            raise ParserDependencyError(
                f"MinerU 解析进程异常退出（code={proc.returncode}）：{(proc.stderr or proc.stdout)[-300:]}"
            )
        md_files = sorted(out_dir.rglob("*.md"))
        if not md_files:
            raise ParserDependencyError("MinerU 执行完成但未产出 Markdown 解析结果")
        md_text = md_files[0].read_text(encoding="utf-8", errors="ignore")
        raw_pages = md_text.split("\f") if "\f" in md_text else [md_text]
        pages = []
        table_seq = 0
        for pno, chunk in enumerate(raw_pages, start=1):
            paras, tbls = _parse_markdown_tables(chunk, pno, table_seq)
            table_seq += len(tbls)
            pages.append(ParsedPage(page_number=pno, paragraphs=paras, tables=tbls))
        return ParsedDocument(
            filename=file_path.name,
            parser_used=f"mineru-{backend}",
            page_count=max(len(pages), 1),
            pages=pages,
        )


def _ocr_pdf_page_with_rapidocr(page: object) -> list[str]:
    """当 PDF 单页纯文本过少时，使用 RapidOCR 对渲染页面图像进行扫描件文字识别。"""
    try:
        import io
        from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]
    except ImportError:
        return []

    try:
        rendered = page.to_image(resolution=150)  # type: ignore[attr-defined]
        pil_img = getattr(rendered, "original", None)
        if pil_img is None:
            return []
        buf = io.BytesIO()
        pil_img.save(buf, format="PNG")
        ocr_engine = RapidOCR()
        result, _ = ocr_engine(buf.getvalue())
    except Exception:
        return []

    if not result:
        return []
    lines: list[str] = []
    for item in result:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            txt = str(item[1] or "").strip()
            if txt:
                lines.append(txt)
    return lines


def parse_pdf_with_pdfplumber(file_path: Path) -> ParsedDocument:
    """使用 pdfplumber + RapidOCR 解析 PDF（提取文本与原生表格，扫描页自动 OCR）。"""
    try:
        import pdfplumber  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ParserDependencyError(
            "当前环境未安装 pdfplumber，无法解析 PDF 文件。"
        ) from exc

    pages: list[ParsedPage] = []
    table_seq = 0
    used_ocr = False

    with pdfplumber.open(str(file_path)) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            raw_text = (page.extract_text() or "").strip()
            paragraphs = [line.strip() for line in raw_text.splitlines() if line.strip()]

            tables: list[ParsedTable] = []
            for raw_tbl in page.extract_tables() or []:
                norm_rows = [
                    [("" if cell is None else str(cell)).strip().replace("\n", " ") for cell in row]
                    for row in raw_tbl
                    if row and any((cell or "").strip() for cell in row)
                ]
                if not norm_rows:
                    continue
                table_seq += 1
                tables.append(
                    ParsedTable(
                        table_index=table_seq,
                        page_number=pno,
                        headers=norm_rows[0],
                        rows=norm_rows[1:],
                    )
                )

            # 纯文本过少且无原生表格时，自动触发 RapidOCR 识别扫描件文字
            if len(raw_text) < 20 and not tables:
                ocr_lines = _ocr_pdf_page_with_rapidocr(page)
                if ocr_lines:
                    used_ocr = True
                    paragraphs.extend(ocr_lines)

            pages.append(ParsedPage(page_number=pno, paragraphs=paragraphs, tables=tables))

    if not pages:
        pages = [ParsedPage(page_number=1)]

    return ParsedDocument(
        filename=file_path.name,
        parser_used="pdfplumber+rapidocr" if used_ocr else "pdfplumber",
        page_count=len(pages),
        pages=pages,
    )


class DefaultDocumentParser:
    """默认文档解析器路由器：按配置优先级分发到 MinerU / Docling / pdfplumber+RapidOCR。"""

    def parse(self, file_path: Path) -> ParsedDocument:
        suffix = file_path.suffix.lower()
        if suffix == ".docx":
            return parse_docx_document(file_path)
        if suffix == ".pdf":
            fact_cfg = get_config_bundle().settings.fact
            errors: list[str] = []
            for engine in fact_cfg.pdf_parser_priority:
                eng = engine.strip().lower()
                try:
                    if eng == "mineru":
                        return parse_pdf_with_mineru(
                            file_path,
                            backend=fact_cfg.mineru_backend,
                            api_url=fact_cfg.mineru_api_url,
                        )
                    if eng == "docling":
                        return parse_pdf_with_docling(file_path)
                    if eng == "pdfplumber":
                        return parse_pdf_with_pdfplumber(file_path)
                except ParserDependencyError as exc:
                    errors.append(f"[{eng}] {exc}")

            # 兜底：当 MinerU / Docling 未安装时自动使用内置 pdfplumber + RapidOCR
            try:
                return parse_pdf_with_pdfplumber(file_path)
            except ParserDependencyError as exc:
                errors.append(f"[pdfplumber] {exc}")

            raise ParserDependencyError(
                "所有已配置的 PDF 解析引擎均暂未就绪：" + "；".join(errors)
                + "（可直接先上传 .docx / .md / .txt，或使用无手册快速建档）"
            )
        if suffix in {".txt", ".md"}:
            return parse_text_document(file_path)
        raise ValueError(f"不支持的文档格式: {suffix}")
