"""阶段 0 企业产品手册与参数表解析探针模块。

针对当前尚未接入真实硅藻土客户 PDF 画册的情况：
1. 若 data/sample_docs/ 为空，自动生成一份贴合硅藻土国标（JC/T 414-2017 / GB 14936）的模拟企业技术参数表 (.docx)，确保表格结构化抽取链路 100% 可验证；
2. 若目录中放入了真实 .docx 或 .pdf 画册，则自动调用 python-docx / Docling 执行解析并统计耗时与提取行数。
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any

from docx import Document
from pydantic import BaseModel, Field


class ParsedTableSummary(BaseModel):
    table_index: int
    headers: list[str]
    rows: list[list[str]]


class DocumentProbeResult(BaseModel):
    filename: str
    sha256: str
    is_synthetic_sample: bool
    parser_used: str
    status: LiteralStatus = "parsed"
    elapsed_ms: int
    paragraph_count: int = 0
    table_count: int = 0
    extracted_tables: list[ParsedTableSummary] = Field(default_factory=list)
    text_preview: str = ""
    note: str = ""


LiteralStatus = str  # 'parsed' | 'skipped_missing_dep' | 'failed'


def ensure_synthetic_diatomite_sample(sample_dir: Path) -> Path:
    """当尚无真实客户资料时，生成一份标准模拟硅藻土产品规格书（用于验证表格参数抽取）。"""
    sample_dir.mkdir(parents=True, exist_ok=True)
    target_path = sample_dir / "simulated_diatomite_datasheet.docx"
    if target_path.exists():
        return target_path

    doc = Document()
    doc.add_heading("【模拟内测样本】长白精制硅藻土助滤剂与功能填料技术规格书", level=1)
    doc.add_paragraph(
        "声明：本文件为阶段 0 系统自检生成的模拟工业产品参数样本（非真实客户私密资料），"
        "用于验证多牌号参数表格、渗透率（Darcy）、目数/粒径、全铁与酸溶铁指标的结构化解析。"
    )
    doc.add_paragraph(
        "执行标准：JC/T 414-2017《硅藻土助滤剂》、GB 14936-2012《食品安全国家标准 硅藻土》；"
        "质量体系：ISO 9001 / ISO 22000 / 涉水产品卫生许可批件。"
    )

    table = doc.add_table(rows=1, cols=8)
    headers = [
        "产品牌号",
        "加工工艺",
        "渗透率 (Darcy)",
        "中位径 D50 (μm) / 目数",
        "SiO2含量 (%)",
        "白度 (%)",
        "Fe2O3含量 (%)",
        "酸溶铁 (mg/kg)",
    ]
    for idx, text in enumerate(headers):
        table.rows[0].cells[idx].text = text

    sample_rows = [
        ["CD-100", "煅烧提纯", "0.18", "16 μm (800目)", "90.5", "86.0", "1.20", "25"],
        ["CD-300", "助熔煅烧", "1.15", "45 μm (325目)", "91.2", "90.5", "1.10", "22"],
        ["CD-500", "高温助熔煅烧", "2.80", "63 μm (250目)", "91.8", "92.0", "1.05", "18"],
        ["SF-600", "精细气流分级", "0.08", "10 μm (1250目)", "92.4", "93.5", "0.95", "15"],
    ]
    for row_vals in sample_rows:
        cells = table.add_row().cells
        for idx, val in enumerate(row_vals):
            cells[idx].text = val

    doc.save(str(target_path))
    return target_path


def _parse_docx_file(file_path: Path, is_synthetic: bool) -> DocumentProbeResult:
    started = time.perf_counter()
    raw_bytes = file_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()

    doc = Document(str(file_path))
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    extracted_tables: list[ParsedTableSummary] = []
    for t_idx, tbl in enumerate(doc.tables, start=1):
        matrix = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
        if not matrix:
            continue
        extracted_tables.append(
            ParsedTableSummary(
                table_index=t_idx,
                headers=matrix[0],
                rows=matrix[1:],
            )
        )

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return DocumentProbeResult(
        filename=file_path.name,
        sha256=sha256,
        is_synthetic_sample=is_synthetic,
        parser_used="python-docx",
        status="parsed",
        elapsed_ms=elapsed_ms,
        paragraph_count=len(paragraphs),
        table_count=len(extracted_tables),
        extracted_tables=extracted_tables,
        text_preview=" | ".join(paragraphs[:2])[:300],
        note="Word 参数表结构化解析成功",
    )


def _parse_pdf_file(file_path: Path) -> DocumentProbeResult:
    started = time.perf_counter()
    sha256 = hashlib.sha256(file_path.read_bytes()).hexdigest()
    try:
        from docling.document_converter import DocumentConverter  # type: ignore[import-not-found]
    except ImportError:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return DocumentProbeResult(
            filename=file_path.name,
            sha256=sha256,
            is_synthetic_sample=False,
            parser_used="docling (未安装按需依赖)",
            status="skipped_missing_dep",
            elapsed_ms=elapsed_ms,
            note="检测到真实 PDF 文件；进入 T-04 或需测试扫描画册时执行 pip install docling rapidocr-onnxruntime 即可启用深度解析。",
        )

    converter = DocumentConverter()
    conv_res = converter.convert(str(file_path))
    md_text = conv_res.document.export_to_markdown()
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return DocumentProbeResult(
        filename=file_path.name,
        sha256=sha256,
        is_synthetic_sample=False,
        parser_used="docling",
        status="parsed",
        elapsed_ms=elapsed_ms,
        paragraph_count=len([ln for ln in md_text.splitlines() if ln.strip()]),
        table_count=len(getattr(conv_res.document, "tables", [])),
        text_preview=md_text[:300].replace("\n", " "),
        note="Docling PDF 结构化解析成功",
    )


def probe_sample_documents(sample_dir: Path) -> list[DocumentProbeResult]:
    """扫描 sample_dir 下的文档；若尚无真实客户画册则自动生成模拟硅藻土规格书并完成解析验证。"""
    sample_dir.mkdir(parents=True, exist_ok=True)
    real_files = [
        p
        for p in sorted(sample_dir.iterdir())
        if p.is_file()
        and p.suffix.lower() in {".pdf", ".docx"}
        and not p.name.startswith("simulated_")
    ]

    results: list[DocumentProbeResult] = []
    if not real_files:
        syn_path = ensure_synthetic_diatomite_sample(sample_dir)
        results.append(_parse_docx_file(syn_path, is_synthetic=True))
        return results

    for file_path in real_files:
        if file_path.suffix.lower() == ".docx":
            results.append(_parse_docx_file(file_path, is_synthetic=False))
        elif file_path.suffix.lower() == ".pdf":
            results.append(_parse_pdf_file(file_path))
    return results


def dump_parsed_docs_fixture(results: list[DocumentProbeResult], output_path: Path) -> dict[str, Any]:
    """保存文档解析实测夹具 JSON。"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"documents": [r.model_dump() for r in results]}
    output_path.write_text(
        __import__("json").dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return payload
