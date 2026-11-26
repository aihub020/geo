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


def check_claims_against_fact_cards(
    answer_text: str,
    fact_cards: Sequence[Mapping[str, Any]],
    pack: IndustryPackConfig,
    *,
    default_tolerance: float = 0.05,
    today: date | None = None,
) -> list[dict[str, Any]]:
    """拿 AI 回答中抽取的参数声明比对已核验事实卡，输出 consistent / conflict / not_covered / unparseable。"""
    usable_cards = _filter_usable_fact_cards(fact_cards, today=today)
    claims = extract_numeric_claims(answer_text, pack)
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
