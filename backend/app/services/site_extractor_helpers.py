"""官网信息精准提取与全网平台命中强相关性校验辅助模块。

解决以下底盘数据失真问题（100% 跨行业通用，零单行业硬编码）：
1. 电话提取混入无关数字拼接（如把前置编号与手机号前 8 位拼成假座机）；
2. 官网简介截成纯英文口号而非中文企业定位；
3. 老式中文企业站产品列表 HTML 结构无法被单一 h1-h4 规则识别；
4. 非搜索类平台（如百度百科）仅校验域名、不校验品牌相关性导致张冠李戴。
"""

from __future__ import annotations

import re
from typing import Any

_CHINESE_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")

# 严格边界电话提取：手机号、400/800 热线、带标准连字符固话分开匹配，禁止空格拼接无关数字
_MOBILE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
_HOTLINE_RE = re.compile(r"(?<!\d)([48]00-\d{3}-\d{4}|[48]00\d{7})(?!\d)")
_LANDLINE_RE = re.compile(r"(?<!\d)(0\d{2,3}-\d{7,8})(?!\d)")

# 百科词条常见的非企业通用字典/成语/汉字义项后缀
_ENCYCLOPEDIA_NON_ORG_HINTS = (
    "（汉字）",
    "(汉字)",
    "（汉语汉字）",
    "(汉语汉字)",
    "（汉语词语）",
    "(汉语词语)",
    "（词语）",
    "(词语)",
    "（成语）",
    "(成语)",
    "（姓氏）",
    "(姓氏)",
    "是汉字",
    "通用规范一级字",
    "通用规范汉字",
    "汉语一级字",
)

_PRODUCT_LABEL_RE = re.compile(
    r"(?:产品名称|品名|名称)[：:]\s*([^\s，,。；;|/\n]{2,28})"
)

_PRODUCT_STOPWORDS = (
    "产品中心",
    "产品展示",
    "产品分类",
    "产品列表",
    "关于我们",
    "联系我们",
    "新闻中心",
    "行业资讯",
    "公司新闻",
    "查看更多",
    "更多产品",
    "荣誉资质",
    "技术支持",
    "在线留言",
    "企业简介",
    "网站首页",
    "首页",
    "返回顶部",
    "立即咨询",
    "免费试样",
    "在线客服",
    "用户评论",
)

_DATE_NOISE_RE = re.compile(r"(?:20\d{2}[-/.]\d{1,2}(?:[-/.]\d{1,2})?|\d{4}年\d{1,2}月)")


def _clean_text(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "")).strip()


def _count_chinese(text: str) -> int:
    return len(_CHINESE_CHAR_RE.findall(text or ""))


def extract_clean_phones(text: str) -> list[str]:
    """从网页文本中提取干净的手机号、400/800 热线和带连字符固话，杜绝数字粘连误拼。"""
    if not text:
        return []
    found: list[str] = []
    seen_digits: set[str] = set()

    for pattern in (_MOBILE_RE, _HOTLINE_RE, _LANDLINE_RE):
        for match in pattern.finditer(text):
            raw_val = match.group(1).strip()
            digits = re.sub(r"\D", "", raw_val)
            if not digits or digits in seen_digits:
                continue
            # 排除明显无意义的重复数字（如 13800000000 / 0000-0000000）
            if len(set(digits)) <= 2:
                continue
            seen_digits.add(digits)
            found.append(raw_val)
    return found


def is_seo_stuffed_text(text: str) -> bool:
    """识别老站 SEO 关键词堆砌或纯联系广告型文案。"""
    t = _clean_text(text)
    if not t or len(t) < 20:
        return True
    if any(spam in t for spam in ("咨询热线", "联系电话", "官网]", "【官网】", "批发价格", "24小时咨询")):
        return True
    if len(re.findall(r"[,，、\-]", t[:80])) >= 4 and any(
        k in t[:80] for k in ("价格", "厂家", "批发", "供应", "哪家好")
    ):
        return True
    return False


def pick_clean_company_intro(candidates: list[str], *, company_name: str = "") -> str:
    """从候选段落中挑选最干净的企业简介：优先含中文且非 SEO 堆砌，避免截成纯英文口号。"""
    cleaned = [_clean_text(c) for c in candidates if _clean_text(c)]
    valid = [c for c in cleaned if 20 <= len(c) <= 450 and not is_seo_stuffed_text(c)]
    if not valid:
        return ""

    # 优先选含 >= 15 个汉字的中文介绍；若包含企业名或“有限公司/厂家/专注/成立”加分
    cn_candidates = [c for c in valid if _count_chinese(c) >= 15]
    if cn_candidates:
        comp_short = _clean_text(company_name)[:4]

        def _score(s: str) -> tuple[int, int]:
            bonus = 0
            if comp_short and comp_short in s:
                bonus += 4
            if any(k in s for k in ("有限公司", "专业从事", "专注于", "成立于", "集研发", "生产厂家", "源头厂家")):
                bonus += 3
            if any(k in s for k in ("产品", "技术", "制造", "服务", "应用")):
                bonus += 1
            return (bonus, min(len(s), 220))

        cn_candidates.sort(key=_score, reverse=True)
        return cn_candidates[0]

    # 整站确实是纯英文外贸站时，才退回英文简介
    return valid[0]


def _is_valid_product_name(name: str, company_name: str = "") -> bool:
    t = _clean_text(name)
    if len(t) < 2 or len(t) > 28:
        return False
    if _DATE_NOISE_RE.search(t):
        return False
    if any(sw in t for sw in _PRODUCT_STOPWORDS):
        return False
    if any(ch in t for ch in ("http", "www.", "@", "电话", "热线", "微信", "QQ", "点击")):
        return False
    if company_name and t == company_name:
        return False
    # 纯数字或纯符号不是产品名
    if not re.search(r"[\u4e00-\u9fffA-Za-z]", t):
        return False
    return True


def extract_products_from_page(
    tree: Any,
    *,
    title: str,
    clean_excerpt: str,
    sec: str,
    company_name: str = "",
) -> list[str]:
    """多策略提取官网主营产品名称，兼容现代语义标签与传统中文企业站结构。"""
    results: list[str] = []
    seen: set[str] = set()

    def _add(raw_name: str) -> None:
        cleaned = _clean_text(raw_name)
        if _is_valid_product_name(cleaned, company_name=company_name) and cleaned not in seen:
            seen.add(cleaned)
            results.append(cleaned)

    # 策略 1：语义标题与 product 类链接
    if sec in ("products", "home") and tree is not None:
        for el in tree.xpath(
            "//h1|//h2|//h3|//h4|//*[contains(@class,'product')]//a|//*[contains(@class,'pro')]//a"
        ):
            _add(el.text_content())

    # 策略 2：正文显式标注的“名称：xxx / 产品名称：xxx”
    if clean_excerpt:
        for m in _PRODUCT_LABEL_RE.finditer(clean_excerpt):
            _add(m.group(1))

    # 策略 3：产品详情页 <title> 的首段（常见格式：“某产品型号-[公司名],xxx”）
    if sec == "products" and title:
        head = re.split(r"[-_|—–\[\]【】]", title)[0].strip()
        if head and "列表" not in head and "价格" not in head:
            _add(head)

    return results


_TEXT_SPEC_KV_RE = re.compile(
    r"(?:^|[\n；;。\|])\s*([\u4e00-\u9fffA-Za-z0-9（）()/_-]{2,18})\s*[：:]\s*"
    r"([^\n；;。\|]{1,64})"
)
_SPEC_VALUE_NUM_UNIT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?(?:\s*[-~～至]\s*\d+(?:\.\d+)?)?\s*"
    r"(?:%|℃|°C|K|mm|cm|m|μm|um|nm|kg|g|t|吨|目|MPa|kPa|Pa|bar|W|kW|V|A|Hz|rpm|"
    r"m³/h|L/min|mL|g/cm³|g/L|mg/L|小时|天|年|级|型|件|台|套|批|达西|Darcy|pH|PH)|"
    r"(?:[≥≤><±]\s*\d+(?:\.\d+)?)|"
    r"(?:GB/?T?\s*\d+|ISO\s*\d+|ASTM\s*[A-Z]?\d+|DIN\s*\d+|DN\d+|PN\d+|304|316L?))"
)
_SPEC_KEY_BAN_RE = re.compile(
    r"(?:电话|热线|手机|传真|邮箱|地址|厂址|邮编|网址|官网|微信|QQ|联系人|版权|备案|"
    r"时间|日期|发布|来源|浏览|点击|阅读|作者|上一篇|下一篇|标签|分类|导航|菜单|"
    r"咨询|客服|留言|Copyright|ICP)",
    re.IGNORECASE,
)


def extract_text_spec_rows(
    body_text: str,
    *,
    subject: str,
    source_url: str,
    max_rows: int = 12,
) -> list[dict[str, str]]:
    """从非 <table> 正文/列表文本中抽取真实含数值或标准号的“指标：数值单位”规格行。"""
    if not body_text:
        return []
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    clean_subj = _clean_text(subject)[:48] or "主营产品"
    for match in _TEXT_SPEC_KV_RE.finditer(body_text):
        attr = _clean_text(match.group(1))
        val = _clean_text(match.group(2))
        if not attr or not val or len(attr) < 2 or len(attr) > 18 or len(val) > 64:
            continue
        if _SPEC_KEY_BAN_RE.search(attr) or _SPEC_KEY_BAN_RE.search(val):
            continue
        if _DATE_NOISE_RE.search(val):
            continue
        if not _SPEC_VALUE_NUM_UNIT_RE.search(val):
            continue
        key = (clean_subj.lower(), attr.lower())
        if key in seen:
            continue
        seen.add(key)
        raw_snippet = _clean_text(match.group(0).strip(" \t\r\n；;。|"))
        rows.append(
            {
                "subject": clean_subj,
                "attribute": attr,
                "value": val,
                "source_url": source_url,
                "source_excerpt": raw_snippet[:500],
            }
        )
        if len(rows) >= max_rows:
            break
    return rows


def is_platform_hit_relevant(
    hit_title: str,
    hit_content: str,
    hit_domain: str,
    *,
    platform_category: str,
    platform_domain: str,
    company_name: str,
    brand_terms: list[str],
    core_products: list[str] | None = None,
) -> bool:
    """严格判定一条检索命中是否真实属于目标企业，杜绝百科汉字词条或无关页面张冠李戴。"""
    pdom = (platform_domain or "").strip().lower()
    hdom = (hit_domain or "").strip().lower()
    if platform_category != "search":
        if not pdom or not (hdom == pdom or hdom.endswith(f".{pdom}")):
            return False

    title_str = _clean_text(hit_title)
    body_str = _clean_text(hit_content)
    haystack = f"{title_str} {body_str}".lower()
    if not haystack.strip():
        return False

    # 百科类拦截字典/汉字/成语/姓氏等非企业通用义项
    if platform_category == "encyclopedia":
        if any(hint in title_str or hint in body_str for hint in _ENCYCLOPEDIA_NON_ORG_HINTS):
            return False

    # 过滤掉长度 < 2 的单字品牌词（禁止单字匹配）
    valid_terms: list[str] = []
    for raw_t in [company_name, *(brand_terms or [])]:
        t = _clean_text(raw_t)
        if len(t) >= 2 and t.lower() not in {v.lower() for v in valid_terms}:
            valid_terms.append(t)

    if not valid_terms:
        return False

    # 1. 长品牌词（>= 3 字符，如企业全称或“品牌+品类”）直接命中即强相关
    long_terms = [t for t in valid_terms if len(t) >= 3]
    if any(t.lower() in haystack for t in long_terms):
        return True

    # 2. 仅 2 字简称命中时，必须同时命中企业/产品上下文（防止通用两字词误判）
    short_terms = [t for t in valid_terms if len(t) == 2]
    if any(t.lower() in haystack for t in short_terms):
        context_tokens = [
            "有限公司",
            "厂家",
            "工厂",
            "官网",
            "企业",
            "材料",
            "科技",
            "制造",
            "制品",
            "设备",
            *(p.strip() for p in (core_products or []) if p and len(p.strip()) >= 2),
        ]
        # 百科词条要求标题或摘要同时含组织/主营词，避免百科同名普通词条
        if any(tok.lower() in haystack for tok in context_tokens):
            return True

    return False
