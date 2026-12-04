"""官网深爬页面清洗、规格表校验、内容缺陷扫描与可选 LLM 精炼。"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import httpx
from lxml import html as lxml_html

from app.core.config import REPO_ROOT
from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ
from app.providers.crawl.website_auditor import FetchResponse, PageFetcher, normalize_website_url
from app.services import site_extractor_helpers

_SECTION_RULES: list[tuple[str, int, tuple[str, ...]]] = [
    ("products", 10, ("product", "chanpin", "goods", "pro_", "产品", "型号", "规格", "设备", "材料", "系列")),
    ("certs", 9, ("cert", "honor", "zizhi", "patent", "quality", "report", "资质", "荣誉", "认证", "检测", "专利", "品质")),
    ("about", 8, ("about", "company", "guanyu", "intro", "profile", "关于", "简介", "公司介绍", "企业概况", "工厂", "实力")),
    ("cases", 7, ("case", "solution", "anli", "fangan", "apply", "案例", "方案", "应用", "客户")),
    ("contact", 6, ("contact", "lianxi", "联系", "地址", "电话")),
]

_CERT_PATTERN = re.compile(
    r"(?<![A-Za-z])(?:ISO\s*\d{4,5}|IATF\s*16949|CE\s*认证|RoHS\s*认证?|UL\s*认证|SC\s*食品生产许可|SC证|FDA\s*认证?|CNAS|CMA)(?![A-Za-z])"
    r"|高新技术企业|专精特新|发明专利|实用新型专利|质量管理体系认证|食品生产许可证|欧盟CE"
)
_PHONE_PATTERN = re.compile(r"(?:400[-\s]?\d{3}[-\s]?\d{4}|1[3-9]\d{9}|0\d{2,3}[-\s]?\d{7,8})")

_SPEC_DATE_RE = re.compile(r"(?:20\d{2}[-/.]\d{1,2}(?:[-/.]\d{1,2})?|\d{4}年\d{1,2}月)")
_SPEC_NOISE_WORDS = (
    "更多",
    "more",
    "首页",
    "当前位置",
    "您现在的位置",
    "阅读次数",
    "点击量",
    "浏览次数",
    "上一篇",
    "下一篇",
    "上一页",
    "下一页",
    "版权所有",
    "备案号",
    "新闻动态",
    "公司新闻",
    "行业资讯",
    "行业应用",
    "产品分类",
    "快捷导航",
    ">>",
    "->",
)
_SPEC_SIGNAL_RE = re.compile(
    r"(?:型号|牌号|规格|参数|目数|粒径|微米|渗透率|铁|硅|二氧化硅|纯度|含量|白度|水分|灼烧|堆密度|PH|流量|扬程|功率|电压|尺寸|重量|材质|耐温|温度|压力|耐压|标准|产能|速度|精度|包装|"
    r"\d+(?:\.\d+)?\s*(?:mm|cm|m|μm|um|℃|MPa|kPa|kW|W|V|Hz|kg|g|t|%|目|m3/h|包/分|rpm|L/min|g/cm))",
    re.IGNORECASE,
)


def is_valid_spec_row(subject: str, attribute: str, value: str) -> bool:
    """严格规格表真伪分类器：拦截老式表格布局、新闻日期、导航词与面包屑，仅保留真工业参数行。"""
    s = _clean_text(subject)
    a = _clean_text(attribute)
    v = _clean_text(value)
    if len(s) < 2 or len(a) < 2 or len(v) < 1:
        return False
    if len(s) > 48 or len(a) > 36:
        return False
    joined = f"{s} {a} {v}".lower()
    if any(w in joined for w in _SPEC_NOISE_WORDS):
        return False
    if _SPEC_DATE_RE.search(f"{s} {a} {v}"):
        return False
    if not _SPEC_SIGNAL_RE.search(f"{s} {a} {v}"):
        return False
    return True


def _is_seo_stuffed_intro(text: str) -> bool:
    """识别老站 SEO 关键词堆砌或广告口号型 meta description。"""
    t = _clean_text(text)
    if not t or len(t) < 20:
        return True
    if any(spam in t for spam in ("咨询热线", "联系电话", "官网]", "【官网】", "批发价格")):
        return True
    if len(re.findall(r"[,，、]", t[:80])) >= 3 and any(k in t[:80] for k in ("价格", "厂家", "批发", "供应")):
        return True
    return False


def _extract_clean_page_text(raw_html: str) -> str:
    """优先使用 Trafilatura 提取网页纯净正文，未安装或失败时优雅降级至 lxml。"""
    try:
        import trafilatura  # type: ignore[import-not-found]

        extracted = trafilatura.extract(
            raw_html,
            include_tables=True,
            include_comments=False,
            include_links=False,
            deduplicate=True,
        )
        if extracted and len(extracted.strip()) >= 25:
            return re.sub(r"\n{3,}", "\n\n", extracted.strip())
    except ImportError:
        pass
    except Exception:
        pass

    try:
        tree = lxml_html.fromstring(raw_html)
        for bad in tree.xpath("//script|//style|//noscript|//nav|//footer|//header"):
            parent = bad.getparent()
            if parent is not None:
                parent.remove(bad)
        return _clean_text(" ".join(tree.xpath("//body//text()")))
    except Exception:
        return ""


def _classify_link_section(url: str, anchor_text: str) -> tuple[str, int]:
    hay = f"{url.lower()} {anchor_text.lower()}"
    for sec, weight, keywords in _SECTION_RULES:
        if any(k in hay for k in keywords):
            return sec, weight
    return "other", 1


def _clean_text(raw: str) -> str:
    return re.sub(r"\s+", " ", (raw or "")).strip()


def _fetch_with_scheme_fallback(url: str, fetcher: PageFetcher, timeout_s: float = 15.0):
    norm = normalize_website_url(url)
    try:
        resp = fetcher.fetch(norm, timeout_s)
        if resp.status_code < 400 and resp.text:
            return resp
    except Exception:
        resp = None
    # 协议回退（https <-> http）
    alt = norm.replace("https://", "http://", 1) if norm.startswith("https://") else norm.replace("http://", "https://", 1)
    try:
        alt_resp = fetcher.fetch(alt, timeout_s)
        if alt_resp.status_code < 400 and alt_resp.text:
            return alt_resp
        return resp or alt_resp
    except Exception:
        return resp


def _scan_page_content_defects(
    crawled_pages_meta: list[dict[str, Any]],
    banned_words: list[str] | None = None,
) -> list[dict[str, Any]]:
    """从抓回的官网真实内页正文中抓现行：科学/常识笔误、新广告法禁用词、内容陈旧断更。"""
    defects: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    abs_words = list(dict.fromkeys([*(banned_words or []), "亚洲第一", "全国第一", "全球第一", "唯一", "最先进", "顶级", "国家级"]))

    science_typo_patterns = [
        (re.compile(r"si0?2\s*[\(（]\s*氧化钠\s*[\)）]", re.I), "化学式常识笔误：将二氧化硅(SiO2)误写为 si02(氧化钠)"),
        (re.compile(r"\bsi02\b", re.I), "化学式拼写笔误：数字 0 误代字母 O（si02 应为 SiO2）"),
    ]

    latest_news_year: int | None = None
    latest_news_url = ""

    for page in crawled_pages_meta:
        p_url = str(page.get("url") or "")
        sec = str(page.get("section") or "")
        text = str(page.get("full_text") or page.get("clean_excerpt") or "")
        if not text:
            continue

        # 1. 科学/行业常识笔误
        for pat, desc in science_typo_patterns:
            m = pat.search(text)
            if m:
                key = (p_url, desc)
                if key not in seen_keys:
                    seen_keys.add(key)
                    defects.append({
                        "type": "science_typo",
                        "severity": "high",
                        "title": desc,
                        "evidence": m.group(0),
                        "url": p_url,
                    })

        # 2. 新广告法绝对化禁用词
        for bw in abs_words:
            bw_clean = bw.strip()
            if len(bw_clean) < 2:
                continue
            idx = text.find(bw_clean)
            if idx != -1:
                snip = text[max(0, idx - 15) : min(len(text), idx + len(bw_clean) + 15)]
                title = f"涉嫌违反新广告法绝对化禁用词「{bw_clean}」"
                key = (p_url, bw_clean)
                if key not in seen_keys:
                    seen_keys.add(key)
                    defects.append({
                        "type": "ad_law_banned_word",
                        "severity": "high",
                        "title": title,
                        "evidence": snip.strip(),
                        "url": p_url,
                    })

        # 3. 检查新闻/文章更新年份
        if sec == "news" or "news" in p_url.lower() or "books.asp" in p_url.lower():
            years = [int(y) for y in re.findall(r"\b(20[0-2]\d)[/-年]", text) if 2000 <= int(y) <= 2027]
            if years:
                y_max = max(years)
                if latest_news_year is None or y_max > latest_news_year:
                    latest_news_year = y_max
                    latest_news_url = p_url

    if latest_news_year is not None and latest_news_year < 2020:
        defects.append({
            "type": "stale_content",
            "severity": "medium",
            "title": f"官网内容长期陈旧断更（检出最新文章停留在 {latest_news_year} 年）",
            "evidence": f"最新可见年份：{latest_news_year}",
            "url": latest_news_url,
        })

    return defects


def _llm_refine_site_facts_and_defects(
    company_name: str,
    crawled_pages_meta: list[dict[str, Any]],
    existing_products: list[str],
    existing_certs: list[str],
) -> dict[str, Any]:
    """调用阿里百炼大模型按 JSON Schema 提纯官网事实并列出缺失家底（严禁编造）。"""
    load_dotenv_into_environ(REPO_ROOT / ".env")
    api_key = get_real_api_key("DASHSCOPE_API_KEY")
    default_missing = [
        "核心产品型号与关键技术参数对照表 [待人工补填]",
        "行业准入资质 / 权威检测报告编号 [待人工补填]",
        "与行业主流标杆型号平替对应关系表 [待人工补填]",
    ]
    if not api_key or not crawled_pages_meta:
        return {"missing_core_fields": default_missing}

    combined_chunks: list[str] = []
    for p in crawled_pages_meta[:12]:
        txt = str(p.get("clean_excerpt") or "")[:1000]
        if txt:
            combined_chunks.append(f"[{p.get('section')}] URL={p.get('url')}\n{txt}")
    context_text = "\n\n---\n\n".join(combined_chunks)[:9000]

    prompt = (
        f"你是严谨的工业 B2B 企业尽调助手。请严格只根据下方抓取到的「{company_name}」官网真实网页文本，"
        "提取结构化事实，绝对严禁编造网页里不存在的证书编号、牌号参数或产能数字。\n"
        "请输出纯 JSON 对象，包含以下字段：\n"
        "- company_intro: string（客观定位简介，剔除逗号堆砌口号）\n"
        "- warehouses: list[string]（网页中明确提到的产区或各地仓储配送中心）\n"
        "- products: list[string]（网页中真实提到的产品系列/名称）\n"
        "- certifications: list[string]（网页中明确提及的资质证书名称）\n"
        "- missing_core_fields: list[string]（对照工业采购要素如具体牌号渗透率/粒径公差表、食品级SC证号、进口牌号平替关系等，网页未写出的诚实列入并标注[待人工补填]）\n\n"
        f"官网抓回原文：\n{context_text}"
    )
    try:
        with httpx.Client(timeout=20.0, trust_env=False) as client:
            resp = client.post(
                "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": "qwen-plus",
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                },
            )
        if resp.status_code == 200:
            raw = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                if not parsed.get("missing_core_fields"):
                    parsed["missing_core_fields"] = default_missing
                return parsed
    except Exception:
        pass
    return {"missing_core_fields": default_missing}
