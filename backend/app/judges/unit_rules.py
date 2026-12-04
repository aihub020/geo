"""工业计量单位静态别名映射与安全数学表达式求值（从 unit_normalizer.py 拆分）。"""

from __future__ import annotations

import ast
import operator
from typing import Any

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
