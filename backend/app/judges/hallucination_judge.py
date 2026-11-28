"""AI 幻觉与数值参数声明比对引擎（只认已核验/签收事实卡，全跨行业通用）。

严格遵循 docs/SPEC.md 3.5 节与 docs/PITFALLS.md #1 #2：
1. 仅允许 status in ('verified', 'client_signed') 且未过期的事实卡参与比对；
2. 全部声明抽取基于行业包 pack.units.key_parameters 动态构建，零行业硬编码；
3. 单位归一、目数非线性换算及 Fe2O3/酸溶铁隔离全部委托 unit_normalizer.py 执行；
4. 事实卡未覆盖与 unparseable 不误报为幻觉。
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from app.core.config import IndustryPackConfig
from app.judges.unit_normalizer import (
    UNIT_ALIAS_MAP,
    compare_numeric_values,
    resolve_key_parameter,
)

_ALLOWED_FACT_STATUSES = frozenset({"verified", "client_signed"})

_CLAIM_VALUE_UNIT_RE = re.compile(
    r"^\s*(?:[:：约为达控制在到不高于低于大于小于约等于]+)?\s*"
    r"([+-]?\d+(?:\.\d+)?)\s*"
    r"(%|％|ppm|mg/kg|mg/g|g/kg|g/cm[³3\^3]*|m[²2\^2]*/g|μm|µm|um|mm|nm|mD|Darcy|darcy|mesh|目数|目|达西|毫达西|微米|℃|°C|白度)?"
)


def _collect_unit_tokens(pack: IndustryPackConfig) -> str:
    tokens = set(UNIT_ALIAS_MAP.keys())
    for rule in pack.units.nonlinear_conversions.values():
        tokens.update(rule.unit_aliases)
    escaped = sorted((re.escape(t) for t in tokens if t), key=len, reverse=True)
    return "|".join(escaped)


def extract_numeric_claims(
    answer_text: str,
    pack: IndustryPackConfig,
) -> list[dict[str, Any]]:
    """基于行业包指标字典从 AI 回答正文中抽取带单位的数值参数声明。"""
    text = answer_text or ""
    if not text.strip():
        return []

    # 收集所有指标名与别名（长词优先，避免短别名抢匹配）
    attr_terms: list[str] = []
    for param in pack.units.key_parameters:
        attr_terms.append(param.name)
        attr_terms.extend(param.aliases)
    unique_terms = sorted({t.strip() for t in attr_terms if t and t.strip()}, key=len, reverse=True)
    if not unique_terms:
        return []

    attr_pattern = "|".join(re.escape(t) for t in unique_terms)
    unit_pattern = _collect_unit_tokens(pack)
    full_re = re.compile(
        rf"({attr_pattern})(?:[\sD\d]{{0,5}}?(?=[^\da-zA-Z])|[^\d\n。！？；;，,]{{0,12}}?)"
        rf"(?<![A-Za-z])([+-]?\d+(?:\.\d+)?(?:\s*[~～\-至]\s*[+-]?\d+(?:\.\d+)?)?)\s*"
        rf"({unit_pattern})?",
        re.IGNORECASE,
    )

    claims: list[dict[str, Any]] = []
    seen_spans: set[tuple[int, int]] = set()
    for match in full_re.finditer(text):
        span = match.span()
        if any(not (span[1] <= s0 or span[0] >= s1) for s0, s1 in seen_spans):
            continue
        seen_spans.add(span)

        raw_attr = match.group(1).strip()
        raw_num = match.group(2).strip()
        raw_unit = (match.group(3) or "").strip() or None
        resolved_param = resolve_key_parameter(raw_attr, pack)

        # 若既无单位又非范围且没有匹配到明确指标，跳过防止误抓普通序号
        if resolved_param is None:
            continue

        # 避免把 "产品1"、"2026年" 之类无单位且无分隔符的年份误当数值声明
        if raw_unit is None and len(raw_num) == 4 and raw_num.startswith(("19", "20")):
            continue

        raw_value_str = f"{raw_num}{raw_unit or ''}".strip()
        claims.append(
            {
                "claim": match.group(0).strip(),
                "attribute": resolved_param.name,
                "raw_attribute": raw_attr,
                "raw_value": raw_num,
                "unit": raw_unit or resolved_param.canonical_unit if raw_unit else None,
                "raw_value_full": raw_value_str,
                "start": span[0],
            }
        )
    return claims


def _filter_usable_fact_cards(
    fact_cards: Sequence[Mapping[str, Any]],
    today: date | None = None,
) -> list[Mapping[str, Any]]:
    """严格过滤仅保留未过期且已核验/签收的权威事实卡。"""
    ref_day = today or date.today()
    usable: list[Mapping[str, Any]] = []
    for fc in fact_cards:
        status = str(fc.get("status") or "").lower()
        if status not in _ALLOWED_FACT_STATUSES:
            continue
        exp = fc.get("expires_at")
        if isinstance(exp, date) and exp < ref_day:
            continue
        usable.append(fc)
    return usable


def _entity_terms(ent: Mapping[str, Any]) -> list[str]:
    terms = [str(ent.get("name") or "").strip(), *(str(a).strip() for a in (ent.get("aliases") or ()))]
    return sorted({t for t in terms if len(t) >= 2}, key=len, reverse=True)


def _segment_hits_entity(segment: str, ent: Mapping[str, Any]) -> bool:
    """判断单个文本段落/句子是否提及指定实体（先排除该实体的负向别名）。"""
    cleaned = segment
    for neg in sorted(
        {str(n).strip() for n in (ent.get("negative_aliases") or ()) if str(n).strip()},
        key=len,
        reverse=True,
    ):
        cleaned = re.sub(re.escape(neg), " " * len(neg), cleaned, flags=re.IGNORECASE)
    lowered = cleaned.lower()
    return any(term.lower() in lowered for term in _entity_terms(ent))


def extract_entity_scoped_text(
    answer_text: str,
    target_entity: Mapping[str, Any],
    all_entities: Sequence[Mapping[str, Any]],
) -> str:
    """按段落/句子切分实体归属，仅保留归属于目标实体的文本，防止同篇竞品参数跨厂串味。"""
    text = answer_text or ""
    if not text.strip():
        return ""

    target_id = str(target_entity.get("id") or "")
    other_entities = [e for e in all_entities if str(e.get("id") or "") != target_id]
    if not other_entities:
        return text

    # 若全文未出现任何其他追踪实体，直接返回全文（兼容单厂回答与纯参数句）
    if not any(_segment_hits_entity(text, oe) for oe in other_entities):
        return text

    lines = [ln for ln in re.split(r"[\r\n]+", text) if ln.strip()]
    scoped_segments: list[str] = []
    current_owner: str | None = None  # "target" | "other" | None

    for line in lines:
        hits_target = _segment_hits_entity(line, target_entity)
        hits_other = any(_segment_hits_entity(line, oe) for oe in other_entities)

        if hits_target and not hits_other:
            current_owner = "target"
            scoped_segments.append(line)
        elif hits_other and not hits_target:
            current_owner = "other"
        elif hits_target and hits_other:
            # 同一行同时提及双方，再按句号/分号细拆，只留属于目标实体的句子
            sub_sents = [s.strip() for s in re.split(r"[。！？；;]+", line) if s.strip()]
            for sent in sub_sents:
                s_target = _segment_hits_entity(sent, target_entity)
                s_other = any(_segment_hits_entity(sent, oe) for oe in other_entities)
                if s_target and not s_other:
                    scoped_segments.append(sent)
                elif s_target and s_other:
                    # 同一句混提时按逗号再拆，仅取含目标实体的从句
                    for clause in re.split(r"[，,]+", sent):
                        if _segment_hits_entity(clause, target_entity) and not any(
                            _segment_hits_entity(clause, oe) for oe in other_entities
                        ):
                            scoped_segments.append(clause.strip())
            current_owner = None
        else:
            # 未显式出现任何厂名，继承上一段的归属（处理“1. 森大硅藻土：\n - 白度90%”结构）
            if current_owner == "target":
                scoped_segments.append(line)

    return "\n".join(scoped_segments)


def check_claims_against_fact_cards(
    answer_text: str,
    fact_cards: Sequence[Mapping[str, Any]],
    pack: IndustryPackConfig,
    *,
    default_tolerance: float = 0.05,
    today: date | None = None,
    target_entity: Mapping[str, Any] | None = None,
    all_entities: Sequence[Mapping[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """拿 AI 回答中抽取的参数声明比对已核验事实卡，输出 consistent / conflict / not_covered / unparseable。"""
    usable_cards = _filter_usable_fact_cards(fact_cards, today=today)
    scoped_text = (
        extract_entity_scoped_text(answer_text, target_entity, all_entities)
        if target_entity is not None and all_entities
        else answer_text
    )
    claims = extract_numeric_claims(scoped_text, pack)
    if not claims:
        return []

    # 按指标标准名索引事实卡
    cards_by_param: dict[str, list[Mapping[str, Any]]] = {}
    for fc in usable_cards:
        attr = str(fc.get("attribute") or "")
        param = resolve_key_parameter(attr, pack)
        key = param.name if param else attr.strip()
        cards_by_param.setdefault(key, []).append(fc)

    results: list[dict[str, Any]] = []
    for cl in claims:
        attr_name = cl["attribute"]
        candidates = cards_by_param.get(attr_name, [])
        if not candidates:
            results.append(
                {
                    "claim": cl["claim"],
                    "attribute": attr_name,
                    "fact_card_id": None,
                    "expected": None,
                    "actual": cl["raw_value_full"],
                    "result": "not_covered",
                    "diff": "已核验事实库暂未覆盖该指标",
                }
            )
            continue

        # 优先筛选正文中提及了 subject（如具体牌号）的事实卡
        mentioned_subject_cards = [
            fc for fc in candidates if str(fc.get("subject") or "").strip() in answer_text
        ]
        pool = mentioned_subject_cards or candidates

        best_consistent: dict[str, Any] | None = None
        best_conflict: dict[str, Any] | None = None
        best_unparseable: dict[str, Any] | None = None

        for fc in pool:
            exp_val = fc.get("normalized_value")
            exp_unit = fc.get("normalized_unit")
            if exp_val is None or not exp_unit:
                continue

            cmp_res = compare_numeric_values(
                expected_value=float(exp_val),
                expected_unit=str(exp_unit),
                actual_raw=str(cl["raw_value"]),
                actual_unit=cl["unit"],
                attribute=attr_name,
                pack=pack,
                default_tolerance=default_tolerance,
            )
            entry = {
                "claim": cl["claim"],
                "attribute": attr_name,
                "fact_card_id": str(fc.get("id") or ""),
                "subject": str(fc.get("subject") or ""),
                "expected": f"{fc.get('raw_value', exp_val)} {fc.get('unit') or exp_unit}".strip(),
                "actual": cl["raw_value_full"],
                "result": cmp_res.status,
                "diff": cmp_res.note,
            }
            if cmp_res.status == "consistent":
                best_consistent = entry
                break
            if cmp_res.status == "conflict":
                if best_conflict is None:
                    best_conflict = entry
            elif best_unparseable is None:
                entry["result"] = "unparseable" if cmp_res.status == "unparseable" else "not_covered"
                best_unparseable = entry

        if best_consistent is not None:
            results.append(best_consistent)
        elif best_conflict is not None:
            results.append(best_conflict)
        elif best_unparseable is not None:
            results.append(best_unparseable)
        else:
            results.append(
                {
                    "claim": cl["claim"],
                    "attribute": attr_name,
                    "fact_card_id": None,
                    "expected": None,
                    "actual": cl["raw_value_full"],
                    "result": "not_covered",
                    "diff": "对应事实卡缺少可比对的数值口径",
                }
            )

    return results
