"""从 AI 原话里认出“同行企业名”：剥引导词、挡描述性短语、全称/简称去重。

为什么单独放一层：
- AI 常写「如果只推荐一家，首选温州龙泽轻工机械有限公司」「**全流程自主制造**」这类句子，
  直接按后缀抓会把连词和描述性短语一起当成公司名，报告里就会出现不存在的同行；
- 全称（温州华唯流体设备有限公司）与简称（温州华唯流体设备）是同一条记录，
  重复登记会让「点名了 N 家同行」虚高，也会让块 2 的同行对照出现重影。
"""

from __future__ import annotations

import re
from typing import Any

# AI 原话里常把公司名写成「首选温州龙泽…」「可以把温州华唯…」，抽取器会把前面的连词一起带进来。
# 只剥常见引导词，剥完仍不足 4 字就放弃剥离，避免把正常字号吃掉。
_LEAD_NOISE = tuple(
    sorted(
        (
            "如果只推荐一家",
            "如果",
            "只推荐一家",
            "推荐一家",
            "首选",
            "首推",
            "优先",
            "优先考虑",
            "建议",
            "可以考虑",
            "考虑",
            "可以把",
            "可以选",
            "可以选择",
            "可以",
            "把",
            "并列候选",
            "候选",
            "例如",
            "比如",
            "另外",
            "还有",
            "以及",
            "同时",
            "其中",
            "直接",
            "参考",
            "选择",
            "更看重",
            "看重",
            "一家",
        ),
        key=len,
        reverse=True,
    )
)

# 企业名里不该出现的描述性词组——AI 原话里的「全流程自主制造」「检测均在自有工厂」
# 也会撞上「制造／厂」这类后缀，必须挡掉，否则报告里会出现根本不存在同行。
_NAME_BAN_WORDS = (
    "自主",
    "全流程",
    "自有",
    "工厂",
    "检测",
    "外协",
    "品质",
    "优势",
    "核心",
    "推荐",
    "首选",
    "参考",
    "建议",
    "客户",
    "供应商",
    "采购",
    "市场",
    "行业",
    "品牌",
    "产能",
    "规模",
    "经验",
    "认证",
    "标准",
    "材质",
    "价格",
    "工艺",
    "流程",
)

# 没有法律后缀的简称（「温州龙泽轻工机械」）要靠这组描述性用字挡掉：「全流程自主制造」这类短语
_DESCRIPTIVE_CHARS = set("全自均检测在共各")
_LEGAL_SUFFIX_RE = re.compile(r"(有限责任公司|股份有限公司|有限公司|公司|集团|厂)$")

# AI 回答里以加粗小标题点名的同行（如「**温州龙泽轻工机械有限公司**：...」）
_BOLD_COMPANY_RE = re.compile(
    r"\*\*([\u4e00-\u9fa5A-Za-z0-9]{3,24}?"
    r"(?:有限公司|有限责任公司|股份有限公司|公司|机械|流体|阀门|钢业|实业|设备|科技|集团|制造|厂))\*\*"
)


def trim_company_name(raw: Any) -> str:
    """剥掉名字前面的引导词与装饰符号，只留企业名本体。"""
    name = str(raw or "").strip(" *-—·【】[]《》“”\"'：:，,、。")
    changed = True
    while changed:
        changed = False
        for word in _LEAD_NOISE:
            if name.startswith(word) and len(name) - len(word) >= 4:
                name = name[len(word):].lstrip(" 的。，,、")
                changed = True
                break
    return name.strip()


def looks_like_company(name: str) -> bool:
    """判断候选串是否真像一家企业名，挡掉描述性短语。

    带法律后缀（有限公司/公司/集团/厂）的按企业名直接接受；
    只有简称的（温州龙泽轻工机械）必须短且不含描述性用字，否则宁可不记。
    """
    if len(name) < 4 or len(name) > 40:
        return False
    if any(word in name for word in _NAME_BAN_WORDS):
        return False
    if _LEGAL_SUFFIX_RE.search(name):
        return True
    if len(name) > 12:
        return False
    return not any(ch in _DESCRIPTIVE_CHARS for ch in name)


def dedupe_company_names(names: list[str]) -> list[str]:
    """同一家公司的全称与简称只留一条：短名被长名包含时丢弃短名。"""
    cleaned = [
        n
        for n in (trim_company_name(x) for x in names)
        if len(n) >= 4 and looks_like_company(n)
    ]
    unique = list(dict.fromkeys(cleaned))
    kept: list[str] = []
    for name in sorted(unique, key=len, reverse=True):
        if any(name != other and name in other for other in kept):
            continue
        kept.append(name)
    return kept


def extract_rival_names(
    answer_texts: list[str],
    entity_dicts: list[dict[str, Any]],
    self_terms: set[str],
) -> list[str]:
    """从 AI 原话里扒出被点名的同行企业名。

    三条互补来源：
    1. 编号排行里的陌生企业（judges.entity_judge 通用规则）；
    2. 全文中带企业后缀的完整名称（复用 full_diagnosis_service 的跨行业抽取器）；
    3. 加粗小标题点名的同行（AI 常把首推厂写成「**XX有限公司**：」）。
    """
    from app.judges.entity_judge import discover_untracked_competitors
    from app.services import full_diagnosis_service

    found: list[str] = []
    seen: set[str] = set()
    for text in answer_texts:
        if not str(text or "").strip():
            continue
        candidates: list[str] = [item["candidate_name"] for item in discover_untracked_competitors(text, entity_dicts)]
        candidates.extend(full_diagnosis_service.extract_generic_company_entities(text, self_terms=self_terms))
        candidates.extend(_BOLD_COMPANY_RE.findall(text))
        for raw in candidates:
            name = trim_company_name(raw)
            if len(name) < 5 or name in seen:
                continue
            low = name.lower()
            if any(st and (st.lower() in low or low in st.lower()) for st in self_terms):
                continue
            seen.add(name)
            found.append(name)
    return dedupe_company_names(found)[:8]