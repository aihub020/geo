"""候选事实卡结构化抽取器（含页码溯源、原文摘录、证书有效期识别与单位自动归一）。

遵循 AGENTS.md 铁律：
- 默认实现 `RuleBasedMockExtractor` 全程本地零费用执行，绝不擅自触发在线 AI 接口；
- 严格区分 `Fe2O3含量（%）` 与 `酸溶铁（mg/kg）`（PITFALLS #2）；
- 目数等非线性参数自动走 `unit_normalizer` 查表/公式归一为微米（PITFALLS #1）。
"""

from __future__ import annotations

import re
from datetime import date
from typing import Protocol

from pydantic import BaseModel

from app.core.config import IndustryPackConfig
from app.judges.unit_normalizer import normalize_fact_value, resolve_key_parameter
from app.providers.parse.document_parser import ParsedDocument, ParsedTable

_SUBJECT_HEADER_KEYWORDS = ("牌号", "型号", "产品名称", "产品型号", "品名", "grade", "model")
_PROCESS_HEADER_KEYWORDS = ("工艺", "加工工艺", "生产工艺", "process")
_HEADER_UNIT_PATTERN = re.compile(r"[（(]([^（）()]+)[)）]\s*$")
_DATE_EXPIRY_PATTERN = re.compile(
    r"(?:有效期至|有效期限|到期日|截止日期|valid\s*(?:until|thru|to)|expires?\s*(?:at|on)?)\s*[:：]?\s*(\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?)",
    re.IGNORECASE,
)
_GENERIC_CERT_PATTERN = re.compile(
    r"\b(?:ISO\s*\d{4,5}(?:[-:]\d{4})?|GB/?T?\s*\d{3,6}(?:[-.]\d{4})?|CE|FDA|UL|RoHS|REACH|SGS|HACCP|GMP|IATF\s*16949)\b"
    r"|(?:高新技术企业|专精特新|实用新型专利|发明专利|涉水批件|SC\s*证|排污许可证|安全生产许可证)"
)
_PRICE_PATTERN = re.compile(
    r"(?:参考价|报价|价格|单价|出厂价|批发价)[：:\s]*([¥￥$]?\s*\d+(?:\.\d+)?(?:\s*[-~至]\s*\d+(?:\.\d+)?)?\s*(?:元|万元|美元)/(?:吨|kg|千克|台|套|件|米|平方米|m2)?|[¥￥$]\s*\d+(?:\.\d+)?(?:\s*[-~至]\s*\d+(?:\.\d+)?)?)"
)
_CASE_PATTERN = re.compile(r"(?:典型案例|客户案例|应用案例|合作项目|成功案例)[：:\s]+([^\n。；;]{8,120})")


class ExtractedFactCandidate(BaseModel):
    """解析阶段抽取出的候选事实卡结构。"""

    category: str
    subject: str
    attribute: str
    raw_value: str
    unit: str | None = None
    normalized_value: float | None = None
    normalized_unit: str | None = None
    source_page: int
    source_excerpt: str
    expires_at: date | None = None


class FactExtractor(Protocol):
    """候选事实卡抽取器协议，支持后续扩展结构化 LLM Provider。"""

    def extract(
        self,
        parsed_doc: ParsedDocument,
        pack: IndustryPackConfig,
        default_subject: str,
    ) -> list[ExtractedFactCandidate]:
        ...


def _parse_cn_date(raw_date: str) -> date | None:
    cleaned = raw_date.strip().replace("年", "-").replace("月", "-").replace("日", "")
    cleaned = cleaned.replace("/", "-").replace(".", "-")
    parts = [p for p in cleaned.split("-") if p]
    if len(parts) != 3:
        return None
    try:
        return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None


def _split_header_and_unit(header: str) -> tuple[str, str | None]:
    cleaned = header.strip()
    match = _HEADER_UNIT_PATTERN.search(cleaned)
    if not match:
        return cleaned, None
    unit_text = match.group(1).strip()
    attr_name = cleaned[: match.start()].strip()
    return attr_name or cleaned, unit_text


def _find_subject_col_index(headers: list[str]) -> int:
    for idx, header in enumerate(headers):
        lowered = header.strip().lower()
        if any(kw in lowered for kw in _SUBJECT_HEADER_KEYWORDS):
            return idx
    return 0


def _infer_unit_from_value(raw_value: str) -> str | None:
    text = raw_value.strip()
    for token in ("μm", "µm", "um", "mm", "mg/kg", "ppm", "mD", "Darcy", "darcy", "目数", "目", "mesh", "%", "％"):
        if token in text:
            return token
    return None


def _extract_from_table(
    table: ParsedTable,
    pack: IndustryPackConfig,
    default_subject: str,
) -> list[ExtractedFactCandidate]:
    results: list[ExtractedFactCandidate] = []
    if not table.headers or not table.rows:
        return results

    subject_col = _find_subject_col_index(table.headers)
    for row in table.rows:
        if not row or all(not cell.strip() for cell in row):
            continue
        subject = row[subject_col].strip() if subject_col < len(row) and row[subject_col].strip() else default_subject
        row_excerpt_parts = [
            f"{table.headers[i]}: {row[i]}"
            for i in range(min(len(table.headers), len(row)))
            if row[i].strip()
        ]
        row_excerpt = f"表{table.table_index} | " + "；".join(row_excerpt_parts)

        for col_idx, raw_header in enumerate(table.headers):
            if col_idx == subject_col or col_idx >= len(row):
                continue
            cell_val = row[col_idx].strip()
            if not cell_val or cell_val in {"-", "--", "/", "N/A"}:
                continue

            attr_raw, header_unit = _split_header_and_unit(raw_header)
            matched_param = resolve_key_parameter(attr_raw, pack)
            canonical_attr = matched_param.name if matched_param else attr_raw

            category = "product_spec"
            if any(kw in attr_raw.lower() for kw in _PROCESS_HEADER_KEYWORDS):
                category = "process"

            unit_to_use = _infer_unit_from_value(cell_val) or header_unit
            # 对混合粒度写法如 "16 μm (800目)" 保留精确值与单位；若是纯数字则使用表头单位
            norm = normalize_fact_value(canonical_attr, cell_val, unit_to_use, pack)

            results.append(
                ExtractedFactCandidate(
                    category=category,
                    subject=subject,
                    attribute=canonical_attr,
                    raw_value=cell_val,
                    unit=unit_to_use,
                    normalized_value=norm.normalized_value,
                    normalized_unit=norm.normalized_unit,
                    source_page=table.page_number,
                    source_excerpt=row_excerpt,
                )
            )
    return results


def _extract_from_paragraph(
    paragraph: str,
    page_number: int,
    pack: IndustryPackConfig,
    default_subject: str,
) -> list[ExtractedFactCandidate]:
    results: list[ExtractedFactCandidate] = []
    seen_keys: set[tuple[str, str, str]] = set()

    expiry_match = _DATE_EXPIRY_PATTERN.search(paragraph)
    detected_expiry = _parse_cn_date(expiry_match.group(1)) if expiry_match else None

    # 1. 识别行业标准与通用认证
    cert_candidates = list(pack.entity_anchors.standards) + [m.group(0).strip() for m in _GENERIC_CERT_PATTERN.finditer(paragraph)]
    for std in cert_candidates:
        if std and std.lower() in paragraph.lower():
            key = ("certification", default_subject, std)
            if key not in seen_keys:
                seen_keys.add(key)
                results.append(
                    ExtractedFactCandidate(
                        category="certification",
                        subject=default_subject,
                        attribute=f"认证与标准({std})",
                        raw_value=std,
                        unit=None,
                        normalized_value=None,
                        normalized_unit=None,
                        source_page=page_number,
                        source_excerpt=paragraph,
                        expires_at=detected_expiry,
                    )
                )

    # 2. 识别 CAS 锚点
    for cas in pack.entity_anchors.cas_numbers:
        if cas.code in paragraph:
            key = ("company_profile", default_subject, f"CAS:{cas.code}")
            if key not in seen_keys:
                seen_keys.add(key)
                results.append(
                    ExtractedFactCandidate(
                        category="company_profile",
                        subject=default_subject,
                        attribute="CAS登记号",
                        raw_value=f"{cas.code} ({cas.label})",
                        unit=None,
                        source_page=page_number,
                        source_excerpt=paragraph,
                    )
                )

    # 3. 识别核心产地
    for origin in pack.entity_anchors.major_origins:
        if origin in paragraph:
            key = ("company_profile", default_subject, f"origin:{origin}")
            if key not in seen_keys:
                seen_keys.add(key)
                results.append(
                    ExtractedFactCandidate(
                        category="company_profile",
                        subject=default_subject,
                        attribute="矿源/生产基地",
                        raw_value=origin,
                        unit=None,
                        source_page=page_number,
                        source_excerpt=paragraph,
                    )
                )

    # 4. 识别键值对样式文本中的核心物理指标及通用量化参数
    kv_pattern = re.compile(r"([A-Za-z0-9\u4e00-\u9fff]{2,16})\s*[:：]\s*([^\s；;，,。]+(?:\s*(?:μm|µm|um|mm|cm|m|mg/kg|ppm|mD|Darcy|darcy|目数|目|mesh|%|％|℃|°C|MPa|kW|V|Hz|rpm|kg|t/h|L/min))?)")
    for attr_raw, val_raw in kv_pattern.findall(paragraph):
        matched_param = resolve_key_parameter(attr_raw, pack)
        has_digit = bool(re.search(r"\d", val_raw))
        if not matched_param and not has_digit:
            continue
        attr_name = matched_param.name if matched_param else attr_raw.strip()
        unit_hint = _infer_unit_from_value(val_raw)
        norm = normalize_fact_value(attr_name, val_raw, unit_hint, pack)
        key = ("product_spec", default_subject, f"{attr_name}:{val_raw}")
        if key not in seen_keys:
            seen_keys.add(key)
            results.append(
                ExtractedFactCandidate(
                    category="product_spec",
                    subject=default_subject,
                    attribute=attr_name,
                    raw_value=val_raw.strip(),
                    unit=unit_hint,
                    normalized_value=norm.normalized_value,
                    normalized_unit=norm.normalized_unit,
                    source_page=page_number,
                    source_excerpt=paragraph,
                )
            )

    # 5. 识别价格区间与典型应用案例
    for pm in _PRICE_PATTERN.finditer(paragraph):
        pval = pm.group(1).strip()
        key = ("product_spec", default_subject, f"参考价格:{pval}")
        if key not in seen_keys:
            seen_keys.add(key)
            results.append(
                ExtractedFactCandidate(
                    category="product_spec",
                    subject=default_subject,
                    attribute="参考价格区间",
                    raw_value=pval,
                    source_page=page_number,
                    source_excerpt=paragraph,
                )
            )

    for cm in _CASE_PATTERN.finditer(paragraph):
        cval = cm.group(1).strip()
        key = ("case_study", default_subject, cval[:40])
        if key not in seen_keys:
            seen_keys.add(key)
            results.append(
                ExtractedFactCandidate(
                    category="case_study",
                    subject=default_subject,
                    attribute="客户应用案例",
                    raw_value=cval,
                    source_page=page_number,
                    source_excerpt=paragraph,
                )
            )

    return results


class RuleBasedMockExtractor:
    """零费用离线结构化事实抽取器（结合行业包规则与参数表对齐）。"""

    def extract(
        self,
        parsed_doc: ParsedDocument,
        pack: IndustryPackConfig,
        default_subject: str,
    ) -> list[ExtractedFactCandidate]:
        candidates: list[ExtractedFactCandidate] = []
        for page in parsed_doc.pages:
            for table in page.tables:
                candidates.extend(_extract_from_table(table, pack, default_subject))
            for para in page.paragraphs:
                candidates.extend(
                    _extract_from_paragraph(para, page.page_number, pack, default_subject)
                )
        return candidates
