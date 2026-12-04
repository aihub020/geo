"""阶段 0 企业产品手册与参数表解析探针模块。

1. 若 data/sample_docs/ 为空，根据当前配置的行业知识包自动生成模拟企业技术参数表 (.docx)，确保表格结构化抽取链路 100% 可验证；
2. 若目录中放入了真实 .docx 或 .pdf 画册，则自动调用 python-docx / Docling 执行解析并统计耗时与提取行数。
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any

from docx import Document
from pydantic import BaseModel, Field

from app.core.config import get_config_bundle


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


def _select_sample_pack(industry_pack: str | None = None):
    packs = get_config_bundle().industry_packs
    if industry_pack and industry_pack in packs:
        return packs[industry_pack]
    for pack in packs.values():
        if pack.benchmark_enterprise is not None:
            return pack
    return next(iter(packs.values()))


def _format_unit_label(unit: str) -> str:
    return "Darcy" if unit.lower() == "darcy" else unit


def ensure_synthetic_industrial_sample(sample_dir: Path, industry_pack: str | None = None) -> Path:
    """当尚无真实客户资料时，按行业知识包生成标准模拟产品规格书（用于验证表格参数抽取）。"""
    sample_dir.mkdir(parents=True, exist_ok=True)
    pack = _select_sample_pack(industry_pack)
    target_path = sample_dir / f"simulated_{pack.pack_id}_datasheet.docx"
    if target_path.exists():
        return target_path

    standards = " / ".join(pack.entity_anchors.standards[:3]) or "ISO 9001"
    key_params = pack.units.key_parameters[:8]

    doc = Document()
    doc.add_heading(f"【模拟内测样本】{pack.name}技术规格书", level=1)
    doc.add_paragraph(
        "声明：本文件为阶段 0 系统自检生成的模拟工业产品参数样本（非真实客户私密资料），"
        "用于验证多牌号参数表格与核心工艺指标的结构化解析。"
    )
    doc.add_paragraph(f"执行标准与质量体系：{standards}。")

    headers = ["产品牌号", "加工工艺", *[f"{kp.name} ({_format_unit_label(kp.canonical_unit)})" for kp in key_params]]
    table = doc.add_table(rows=1, cols=len(headers))
    for idx, text in enumerate(headers):
        table.rows[0].cells[idx].text = text

    processes = pack.seed_keywords.processes or ["标准加工", "精密提纯", "高温处理", "精细分级"]
    for row_idx in range(4):
        grade = f"STD-{(row_idx + 1) * 100}"
        proc = processes[row_idx % len(processes)]
        row_vals = [grade, proc]
        for col_idx, kp in enumerate(key_params):
            val = round(0.5 + (row_idx + 1) * 0.6 + col_idx * 0.25, 2)
            row_vals.append(str(val))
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


def probe_sample_documents(sample_dir: Path, industry_pack: str | None = None) -> list[DocumentProbeResult]:
    """扫描 sample_dir 下的文档；若尚无真实客户画册则自动按行业包生成模拟规格书并完成解析验证。"""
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
        syn_path = ensure_synthetic_industrial_sample(sample_dir, industry_pack=industry_pack)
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
