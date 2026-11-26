"""工业计量单位归一、目数非线性换算与数值容差比对引擎。

严格遵循：
- docs/PITFALLS.md #1：粉体目数（mesh/目）与微米（μm）为非线性反比关系，必须先走行业包
  `nonlinear_conversions` 查表/公式换算为微米，严禁直接塞入 pint 报量纲异常。
- docs/PITFALLS.md #2：化学成分 `Fe2O3含量（%）` 与水处理溶出指标 `酸溶铁（mg/kg）` 口径相差百倍，
  必须作为两个独立属性匹配与换算，严禁跨口径混用。
"""

from __future__ import annotations

import ast
import operator
import re
from functools import lru_cache
from typing import Any, Literal

import pint
from pydantic import BaseModel

from app.core.config import IndustryPackConfig, KeyParameterItem, NonlinearConversionRule

# 常见中英文计量单位到 pint 可识别单位的映射表（集中定义）
UNIT_ALIAS_MAP: dict[str, str] = {
    "%": "percent",
    "％": "percent",
    "pct": "percent",
    "percent": "percent",
    "wt%": "percent",
    "μm": "micrometer",
    "µm": "micrometer",
    "um": "micrometer",
    "micrometer": "micrometer",
    "micrometers": "micrometer",
    "micron": "micrometer",
    "微米": "micrometer",
    "mm": "millimeter",
    "毫米": "millimeter",
    "nm": "nanometer",
    "纳米": "nanometer",
    "m": "meter",
    "cm": "centimeter",
    "mg/kg": "mg/kg",
    "ppm": "mg/kg",
    "毫克/千克": "mg/kg",
    "毫克每千克": "mg/kg",
    "mg/g": "mg/g",
    "g/kg": "g/kg",
    "g/cm3": "g/cm**3",
    "g/cm³": "g/cm**3",
    "g/cm^3": "g/cm**3",
    "g/cm**3": "g/cm**3",
    "克/立方厘米": "g/cm**3",
    "m2/g": "m**2/g",
    "m²/g": "m**2/g",
    "m^2/g": "m**2/g",
    "m**2/g": "m**2/g",
    "平方米/克": "m**2/g",
    "darcy": "darcy",
    "达西": "darcy",
    "md": "millidarcy",
    "millidarcy": "millidarcy",
    "毫达西": "millidarcy",
    "白度": "whiteness_pct",
    "℃": "degC",
    "°c": "degC",
    "摄氏度": "degC",
}

CANONICAL_UNIT_DISPLAY: dict[str, str] = {
    "g/cm**3": "g/cm3",
    "m**2/g": "m2/g",
    "whiteness_pct": "percent",
}

_SAFE_BINOPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}

_SAFE_UNARYOPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_RANGE_PATTERN = re.compile(
    r"^\s*([+-]?\d+(?:\.\d+)?)\s*(?:~|～|至|—|–|(?<=\d)-(?=\s*[+-]?\d))\s*([+-]?\d+(?:\.\d+)?)\s*([^\d\s()（）]*)\s*$"
)
_LEADING_NUMBER_UNIT_PATTERN = re.compile(
    r"^\s*(?:[<>≤≥~～≈约大于小于不超过不少于]+)?\s*([+-]?\d+(?:\.\d+)?)\s*([%％a-zA-Zμµ°℃²³/^*_\u4e00-\u9fff]*)"
)
_INLINE_NUMBER_UNIT_PATTERN = re.compile(
    r"([+-]?\d+(?:\.\d+)?)\s*(%|％|ppm|mg/kg|g/cm[³3\^3]*|m[²2\^2]*/g|μm|µm|um|mm|nm|mD|Darcy|darcy|mesh|目数|目|达西|毫达西|微米|℃|°C)"
)


class NormalizationResult(BaseModel):
    """事实数值归一结果。"""

    status: Literal["normalized", "range", "unparseable"]
    normalized_value: float | None = None
    normalized_unit: str | None = None
    range_min: float | None = None
    range_max: float | None = None
    note: str = ""


class ComparisonResult(BaseModel):
    """数值容差比对结果。"""

    status: Literal["consistent", "conflict", "unit_mismatch", "unparseable"]
    expected_value: float
    expected_unit: str
    actual_value: float | None = None
    actual_unit: str | None = None
    relative_diff: float | None = None
    tolerance: float
    note: str = ""


@lru_cache(maxsize=16)
def _build_registry(pack_id: str, custom_definitions: tuple[str, ...]) -> pint.UnitRegistry:
    """构建并缓存绑定了行业扩展单位的 pint UnitRegistry。"""
    ureg = pint.UnitRegistry()
    for definition in custom_definitions:
        ureg.define(definition)
    return ureg


def get_unit_registry(pack: IndustryPackConfig) -> pint.UnitRegistry:
    """获取当前行业包对应的计量单位注册表。"""
    return _build_registry(pack.pack_id, tuple(pack.units.custom_definitions))


def _canonical_key(text: str) -> str:
    return re.sub(r"[\s_\-()（）:：]+", "", text).strip().lower()


def resolve_key_parameter(
    attribute: str,
    pack: IndustryPackConfig,
) -> KeyParameterItem | None:
    """根据属性名或别名精确解析行业包核心指标定义。

    严格保证「Fe2O3含量（全铁）」与「酸溶铁」作为独立指标匹配，绝不交叉混淆。
    """
    attr_clean = attribute.strip()
    if not attr_clean:
        return None
    attr_key = _canonical_key(attr_clean)

    # 1. 精确匹配 name 或 aliases
    for param in pack.units.key_parameters:
        if _canonical_key(param.name) == attr_key:
            return param
        for alias in param.aliases:
            if _canonical_key(alias) == attr_key:
                return param

    # 2. 按包含关系匹配最长别名（避免短词误匹配）
    candidates: list[tuple[int, KeyParameterItem]] = []
    for param in pack.units.key_parameters:
        for token in [param.name, *param.aliases]:
            token_key = _canonical_key(token)
            if len(token_key) >= 2 and (token_key in attr_key or attr_key in token_key):
                candidates.append((len(token_key), param))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _safe_eval_formula(formula: str, value: float) -> float:
    """安全求值行业包 fallback 数学公式（仅允许四则运算与变量 value）。"""
    tree = ast.parse(formula.strip(), mode="eval")

    def _eval_node(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return _eval_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id == "value":
            return float(value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARYOPS:
            return float(_SAFE_UNARYOPS[type(node.op)](_eval_node(node.operand)))
        if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
            left = _eval_node(node.left)
            right = _eval_node(node.right)
            if isinstance(node.op, ast.Div) and abs(right) < 1e-12:
                raise ValueError("非线性换算公式存在除零输入")
            return float(_SAFE_BINOPS[type(node.op)](left, right))
        raise ValueError(f"非线性换算公式包含不允许的表达式节点: {ast.dump(node)}")

    return _eval_node(tree)


def apply_nonlinear_conversion(
    value: float,
    rule: NonlinearConversionRule,
) -> tuple[float, str]:
    """执行行业包非线性换算（先查 lookup_table，未命中再走安全公式 fallback）。"""
    int_key = str(int(round(value))) if abs(value - round(value)) < 1e-9 else None
    if int_key and int_key in rule.lookup_table:
        return float(rule.lookup_table[int_key]), "查表换算"

    str_key = f"{value:g}"
    if str_key in rule.lookup_table:
        return float(rule.lookup_table[str_key]), "查表换算"

    converted = _safe_eval_formula(rule.formula_fallback, value)
    return round(converted, 4), "经验公式换算"


def _map_to_pint_unit(raw_unit: str | None) -> str | None:
    if not raw_unit:
        return None
    cleaned = raw_unit.strip()
    if not cleaned:
        return None
    lowered = cleaned.lower()
    if lowered in UNIT_ALIAS_MAP:
        return UNIT_ALIAS_MAP[lowered]
    if cleaned in UNIT_ALIAS_MAP:
        return UNIT_ALIAS_MAP[cleaned]
    return cleaned


def _format_canonical_unit(pint_unit: str, preferred: str | None = None) -> str:
    if preferred:
        return preferred
    return CANONICAL_UNIT_DISPLAY.get(pint_unit, pint_unit)


def _match_nonlinear_rule(
    unit_text: str | None,
    param: KeyParameterItem | None,
    pack: IndustryPackConfig,
) -> tuple[str, NonlinearConversionRule] | None:
    if not unit_text:
        return None
    unit_lower = unit_text.strip().lower()
    if param and param.nonlinear_rule:
        rule = pack.units.nonlinear_conversions.get(param.nonlinear_rule)
        if rule and any(alias.lower() == unit_lower for alias in rule.unit_aliases):
            return param.nonlinear_rule, rule

    for rule_name, rule in pack.units.nonlinear_conversions.items():
        if any(alias.lower() == unit_lower for alias in rule.unit_aliases):
            return rule_name, rule
    return None


def _convert_with_pint(
    value: float,
    raw_unit: str | None,
    target_unit: str | None,
    pack: IndustryPackConfig,
) -> tuple[float, str] | None:
    pint_src = _map_to_pint_unit(raw_unit)
    pint_dst = _map_to_pint_unit(target_unit) if target_unit else None
    if not pint_src:
        if target_unit:
            return float(value), target_unit
        return None

    ureg = get_unit_registry(pack)
    try:
        qty = ureg.Quantity(value, pint_src)
        if pint_dst:
            converted = qty.to(pint_dst)
            return round(float(converted.magnitude), 6), _format_canonical_unit(
                pint_dst, preferred=target_unit
            )
        return round(float(qty.magnitude), 6), _format_canonical_unit(str(qty.units))
    except Exception:
        return None


def _extract_number_and_unit(
    raw_value: str,
    explicit_unit: str | None,
) -> tuple[float | None, str | None]:
    text = raw_value.strip()
    if not text:
        return None, explicit_unit

    if explicit_unit and explicit_unit.strip():
        match = _LEADING_NUMBER_UNIT_PATTERN.match(text)
        if match:
            return float(match.group(1)), explicit_unit.strip()

    leading = _LEADING_NUMBER_UNIT_PATTERN.match(text)
    if leading:
        num = float(leading.group(1))
        unit_found = leading.group(2).strip() or explicit_unit
        if unit_found:
            return num, unit_found

    inline = _INLINE_NUMBER_UNIT_PATTERN.search(text)
    if inline:
        return float(inline.group(1)), inline.group(2).strip()

    if leading:
        return float(leading.group(1)), explicit_unit
    return None, explicit_unit


def normalize_fact_value(
    attribute: str,
    raw_value: str,
    unit: str | None,
    pack: IndustryPackConfig,
) -> NormalizationResult:
    """将工业参数原文与单位归一为标准数值与标准单位。

    优先级：
    1. 非标范围值（如 `-40 ~ 180℃`）→ 返回 `status="range"`，不强行单值化；
    2. 命中行业包 `nonlinear_conversions`（如 `325目` / `600 mesh`）→ 先走查表/公式换算，绝不传给 pint；
    3. 线性单位 → 交由 `pint` 转换为行业包 `canonical_unit`；
    4. 非数值文本（如 `ISO 9001`）→ 返回 `status="unparseable"`，不报错。
    """
    cleaned = raw_value.strip()
    if not cleaned:
        return NormalizationResult(status="unparseable", note="空值无法数值归一")

    param = resolve_key_parameter(attribute, pack)
    target_unit = param.canonical_unit if param else None

    # 1. 范围解析（如 "-40 ~ 180℃" 或 "10-20 μm"）
    range_match = _RANGE_PATTERN.match(cleaned)
    if range_match:
        low_val = float(range_match.group(1))
        high_val = float(range_match.group(2))
        detected_unit = (range_match.group(3) or unit or "").strip() or None
        if low_val > high_val:
            low_val, high_val = high_val, low_val

        nonlinear_hit = _match_nonlinear_rule(detected_unit, param, pack)
        if nonlinear_hit:
            _, rule = nonlinear_hit
            conv_a, _ = apply_nonlinear_conversion(low_val, rule)
            conv_b, _ = apply_nonlinear_conversion(high_val, rule)
            r_min, r_max = min(conv_a, conv_b), max(conv_a, conv_b)
            return NormalizationResult(
                status="range",
                range_min=r_min,
                range_max=r_max,
                normalized_unit=rule.target_unit,
                note="非线性单位范围换算",
            )

        conv_low = _convert_with_pint(low_val, detected_unit, target_unit, pack)
        conv_high = _convert_with_pint(high_val, detected_unit, target_unit, pack)
        if conv_low and conv_high:
            return NormalizationResult(
                status="range",
                range_min=min(conv_low[0], conv_high[0]),
                range_max=max(conv_low[0], conv_high[0]),
                normalized_unit=conv_low[1],
                note="数值范围解析",
            )
        return NormalizationResult(
            status="range",
            range_min=low_val,
            range_max=high_val,
            normalized_unit=detected_unit,
            note="无目标换算单位的范围解析",
        )

    # 2. 提取单值与单位
    numeric_val, detected_unit = _extract_number_and_unit(cleaned, unit)
    if numeric_val is None:
        return NormalizationResult(status="unparseable", note="非数值描述，保留原文本")

    # 3. 优先处理非线性换算（PITFALLS #1：目数严禁直接传给 pint）
    nonlinear_hit = _match_nonlinear_rule(detected_unit, param, pack)
    if nonlinear_hit:
        rule_name, rule = nonlinear_hit
        converted_val, method_note = apply_nonlinear_conversion(numeric_val, rule)
        # 若目标单位与行业包 canonical_unit 不同但同量纲，可继续走 pint
        if target_unit and target_unit != rule.target_unit:
            chained = _convert_with_pint(converted_val, rule.target_unit, target_unit, pack)
            if chained:
                return NormalizationResult(
                    status="normalized",
                    normalized_value=chained[0],
                    normalized_unit=chained[1],
                    note=f"非线性规则({rule_name}:{method_note})+pint二次归一",
                )
        return NormalizationResult(
            status="normalized",
            normalized_value=converted_val,
            normalized_unit=rule.target_unit,
            note=f"非线性规则({rule_name}:{method_note})",
        )

    # 4. 线性单位通过 pint 转换
    if detected_unit:
        converted = _convert_with_pint(numeric_val, detected_unit, target_unit, pack)
        if converted:
            return NormalizationResult(
                status="normalized",
                normalized_value=converted[0],
                normalized_unit=converted[1],
                note="pint 线性单位归一",
            )
        return NormalizationResult(
            status="unparseable",
            note=f"单位 '{detected_unit}' 与目标单位 '{target_unit or '未指定'}' 不兼容",
        )

    # 5. 无单位纯数字且命中关键指标时默认沿用 canonical_unit
    if target_unit:
        return NormalizationResult(
            status="normalized",
            normalized_value=round(numeric_val, 6),
            normalized_unit=target_unit,
            note="沿用指标标准单位",
        )
    return NormalizationResult(
        status="normalized",
        normalized_value=round(numeric_val, 6),
        normalized_unit=None,
        note="纯数值归一",
    )


def compare_numeric_values(
    expected_value: float,
    expected_unit: str,
    actual_raw: str,
    actual_unit: str | None,
    attribute: str,
    pack: IndustryPackConfig,
    default_tolerance: float = 0.05,
) -> ComparisonResult:
    """依据行业包容差对候选值/AI声明值与事实卡标准值做误差比对。"""
    param = resolve_key_parameter(attribute, pack)
    tol = param.tolerance if param else default_tolerance

    # 严格拦截跨物理口径比对（如 酸溶铁 mg/kg 与 Fe2O3含量 percent 同属无量纲但物理口径相差百倍）
    mass_fraction_pair = {"percent", "mg/kg"}
    if (
        param is not None
        and param.canonical_unit in mass_fraction_pair
        and expected_unit in mass_fraction_pair
        and param.canonical_unit != expected_unit
    ):
        return ComparisonResult(
            status="unit_mismatch",
            expected_value=expected_value,
            expected_unit=expected_unit,
            tolerance=tol,
            note=f"指标口径不匹配：{param.name} 标准单位为 {param.canonical_unit}，不可与 {expected_unit} 混比",
        )

    norm = normalize_fact_value(attribute, actual_raw, actual_unit, pack)
    if norm.status == "unparseable" or norm.normalized_value is None:
        return ComparisonResult(
            status="unparseable",
            expected_value=expected_value,
            expected_unit=expected_unit,
            tolerance=tol,
            note=norm.note,
        )

    # 若待比对单位与期望单位可转换但尚未对齐，做一次 pint 转换
    actual_val = norm.normalized_value
    actual_norm_unit = norm.normalized_unit or expected_unit
    if actual_norm_unit != expected_unit:
        if {actual_norm_unit, expected_unit} == mass_fraction_pair:
            return ComparisonResult(
                status="unit_mismatch",
                expected_value=expected_value,
                expected_unit=expected_unit,
                actual_value=actual_val,
                actual_unit=actual_norm_unit,
                tolerance=tol,
                note=f"单位口径不一致（禁止百分数与 mg/kg 自动跨口径换算）: {actual_norm_unit} vs {expected_unit}",
            )
        reconverted = _convert_with_pint(actual_val, actual_norm_unit, expected_unit, pack)
        if reconverted is None:
            return ComparisonResult(
                status="unit_mismatch",
                expected_value=expected_value,
                expected_unit=expected_unit,
                actual_value=actual_val,
                actual_unit=actual_norm_unit,
                tolerance=tol,
                note=f"单位口径不一致: {actual_norm_unit} vs {expected_unit}",
            )
        actual_val, actual_norm_unit = reconverted

    denom = abs(expected_value) if abs(expected_value) > 1e-12 else 1.0
    rel_diff = abs(actual_val - expected_value) / denom
    matched = rel_diff <= tol + 1e-9
    return ComparisonResult(
        status="consistent" if matched else "conflict",
        expected_value=expected_value,
        expected_unit=expected_unit,
        actual_value=actual_val,
        actual_unit=actual_norm_unit,
        relative_diff=round(rel_diff, 6),
        tolerance=tol,
        note="容差范围内一致" if matched else f"相对偏差 {rel_diff:.2%} 超出容差 {tol:.2%}",
    )
