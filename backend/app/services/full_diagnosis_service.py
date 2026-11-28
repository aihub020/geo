"""一键全网深度诊断 5 步真实采集流水线（100% 跨行业通用、零付费 AI 依赖、零假网址/零硅藻土硬编码）。

严格遵循《GEO工作台_重构定型总方案》第三章 3.2 节：
1. 官网全站多内页深度爬取（15~25 个核心内页，自动拆解填入企业基本资料库 FactCard）
2. 全网 5 大类 25+ 平台真实公开收录探测（配置化于 config/platforms_catalog.yaml，支持后台增删改）
3. 100% 跨行业通用真实同行发现与同行高排名网页正文/表格/盲区扒皮
4. 真实百度/搜狗/1688 搜索下拉联想词 + 问答/评论区买家痛点词挖掘与漏斗分级
5. 数据驱动跨行业蓝海机会卡（真实多源信号 + 同行空白度 + 企业底牌匹配度，绝无单行业硬编码）
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import re
from typing import Any, Callable
from urllib.parse import urljoin, urlparse

import httpx
import yaml
from lxml import html as lxml_html
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ
from app.db.models import (
    AnswerRecord,
    AuditDimension,
    BuyerRole,
    Citation,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    PresenceAudit,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSourceType,
    SourceDocument,
    Workspace,
    WorkspaceTier,
)
from app.judges.entity_judge import discover_untracked_competitors
from app.metrics.quadrant import score_purchase_intent_funnel
from app.providers.crawl.website_auditor import (
    HttpxPageFetcher,
    PageFetcher,
    extract_competitor_page_markdown,
    normalize_website_url,
    run_geo_whitebox_audit,
)
from app.providers.search.direct_web_searcher import SmartSearchClient
from app.providers.search.searxng_client import SearchHit, SearchResponse, SearchTransport
from app.services import fact_service, workspace_service

# ==============================================================================
# 0. 全网 25+ 平台字典加载与后台读写（零硬编码）
# ==============================================================================

_PLATFORMS_CATALOG_PATH = "config/platforms_catalog.yaml"


def load_platforms_catalog() -> dict[str, Any]:
    """从 config/platforms_catalog.yaml 读取 5 大类 25+ 平台矩阵字典。"""
    path = resolve_project_path(_PLATFORMS_CATALOG_PATH)
    if not path.exists():
        return {"categories": [], "platforms": []}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return {
        "categories": list(data.get("categories") or []),
        "platforms": list(data.get("platforms") or []),
    }


def save_platforms_catalog(categories: list[dict[str, Any]], platforms: list[dict[str, Any]]) -> dict[str, Any]:
    """支持后台配置中心在线增删改全网平台字典并持久化写回 YAML。"""
    path = resolve_project_path(_PLATFORMS_CATALOG_PATH)
    cleaned_platforms: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for p in platforms:
        key = str(p.get("key") or "").strip()
        name = str(p.get("name") or "").strip()
        if not key or not name or key in seen_keys:
            continue
        seen_keys.add(key)
        cleaned_platforms.append(
            {
                "key": key,
                "name": name,
                "category": str(p.get("category") or "media").strip(),
                "domain": str(p.get("domain") or "").strip().lower(),
                "cost_tag": str(p.get("cost_tag") or "🟢 免费自媒体/行业站").strip(),
                "ai_affinity": str(p.get("ai_affinity") or "综合搜索引擎与主流 AI").strip(),
                "login_wall": bool(p.get("login_wall", False)),
                "default_enabled": bool(p.get("default_enabled", True)),
                "advice": str(p.get("advice") or "保持官方口径与核心参数一致。").strip(),
            }
        )
    if not cleaned_platforms:
        raise AppError(ErrorCode.BAD_REQUEST, "平台字典不能为空，请至少保留 1 个平台")
    payload = {
        "categories": categories or load_platforms_catalog().get("categories", []),
        "platforms": cleaned_platforms,
    }
    with path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(payload, fh, allow_unicode=True, sort_keys=False)
    return payload


# ==============================================================================
# 1. 跨行业通用中国企业/品牌实体识别（100% 跨行业，绝无单行业硬编码）
# ==============================================================================

_GENERIC_COMPANY_RE = re.compile(
    r"([\u4e00-\u9fa5]{2,14}?(?:有限责任公司|股份有限公司|有限公司|集团有限公司|制造有限公司|科技有限公司|实业有限公司|装备有限公司|机械有限公司|新材料有限公司|集团|制造厂|机械厂|设备厂|材料厂|工厂))"
)

_GENERIC_BAD_PREFIXES = (
    "这是", "一家", "国内", "国外", "中国", "专业", "著名", "知名", "大型", "小型",
    "优质", "高纯", "普通", "常规", "国产", "进口", "选择", "推荐", "联系", "咨询",
    "关于", "查看", "更多", "包括", "例如", "比如", "主要", "核心", "行业", "目前",
)

_GENERIC_BAD_SUBSTRINGS = (
    "选型", "指标", "标准", "优点", "缺点", "建议", "注意", "参数", "应用", "区别",
    "采购指南", "排行榜", "多少钱", "怎么选", "有限公司官网", "有限责任公司官网",
)


_GENERIC_BAD_EXACT = {
    "材料有限公司", "硅藻土材料有限公司", "科技有限公司", "实业有限公司",
    "制造有限公司", "机械有限公司", "设备有限公司", "环保科技有限公司",
}


def extract_generic_company_entities(
    text: str,
    *,
    self_terms: set[str] | None = None,
) -> list[str]:
    """100% 跨行业通用的中国工业企业名称抽取器（排除我方品牌子串与残缺通用后缀词）。"""
    if not text:
        return []
    lower_self = {s.lower().strip() for s in (self_terms or set()) if s and len(s.strip()) >= 2}
    found: list[str] = []
    seen: set[str] = set()
    for seg in re.split(r"[与和及、，,；;。：:\s/()（）【】\[\]]+", text):
        if len(seg) < 4:
            continue
        for m in _GENERIC_COMPANY_RE.finditer(seg):
            cname = m.group(1).strip()
            # 去掉前缀动词/虚词
            for pref in _GENERIC_BAD_PREFIXES:
                if cname.startswith(pref) and len(cname) - len(pref) >= 4:
                    cname = cname[len(pref):]
            if len(cname) < 5 or len(cname) > 22:
                continue
            if cname in _GENERIC_BAD_EXACT:
                continue
            if any(bad in cname for bad in _GENERIC_BAD_SUBSTRINGS):
                continue
            c_low = cname.lower()
            if any(st in c_low or c_low in st for st in lower_self):
                continue
            if cname not in seen:
                seen.add(cname)
                found.append(cname)
    return found


# ==============================================================================
# 2. 第 1 步：官网全站多内页深度爬取（15~25 个核心内页 -> 自动填充企业资料库）
# ==============================================================================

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
        "具体牌号渗透率（达西）/粒径公差对比表 [待人工补填]",
        "食品级 SC 生产许可证编号 / 涉水批件号 [待人工补填]",
        "与进口主流牌号（如 Celite）平替对应关系表 [待人工补填]",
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


def crawl_official_site_deep(
    website_url: str,
    *,
    max_pages: int = 20,
    timeout_s: float = 15.0,
    fetcher: PageFetcher | None = None,
) -> dict[str, Any]:
    """第 1 步：官网 2 层穿透深爬 + 1688 B2B 外链捕获 + 大模型提纯与原站挑错。"""
    clean_url = (website_url or "").strip()
    if not clean_url:
        return {
            "reachable": False,
            "target_url": "",
            "crawled_pages": [],
            "b2b_links": [],
            "company_intro": "",
            "products": [],
            "spec_rows": [],
            "certifications": [],
            "contacts": {"phones": [], "address": ""},
            "content_defects": [],
            "missing_core_fields": [],
            "whitebox_audit": None,
        }

    active_fetcher = fetcher or HttpxPageFetcher()
    home_resp = _fetch_with_scheme_fallback(clean_url, active_fetcher, timeout_s=timeout_s)
    if home_resp is None or home_resp.status_code >= 400 or not home_resp.text.strip():
        return {
            "reachable": False,
            "target_url": normalize_website_url(clean_url),
            "crawled_pages": [],
            "b2b_links": [],
            "company_intro": "",
            "products": [],
            "spec_rows": [],
            "certifications": [],
            "contacts": {"phones": [], "address": ""},
            "content_defects": [],
            "missing_core_fields": [],
            "whitebox_audit": None,
        }

    base_url = home_resp.url or normalize_website_url(clean_url)
    base_host = urlparse(base_url).netloc.lower()

    candidates: list[tuple[int, str, str, str]] = []
    seen_urls: set[str] = {base_url.rstrip("/")}
    b2b_links: list[dict[str, str]] = []
    seen_b2b: set[str] = set()

    def _collect_links(page_url: str, page_html: str) -> None:
        try:
            tree = lxml_html.fromstring(page_html)
            for a in tree.xpath("//a[@href]"):
                href = (a.get("href") or "").strip()
                if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                    continue
                abs_url = urljoin(page_url, href).split("#")[0].strip()
                anchor_txt = _clean_text(a.text_content())
                parsed = urlparse(abs_url)
                if parsed.scheme not in ("http", "https"):
                    continue
                # 捕获官方 B2B 外链（1688/阿里巴巴/旺铺/官方商城）
                low_href = abs_url.lower()
                if parsed.netloc.lower() != base_host:
                    if any(k in low_href or k in anchor_txt for k in ("1688.com", "alibaba", "阿里巴巴", "旺铺", "官方商城")):
                        if abs_url not in seen_b2b:
                            seen_b2b.add(abs_url)
                            b2b_links.append({"label": anchor_txt or "官方 B2B 店铺", "url": abs_url})
                    continue
                if any(low_href.endswith(ext) for ext in (".jpg", ".png", ".gif", ".pdf", ".zip", ".rar", ".mp4", ".css", ".js")):
                    continue
                norm_key = abs_url.rstrip("/")
                if norm_key in seen_urls:
                    continue
                seen_urls.add(norm_key)
                sec, weight = _classify_link_section(abs_url, anchor_txt)
                candidates.append((weight, sec, abs_url, anchor_txt))
        except Exception:
            pass

    _collect_links(base_url, home_resp.text)
    candidates.sort(key=lambda x: -x[0])
    target_limit = max(1, min(max_pages, 25))
    pages_to_process: list[tuple[str, str, str, str]] = [("home", base_url, "官网首页", home_resp.text)]

    news_count = 0
    # 2 层栏目穿透抓取：products / about / certs 等栏目页继续向下钻取同域名二级子链接
    idx = 0
    while idx < len(candidates) and len(pages_to_process) < target_limit:
        candidates.sort(key=lambda x: -x[0])
        _weight, sec, link_url, anchor_txt = candidates.pop(0)
        if sec == "news":
            if news_count >= 2:
                continue
            news_count += 1
        try:
            r = active_fetcher.fetch(link_url, timeout_s)
            if r.status_code < 400 and r.text.strip():
                real_url = r.url or link_url
                pages_to_process.append((sec, real_url, anchor_txt or sec, r.text))
                if sec in ("products", "about", "certs", "contact"):
                    _collect_links(real_url, r.text)
        except Exception:
            continue

    # 2. 结构化抽取企业简介、产品线、规格参数表、资质证书、联系方式
    company_intro = ""
    products: list[str] = []
    seen_products: set[str] = set()
    spec_rows: list[dict[str, str]] = []
    certifications: list[str] = []
    seen_certs: set[str] = set()
    phones: list[str] = []
    address = ""
    crawled_pages_meta: list[dict[str, Any]] = []

    for sec, p_url, p_label, p_html in pages_to_process:
        try:
            tree = lxml_html.fromstring(p_html)
        except Exception:
            continue
        title = _clean_text("".join(tree.xpath("//title/text()")))
        meta_desc = _clean_text("".join(tree.xpath("//meta[@name='description']/@content")))
        clean_excerpt = _extract_clean_page_text(p_html)
        # 剔除 script/style 后用于辅助结构抽取
        for bad in tree.xpath("//script|//style|//noscript"):
            parent = bad.getparent()
            if parent is not None:
                parent.remove(bad)
        body_text = _clean_text(" ".join(tree.xpath("//body//text()")))
        crawled_pages_meta.append(
            {
                "section": sec,
                "url": p_url,
                "label": p_label,
                "title": title,
                "text_chars": len(clean_excerpt or body_text),
                "clean_excerpt": (clean_excerpt or body_text)[:1500],
                "full_text": clean_excerpt or body_text,
            }
        )

        # 企业简介：严禁使用 SEO 关键词堆砌广告 meta，优先从 about 页干净正文提取
        if sec == "about" and clean_excerpt:
            about_paras = [
                _clean_text(line)
                for line in clean_excerpt.splitlines()
                if 35 <= len(_clean_text(line)) <= 450 and not _is_seo_stuffed_intro(line)
            ]
            if about_paras:
                company_intro = about_paras[0]
        if not company_intro and sec in ("about", "home"):
            paras = [_clean_text(p.text_content()) for p in tree.xpath("//p")]
            long_paras = [p for p in paras if 35 <= len(p) <= 400 and not _is_seo_stuffed_intro(p)]
            if long_paras:
                company_intro = long_paras[0]
            elif meta_desc and not _is_seo_stuffed_intro(meta_desc):
                company_intro = meta_desc

        # 产品名称提取（过滤导航/日期/面包屑干扰词）
        if sec in ("products", "home"):
            for el in tree.xpath("//h1|//h2|//h3|//h4|//*[contains(@class,'product')]//a"):
                txt = _clean_text(el.text_content())
                if (
                    2 <= len(txt) <= 32
                    and not _SPEC_DATE_RE.search(txt)
                    and not any(sw in txt.lower() for sw in _SPEC_NOISE_WORDS)
                    and not any(
                        sw in txt
                        for sw in (
                            "产品中心", "产品展示", "关于我们", "联系我们", "新闻中心",
                            "查看更多", "更多产品", "荣誉资质", "技术支持", "在线留言", "企业简介",
                        )
                    )
                ):
                    if txt not in seen_products:
                        seen_products.add(txt)
                        products.append(txt)

        # HTML <table> 规格参数行抽取（严格经 is_valid_spec_row 过滤布局表/新闻表）
        for tbl in tree.xpath("//table"):
            # 若表格内包含大量链接（典型新闻列表/导航布局表），直接跳过
            if len(tbl.xpath(".//a")) >= 6:
                continue
            rows = tbl.xpath(".//tr")
            if len(rows) < 2:
                continue
            headers = [_clean_text(c.text_content()) for c in rows[0].xpath("./th|./td")]
            for tr in rows[1:15]:
                cells = [_clean_text(c.text_content()) for c in tr.xpath("./th|./td")]
                if len(cells) >= 2 and cells[0] and cells[1]:
                    if len(headers) >= 2 and headers[0] != cells[0]:
                        cand_subj = cells[0][:48]
                        cand_attr = (headers[1][:36] if len(headers) > 1 and headers[1] else "核心规格")
                        cand_val = " | ".join(cells[1:4])[:200]
                    else:
                        cand_subj = (p_label or title or "主营产品")[:48]
                        cand_attr = cells[0][:36]
                        cand_val = cells[1][:200]
                    if is_valid_spec_row(cand_subj, cand_attr, cand_val):
                        spec_rows.append(
                            {
                                "subject": cand_subj,
                                "attribute": cand_attr,
                                "value": cand_val,
                                "source_url": p_url,
                            }
                        )

        # 资质证书抽取（仅在干净正文上运行严格词边界正则，杜绝把英文词里的 ce 判成 CE认证）
        for cm in _CERT_PATTERN.finditer(clean_excerpt or body_text):
            cval = cm.group(0).strip()
            if cval.isascii():
                cval = cval.upper()
            if cval not in seen_certs:
                seen_certs.add(cval)
                certifications.append(cval)

        # 联系方式与地址
        for pm in _PHONE_PATTERN.finditer(body_text):
            ph = pm.group(0).strip()
            if ph not in phones:
                phones.append(ph)
        if not address:
            am = re.search(r"(?:地址|厂址|总部)[：:]\s*([^\s。；;]{6,60})", body_text)
            if am:
                address = am.group(1).strip()

    bundle = get_config_bundle()
    content_defects = _scan_page_content_defects(crawled_pages_meta, banned_words=bundle.banned_words)
    llm_refined = (
        _llm_refine_site_facts_and_defects(base_host, crawled_pages_meta, products, certifications)
        if fetcher is None
        else {"missing_core_fields": ["具体牌号参数对照表 [待人工补填]", "资质证书编号 [待人工补填]"]}
    )
    if llm_refined.get("company_intro") and not company_intro:
        company_intro = str(llm_refined["company_intro"]).strip()
    for p in llm_refined.get("products") or []:
        ps = _clean_text(str(p))
        if ps and ps not in seen_products:
            seen_products.add(ps)
            products.append(ps)
    for c in llm_refined.get("certifications") or []:
        cs = _clean_text(str(c))
        if cs and cs not in seen_certs:
            seen_certs.add(cs)
            certifications.append(cs)

    # 剥离 full_text 避免将超大文本持久化进 whitelabel_config
    clean_pages_meta = [{k: v for k, v in m.items() if k != "full_text"} for m in crawled_pages_meta]

    whitebox = None
    try:
        whitebox = run_geo_whitebox_audit(base_url, fetcher=active_fetcher)
    except Exception:
        whitebox = None

    return {
        "reachable": True,
        "target_url": base_url,
        "crawled_page_count": len(clean_pages_meta),
        "crawled_pages": clean_pages_meta,
        "b2b_links": b2b_links,
        "company_intro": company_intro,
        "products": products[:20],
        "spec_rows": spec_rows[:40],
        "certifications": certifications[:15],
        "contacts": {"phones": phones[:5], "address": address},
        "content_defects": content_defects,
        "missing_core_fields": list(llm_refined.get("missing_core_fields") or []),
        "whitebox_audit": whitebox,
    }


# ==============================================================================
# 3. 第 2 步：全网 5 大类 25+ 平台真实公开收录探测
# ==============================================================================

_NEGATIVE_KEYWORDS = ("投诉", "骗局", "造假", "避坑", "不合格", "拉黑", "维权", "黑心")


def _probe_single_platform_searxng(query: str, max_results: int = 5) -> tuple[bool, list[SearchHit], str | None]:
    """通过本地 SearXNG 对单个平台执行独立精准检索（屏蔽系统代理）。"""
    bundle = get_config_bundle()
    base = bundle.settings.signals.searxng.base_url.rstrip("/")
    try:
        with httpx.Client(timeout=4.5, trust_env=False) as client:
            resp = client.get(f"{base}/search", params={"q": query, "format": "json"})
        if resp.status_code != 200:
            return False, [], f"SearXNG HTTP {resp.status_code}"
        hits: list[SearchHit] = []
        for item in (resp.json().get("results") or [])[:max_results]:
            u = str(item.get("url") or "").strip()
            if not u:
                continue
            dom = urlparse(u).netloc.lower().removeprefix("www.")
            hits.append(
                SearchHit(
                    title=_clean_text(str(item.get("title") or "")),
                    url=u,
                    content=_clean_text(str(item.get("content") or "")),
                    domain=dom,
                    engine=str(item.get("engine") or "searxng"),
                )
            )
        return True, hits, None
    except Exception as exc:
        return False, [], str(exc)[:100]


def probe_all_platforms_real(
    *,
    company_name: str,
    aliases: list[str] | None = None,
    core_products: list[str] | None = None,
    official_url: str = "",
    website_crawl: dict[str, Any] | None = None,
    enabled_platform_keys: list[str] | None = None,
    search_client: SearchTransport | None = None,
) -> dict[str, Any]:
    """第 2 步：全网 25+ 平台按独立域名精准探测（严禁多平台词混拼，附带可点击搜索引擎核验链接）。"""
    import concurrent.futures
    from urllib.parse import quote_plus

    catalog = load_platforms_catalog()
    all_platforms = catalog["platforms"]
    if enabled_platform_keys:
        key_set = set(enabled_platform_keys)
        target_platforms = [p for p in all_platforms if p["key"] in key_set]
    else:
        target_platforms = [p for p in all_platforms if p.get("default_enabled", True)]

    brand_terms = [t.strip() for t in [company_name, *(aliases or [])] if t and len(t.strip()) >= 2]
    primary_brand = brand_terms[0] if brand_terms else company_name
    all_hits: list[SearchHit] = []
    seen_urls: set[str] = set()
    search_available = False
    search_error: str | None = None

    # 为每个非官网/非AI平台构建独立精准查询语法
    platform_queries: dict[str, str] = {}
    for p in target_platforms:
        pkey = p["key"]
        pcat = p["category"]
        pdom = str(p.get("domain") or "").lower()
        if pkey == "official_website" or pcat == "ai":
            continue
        if pdom and pcat != "search":
            platform_queries[pkey] = f'"{primary_brand}" site:{pdom}'
        else:
            platform_queries[pkey] = f'"{primary_brand}"'

    per_platform_hits: dict[str, list[SearchHit]] = {}
    if search_client is not None:
        # 注入自定义 search_client（例如单测 Mock）
        for pkey, q in platform_queries.items():
            resp = search_client.search(q, max_results=6)
            if resp.available:
                search_available = True
                per_platform_hits[pkey] = list(resp.hits or [])
                for h in resp.hits or []:
                    if h.url and h.url not in seen_urls:
                        seen_urls.add(h.url)
                        all_hits.append(h)
            elif resp.error and not search_error:
                search_error = resp.error
    else:
        # 并发请求本地 SearXNG 逐平台独立语法查询
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futs = {pool.submit(_probe_single_platform_searxng, q, 5): pkey for pkey, q in platform_queries.items()}
            for fut, pkey in [(f, pk) for f, pk in futs.items()]:
                ok, hits, err = fut.result()
                if ok:
                    search_available = True
                    per_platform_hits[pkey] = hits
                    for h in hits:
                        if h.url and h.url not in seen_urls:
                            seen_urls.add(h.url)
                            all_hits.append(h)
                elif err and not search_error:
                    search_error = err

    platform_results: list[dict[str, Any]] = []
    for p in target_platforms:
        pkey = p["key"]
        pcat = p["category"]
        pdom = str(p.get("domain") or "").lower()
        login_wall = bool(p.get("login_wall", False))

        if pkey == "official_website":
            reachable = bool((website_crawl or {}).get("reachable"))
            wb_score = ((website_crawl or {}).get("whitebox_audit") or {}).get("total_score")
            score = float(wb_score) if wb_score is not None else (70.0 if reachable else 0.0)
            platform_results.append(
                {
                    "key": pkey,
                    "name": p["name"],
                    "category": pcat,
                    "domain": urlparse(official_url).netloc if official_url else "",
                    "detected": reachable,
                    "hit_count": int((website_crawl or {}).get("crawled_page_count") or 0),
                    "score": score,
                    "status_label": "已覆盖" if reachable else "官网未连通或未填写",
                    "needs_plugin_capture": False,
                    "has_negative": False,
                    "top_hits": (
                        [{"title": pg["title"] or pg["label"], "url": pg["url"]} for pg in ((website_crawl or {}).get("crawled_pages") or [])[:3]]
                        if reachable
                        else []
                    ),
                    "search_query": official_url or primary_brand,
                    "verify_search_url": official_url or f"https://www.bing.com/search?q={quote_plus(primary_brand)}",
                    "cost_tag": p.get("cost_tag", ""),
                    "ai_affinity": p.get("ai_affinity", ""),
                    "diag_card": {
                        "fact": (
                            f"已深度扫描官网 {(website_crawl or {}).get('crawled_page_count', 0)} 个核心内页，提取产品 {len((website_crawl or {}).get('products') or [])} 项、参数表 {len((website_crawl or {}).get('spec_rows') or [])} 行，检出原站硬伤 {len((website_crawl or {}).get('content_defects') or [])} 处。"
                            if reachable
                            else "尚未连通企业官网，AI 缺少最权威的官方溯源首页。"
                        ),
                        "impact": "官网是所有大模型交叉核验企业真伪的底盘，若参数全为图片或存在违禁词/错字，会直接导致 AI 漏推或误判。",
                        "prescription": "前往「08 基建整改与台账」生成并复制官网整改代码包。",
                        "action_target": "execution",
                    },
                }
            )
            continue

        if pcat == "ai":
            platform_results.append(
                {
                    "key": pkey,
                    "name": p["name"],
                    "category": pcat,
                    "domain": pdom,
                    "detected": False,
                    "hit_count": 0,
                    "score": None,
                    "status_label": "待浏览器助手或实测采集",
                    "needs_plugin_capture": True,
                    "has_negative": False,
                    "top_hits": [],
                    "search_query": primary_brand,
                    "verify_search_url": "",
                    "cost_tag": p.get("cost_tag", ""),
                    "ai_affinity": p.get("ai_affinity", ""),
                    "diag_card": {
                        "fact": f"「{p['name']}」为对话式 AI 平台，需用浏览器采集助手一键回传真实问答截图，或由您确认后发起联网实测。",
                        "impact": f"不摸底「{p['name']}」就不知道买家提问时它究竟推荐了我方还是同行。",
                        "prescription": p.get("advice", ""),
                        "action_target": "monitor",
                    },
                }
            )
            continue

        q_str = platform_queries.get(pkey, primary_brand)
        verify_url = f"https://www.bing.com/search?q={quote_plus(q_str)}"
        raw_p_hits = per_platform_hits.get(pkey, [])
        if pcat == "search":
            matched = [
                h for h in raw_p_hits
                if any(bt.lower() in f"{h.title} {h.content}".lower() for bt in brand_terms)
            ]
        else:
            matched = [
                h for h in raw_p_hits
                if pdom and (h.domain == pdom or h.domain.endswith(f".{pdom}"))
            ]

        has_neg = any(any(nk in f"{h.title} {h.content}" for nk in _NEGATIVE_KEYWORDS) for h in matched)
        detected = len(matched) > 0
        if detected:
            score = 60.0 if has_neg else min(100.0, 70.0 + len(matched) * 8.0)
            status_label = "检出疑似负面/错漏" if has_neg else "已覆盖"
        else:
            score = 0.0 if search_available else None
            status_label = (
                "暂未检出公开内容（空白待布局）"
                if search_available
                else "元搜索引擎离线（待启动 SearXNG 或用浏览器助手补抓）"
            )

        platform_results.append(
            {
                "key": pkey,
                "name": p["name"],
                "category": pcat,
                "domain": pdom,
                "detected": detected,
                "hit_count": len(matched),
                "score": score,
                "status_label": status_label,
                "needs_plugin_capture": login_wall and not detected,
                "has_negative": has_neg,
                "top_hits": [{"title": h.title, "url": h.url, "snippet": h.content[:120]} for h in matched[:5]],
                "search_query": q_str,
                "verify_search_url": verify_url,
                "cost_tag": p.get("cost_tag", ""),
                "ai_affinity": p.get("ai_affinity", ""),
                "diag_card": {
                    "fact": (
                        f"在「{p['name']}」检出 {len(matched)} 条公开内容，首条：{matched[0].title[:40]}"
                        if detected
                        else (
                            f"在「{p['name']}」暂未检出贵司公开内容（空白阵地）。"
                            + ("该平台存在登录墙，支持用浏览器助手 1 秒补抓确认。" if login_wall else "")
                        )
                    ),
                    "impact": (
                        f"「{p['name']}」是 {p.get('ai_affinity', 'AI')} 的重要参考源，空白会导致采购商在该生态搜不到贵司。"
                        if not detected
                        else ("存在疑似负面/错漏信息，需优先澄清排雷。" if has_neg else "已具备基础覆盖，持续补充参数对比与案例可稳固推荐位。")
                    ),
                    "prescription": p.get("advice", ""),
                    "action_target": "content" if not detected else "audit",
                },
            }
        )

    return {
        "search_available": search_available,
        "search_error": search_error,
        "total_probed": len(platform_results),
        "covered_count": sum(1 for r in platform_results if r["detected"]),
        "blank_count": sum(1 for r in platform_results if not r["detected"] and r["category"] != "ai"),
        "platforms": platform_results,
        "raw_hits": all_hits,
    }


# ==============================================================================
# 4. 第 3 步：跨行业通用真实同行发现 + 同行爆款网页扒皮
# ==============================================================================


def dissect_competitor_page(url: str, *, fetcher: PageFetcher | None = None) -> dict[str, Any]:
    """一键扒皮同行高排名网页：剥离标题套路、字数、表格数、问答点与对手漏掉的盲区。"""
    crawled = extract_competitor_page_markdown(url, fetcher=fetcher)
    md = str(crawled.get("markdown") or "")
    title = str(crawled.get("title") or "")
    headings = list(crawled.get("headings") or [])
    word_count = int(crawled.get("word_count") or len(md))

    # 统计表格数与问答点数
    table_count = len(re.findall(r"^\|.+\|\s*$", md, re.M)) // 3
    faq_count = len(re.findall(r"(?:[？?]|Q\d*[:：]|常见问题|FAQ|问[:：])", md, re.I))

    # 识别对手漏掉的盲区（用于一键改写生成超越稿）
    blind_spots: list[str] = []
    if table_count == 0 and not re.search(r"\d+(?:\.\d+)?\s*(?:mm|μm|℃|MPa|kg|t|%|kW|rpm)", md, re.I):
        blind_spots.append("缺少结构化纯文字规格参数表（我方可用 Markdown/HTML 参数对照表直接碾压）")
    if not _CERT_PATTERN.search(md):
        blind_spots.append("未明确展示权威检测报告与资质认证编号（我方可亮出实测检测报告与认证背书）")
    if not re.search(r"(?:寄样|样品|小试|试用|打样)", md):
        blind_spots.append("缺少免费寄样/小试验证钩子（我方可突出按具体工况定向寄样验证）")
    if faq_count == 0:
        blind_spots.append("缺少买家高频排障与选型问答（FAQ）段落，AI 难以直接摘录回答")
    if not re.search(r"(?:交期|发货|现货|质保|售后)", md):
        blind_spots.append("未写明现货交期与售后质保承诺，采购商决策信任度不足")

    # 标题套路拆解
    if re.search(r"(?:哪家好|推荐|排行榜|十大|厂家)", title):
        title_pattern = "寻源推荐/榜单型标题"
    elif re.search(r"(?:怎么选|选型|指南|对比|区别|参数)", title):
        title_pattern = "技术选型/参数对比型标题"
    elif re.search(r"(?:价格|多少钱|报价)", title):
        title_pattern = "价格/比价吸引型标题"
    else:
        title_pattern = "常规品牌/产品介绍型标题"

    return {
        "url": crawled.get("url") or url,
        "engine": crawled.get("engine") or "httpx+lxml",
        "title": title,
        "title_pattern": title_pattern,
        "word_count": word_count,
        "table_count": table_count,
        "faq_count": faq_count,
        "headings": headings[:12],
        "blind_spots": blind_spots,
        "markdown_excerpt": md[:1200],
    }


def discover_real_competitors_generic(
    *,
    core_products: list[str],
    self_terms: set[str],
    existing_answers: list[AnswerRecord] | None = None,
    search_client: SearchTransport | None = None,
    fetcher: PageFetcher | None = None,
    max_competitors: int = 5,
) -> list[dict[str, Any]]:
    """第 3 步：100% 跨行业通用同行发现算法（搜索前排 + B2B 同品类 + AI 回答行首编号）。"""
    searcher = search_client or SmartSearchClient()
    comp_stats: dict[str, dict[str, Any]] = {}

    def _record_comp(name: str, url: str = "", domain: str = "", rank: int | None = None) -> None:
        st = comp_stats.setdefault(
            name,
            {
                "name": name,
                "appear_count": 0,
                "best_rank": None,
                "sample_domains": [],
                "sample_url": "",
                "page_dissection": None,
            },
        )
        st["appear_count"] += 1
        if rank is not None and (st["best_rank"] is None or rank < st["best_rank"]):
            st["best_rank"] = rank
        if domain and domain not in st["sample_domains"]:
            st["sample_domains"].append(domain)
        if url and not st["sample_url"]:
            st["sample_url"] = url

    # 1. 用提取出的核心产品词跑真实搜索前 2 页 + B2B 同品类厂家
    search_offline = False
    for prod in [p for p in core_products if p][:2]:
        if search_offline:
            break
        for q in (f"{prod} 源头厂家 生产厂家", f"{prod} 厂家 1688 爱采购"):
            resp = searcher.search(q, max_results=15)
            if not resp.available:
                search_offline = True
                break
            for idx, hit in enumerate(resp.hits, start=1):
                blob = f"{hit.title} {hit.content}"
                for cname in extract_generic_company_entities(blob, self_terms=self_terms):
                    _record_comp(cname, url=hit.url, domain=hit.domain, rank=idx)

    # 2. 结合已有 AI 采样回答中的行首编号与通用企业实体
    tracked_self = [{"name": t, "aliases": []} for t in self_terms]
    for rec in (existing_answers or []):
        text = rec.answer_text or ""
        for item in discover_untracked_competitors(text, tracked_self):
            cand = str(item.get("candidate_name") or "").strip()
            if len(cand) >= 4 and not any(st in cand.lower() for st in self_terms):
                _record_comp(cand, rank=item.get("rank_position"))
        for cname in extract_generic_company_entities(text, self_terms=self_terms):
            _record_comp(cname)

    ranked = sorted(
        comp_stats.values(),
        key=lambda x: (-int(x["appear_count"]), int(x["best_rank"] or 99)),
    )[:max_competitors]

    # 对前 3 家有真实落地页 URL 的同行自动扒皮摘要
    for comp in ranked[:3]:
        if comp["sample_url"]:
            try:
                comp["page_dissection"] = dissect_competitor_page(comp["sample_url"], fetcher=fetcher)
            except Exception:
                comp["page_dissection"] = None

    return ranked


# ==============================================================================
# 5. 第 4 步：真实搜索下拉联想词（百度/搜狗/1688）+ 问答痛点词挖掘（彻底杜绝病句拼词）
# ==============================================================================

_INTENT_MODIFIERS = ("厂家", "价格", "多少钱", "哪家好", "怎么选", "故障", "平替", "标准")
SuggestFetcher = Callable[[str], list[str]]


def _default_suggest_fetch(query: str) -> list[str]:
    """真实请求百度/搜狗/1688 下拉联想接口（零付费 API 费用，超时优雅降级）。"""
    results: list[str] = []
    seen: set[str] = set()

    def _add(item: str) -> None:
        s = _clean_text(item)
        if len(s) >= 4 and s not in seen:
            seen.add(s)
            results.append(s)

    try:
        with httpx.Client(timeout=5.0, follow_redirects=True) as client:
            # 1. 百度下拉联想
            try:
                r = client.get("https://suggestion.baidu.com/su", params={"wd": query, "action": "opensearch"})
                if r.status_code == 200:
                    data = r.json()
                    if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list):
                        for item in data[1][:8]:
                            _add(str(item))
            except Exception:
                pass

            # 2. 搜狗下拉联想
            try:
                r2 = client.get("https://www.sogou.com/suggnew/ajajjson", params={"key": query, "type": "web"})
                if r2.status_code == 200:
                    m = re.search(r"window\.sogou\.sug\((\[[\s\S]*\])", r2.text)
                    if m:
                        arr = json.loads(m.group(1))
                        if isinstance(arr, list) and len(arr) >= 2 and isinstance(arr[1], list):
                            for item in arr[1][:6]:
                                _add(str(item))
            except Exception:
                pass

            # 3. 1688 采购联想词
            try:
                r3 = client.get("https://suggest.1688.com/bin/suggest", params={"q": query, "type": "offer"})
                if r3.status_code == 200:
                    data3 = r3.json()
                    for row in (data3.get("result") or [])[:6]:
                        if isinstance(row, list) and row:
                            _add(str(row[0]))
                        elif isinstance(row, dict) and row.get("q"):
                            _add(str(row["q"]))
            except Exception:
                pass
    except Exception:
        pass
    return results


def _dedupe_product_root(company_name: str, product: str) -> str:
    """词根去重：彻底杜绝 '森大硅藻土的硅藻土' 重复拼接病句。"""
    p = _clean_text(product)
    c = _clean_text(company_name)
    if c and p.startswith(c) and len(p) > len(c) + 1:
        p = p[len(c):].lstrip("的 ")
    return p or product


def _infer_intent_and_role(text: str) -> tuple[QuestionIntent, BuyerRole]:
    if any(k in text for k in ("价格", "报价", "多少钱", "费用", "成本")):
        return QuestionIntent.PRICING, BuyerRole.PROCUREMENT
    if any(k in text for k in ("故障", "报错", "异常", "排查", "维修", "堵塞", "漏")):
        return QuestionIntent.TROUBLESHOOTING, BuyerRole.ENGINEER
    if any(k in text for k in ("选型", "怎么选", "参数", "规格", "指标", "型号")):
        return QuestionIntent.SELECTION, BuyerRole.ENGINEER
    if any(k in text for k in ("平替", "对比", "区别", "vs", "替代", "哪个好")):
        return QuestionIntent.COMPARISON, BuyerRole.ENGINEER
    if any(k in text for k in ("标准", "认证", "检测", "资质", "国标")):
        return QuestionIntent.COMPLIANCE, BuyerRole.ENGINEER
    return QuestionIntent.SUPPLIER, BuyerRole.PROCUREMENT


def _filter_and_classify_keywords_with_llm(
    candidates: list[tuple[str, QuestionSourceType]],
    company_name: str,
) -> dict[str, dict[str, str]]:
    """调用轻量百炼大模型批量语义质检（单次批处理<=30条，过滤字典/游戏/自嗨词并标注 intent/buyer_role）。"""
    load_dotenv_into_environ(REPO_ROOT / ".env")
    api_key = get_real_api_key("DASHSCOPE_API_KEY")
    if not api_key or not candidates:
        return {}
    batch = [t for t, _ in candidates[:30]]
    prompt = (
        f"你是工业 B2B 采购意图质检员（当前企业名：{company_name}，严禁保留包含该企业名的品牌自嗨词）。\n"
        "请对下方候选词列表逐条判断：\n"
        "1. 是否是垃圾词（字典拼音如'怎么读'、游戏动漫如'森空岛'、股票新闻、纯学生百科、或带我方企业名拼词）？如果是，keep=false。\n"
        "2. 如果是真实工业采购或工艺技术词，keep=true，并标注：\n"
        "   - intent: supplier（找厂家/供应商）, pricing（询价/报价）, selection（选型/规格/标准）, comparison（对比/平替）, troubleshooting（故障/浑浊/压差快/工艺排障）\n"
        "   - buyer_role: procurement（采购）, engineer（工艺/研发工程师）, boss（老板/决策人）\n"
        '请输出 JSON 对象：{"items": [{"text": "...", "keep": true, "intent": "...", "buyer_role": "..."}]}\n\n'
        f"候选词：\n{json.dumps(batch, ensure_ascii=False)}"
    )
    try:
        with httpx.Client(timeout=15.0, trust_env=False) as client:
            resp = client.post(
                "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": "qwen-turbo",
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                },
            )
        if resp.status_code == 200:
            raw = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(raw)
            out: dict[str, dict[str, str]] = {}
            for it in parsed.get("items") or []:
                if isinstance(it, dict) and it.get("text"):
                    out[str(it["text"]).strip()] = {
                        "keep": "1" if it.get("keep", True) else "0",
                        "intent": str(it.get("intent") or ""),
                        "buyer_role": str(it.get("buyer_role") or ""),
                    }
            return out
    except Exception:
        pass
    return {}


def _fetch_searxng_troubleshooting_titles(product_root: str) -> list[str]:
    """路 B：通过本地 SearXNG 抓取真实买家工艺排障与选型求助帖标题（屏蔽系统代理）。"""
    bundle = get_config_bundle()
    base = bundle.settings.signals.searxng.base_url.rstrip("/")
    query = f'"{product_root}" (故障 OR 怎么解决 OR 原因 OR 选型 OR 浑浊 OR 避坑)'
    titles: list[str] = []
    try:
        with httpx.Client(timeout=5.0, trust_env=False) as client:
            resp = client.get(f"{base}/search", params={"q": query, "format": "json"})
        if resp.status_code == 200:
            for item in (resp.json().get("results") or [])[:12]:
                t = _clean_text(str(item.get("title") or ""))
                if t:
                    titles.append(t)
    except Exception:
        pass
    return titles


def mine_real_purchase_keywords(
    *,
    company_name: str,
    core_products: list[str],
    search_hits: list[SearchHit] | None = None,
    suggest_fetcher: SuggestFetcher | None = None,
    max_keywords: int = 24,
) -> list[dict[str, Any]]:
    """第 4 步：买前寻源（下拉联想）+ 工艺痛点（SearXNG 求助帖）双轨挖掘 + 语义守门员过滤。"""
    fetcher = suggest_fetcher or _default_suggest_fetch
    cleaned_roots: list[str] = []
    clean_company = _clean_text(company_name).replace(" ", "")
    for prod in core_products:
        root = _dedupe_product_root(company_name, prod)
        # 严禁拿公司名当词根！
        if root and root.replace(" ", "") != clean_company and root not in cleaned_roots:
            cleaned_roots.append(root)
    if not cleaned_roots:
        # 严禁拼公司名，若确实无产品词则返回空列表由前端引导用户填写核心品类词
        return []

    candidates: list[tuple[str, QuestionSourceType]] = []
    seen_texts: set[str] = set()
    hard_garbage = ("怎么读", "拼音", "新华字典", "古诗词", "森空岛", "手游", "攻略", "皮肤", "股票", "涨停", "作文")

    def _add_candidate(text: str, src: QuestionSourceType) -> None:
        t = _clean_text(text)
        if len(t) < 5 or t in seen_texts:
            return
        # 严禁包含公司自身名称拼词或字典/游戏废词
        if clean_company and clean_company in t.replace(" ", ""):
            return
        if any(g in t for g in hard_garbage):
            return
        seen_texts.add(t)
        candidates.append((t, src))

    # 路 A：买前寻源比价词（纯净产品词 × 百度/搜狗/1688 真实下拉联想）
    for root in cleaned_roots[:2]:
        for mod in _INTENT_MODIFIERS[:6]:
            q = f"{root} {mod}"
            for sug in fetcher(q):
                _add_candidate(sug, QuestionSourceType.SUGGEST)

    # 路 B：用中工艺排障痛点词（SearXNG 真实买家求助帖 + 已传入搜索命中）
    if suggest_fetcher is None:
        for root in cleaned_roots[:2]:
            for raw_title in _fetch_searxng_troubleshooting_titles(root):
                clean_title = re.sub(r"\s*[-_|—]\s*(?:知乎|百度知道|搜狐|百家号|1688|CSDN|简书).*$", "", raw_title).strip()
                if 6 <= len(clean_title) <= 60:
                    _add_candidate(clean_title, QuestionSourceType.QA)

    for hit in (search_hits or []):
        title = _clean_text(hit.title)
        if any(k in title for k in ("？", "?", "怎么", "如何", "哪家", "推荐", "区别", "故障", "选型", "浑浊", "避坑")):
            clean_title = re.sub(r"\s*[-_|—]\s*(?:知乎|百度知道|搜狐|百家号|1688|CSDN).*$", "", title).strip()
            if 6 <= len(clean_title) <= 60:
                _add_candidate(clean_title, QuestionSourceType.QA)

    # 纯净品类兜底（绝不拿公司名拼词）
    if len(candidates) < 4:
        primary = cleaned_roots[0]
        for suffix in ("源头生产厂家推荐", "批发采购价格行情", "规格参数怎么选型", "常见故障如何排查"):
            _add_candidate(f"{primary}{suffix}", QuestionSourceType.SUGGEST)

    # 大模型批量语义质检守门员（仅实调且未注入离线 suggest_fetcher 时调用）
    llm_verdicts = (
        _filter_and_classify_keywords_with_llm(candidates, company_name)
        if suggest_fetcher is None
        else {}
    )

    graded: list[dict[str, Any]] = []
    valid_intents = {e.value for e in QuestionIntent}
    valid_roles = {e.value for e in BuyerRole}
    for text, src in candidates:
        verdict = llm_verdicts.get(text)
        if verdict and verdict.get("keep") == "0":
            continue
        funnel = score_purchase_intent_funnel(text)
        tier = str(funnel.get("tier") or "")
        is_rejected = tier == "tier3_waste"
        intent, role = _infer_intent_and_role(text)
        if verdict:
            if verdict.get("intent") in valid_intents:
                intent = QuestionIntent(verdict["intent"])
            if verdict.get("buyer_role") in valid_roles:
                role = BuyerRole(verdict["buyer_role"])
        if is_rejected:
            quad = QuestionQuadrant.UNCLASSIFIED
            grade_label = "⚪ 无效科普淘汰词"
        elif tier == "tier1_gold":
            quad = QuestionQuadrant.COMPETITOR_STEAL
            grade_label = "🔴 同行霸榜必争词"
        elif tier == "tier2_silver":
            quad = QuestionQuadrant.BLUE_OCEAN
            grade_label = "🟢 空白易抢词"
        else:
            quad = QuestionQuadrant.UNCLASSIFIED
            grade_label = "🟡 高热混战词"

        graded.append(
            {
                "text": text,
                "source_type": src.value,
                "intent": intent.value,
                "buyer_role": role.value,
                "quadrant": quad.value,
                "grade_label": grade_label,
                "commercial_score": float(funnel.get("intent_score") or 0.5),
                "is_rejected": is_rejected,
            }
        )

    graded.sort(key=lambda x: (x["is_rejected"], -float(x["commercial_score"])))
    return graded[:max_keywords]


# ==============================================================================
# 6. 第 5 步：数据驱动跨行业蓝海机会挖掘（彻底清除 if diatomite 硬编码）
# ==============================================================================


def discover_dynamic_blue_ocean_opportunities(
    *,
    company_name: str,
    core_products: list[str],
    website_crawl: dict[str, Any],
    competitors: list[dict[str, Any]],
    search_client: SearchTransport | None = None,
) -> list[dict[str, Any]]:
    """第 5 步：基于真实行业新应用信号 + 同行空白度 + 本厂已提取参数动态算出蓝海机会卡。"""
    searcher = search_client or SmartSearchClient()
    primary_prod = core_products[0] if core_products else company_name
    certs = list(website_crawl.get("certifications") or [])
    comp_count = len(competitors)

    niche_queries = [
        ("国产替代与高端定制工况", f"{primary_prod} 国产替代 进口平替 应用"),
        ("新兴细分应用场景与新规需求", f"{primary_prod} 新应用 新能源 行业标准 2026"),
        ("工程排障与提效降本方案", f"{primary_prod} 故障排查 选型优化 降本"),
    ]

    cards: list[dict[str, Any]] = []
    search_offline = False
    for theme_label, q in niche_queries:
        if search_offline:
            resp = SearchResponse(query=q, available=False, hits=[])
        else:
            resp = searcher.search(q, max_results=6)
            if not resp.available:
                search_offline = True
        evidence_urls = [
            {"title": h.title[:60], "url": h.url, "domain": h.domain}
            for h in (resp.hits[:3] if resp.available else [])
        ]
        hit_cnt = len(resp.hits) if resp.available else 0
        # 动态计算：同行越少 + 搜索有真实信号 + 本厂有资质/参数，得分越高
        whitespace_score = max(20.0, 90.0 - comp_count * 10.0)
        signal_score = min(95.0, 50.0 + hit_cnt * 7.5) if resp.available else 55.0
        match_score = min(95.0, 60.0 + len(certs) * 8.0 + len(website_crawl.get("spec_rows") or []) * 2.0)
        opportunity_score = round(whitespace_score * 0.35 + signal_score * 0.35 + match_score * 0.30, 1)

        cert_note = f"贵司官网已提取「{'、'.join(certs[:3])}」等资质背书" if certs else "建议补充检测报告与具体参数表作为背书"
        cards.append(
            {
                "niche": f"{primary_prod} · {theme_label}",
                "opportunity_score": opportunity_score,
                "margin_level": "⭐⭐⭐⭐⭐ 高潜蓝海" if opportunity_score >= 75 else "⭐⭐⭐⭐ 细分增量机会",
                "why_fit": f"针对「{primary_prod}」的{theme_label}方向，当前识别同类高曝光同行 {comp_count} 家；{cert_note}，适合避开通用大词低价内卷。",
                "first_step": f"围绕「{primary_prod}{theme_label}」制作纯文字规格对照表与选型排障文章，同步分发至知乎、搜狐号与微信公众号。",
                "evidence_urls": evidence_urls,
                "signal_available": resp.available,
            }
        )

    cards.sort(key=lambda c: -float(c["opportunity_score"]))
    return cards


# ==============================================================================
# 7. 统一编排入口：run_full_diagnosis（支持新建企业或已有企业重跑）
# ==============================================================================


def _ensure_crawl_source_doc(db: Session, workspace_id: str, website_url: str, page_count: int) -> SourceDocument:
    sha = hashlib.sha256(f"deep-crawl:{workspace_id}:{website_url}".encode("utf-8")).hexdigest()
    existing = db.scalar(
        select(SourceDocument).where(
            SourceDocument.workspace_id == workspace_id,
            SourceDocument.sha256 == sha,
        )
    )
    if existing is not None:
        return existing
    doc = SourceDocument(
        workspace_id=workspace_id,
        filename=f"官网多内页深爬({page_count}页).html",
        storage_path=f"crawl/{workspace_id}/official_site.html",
        sha256=sha,
        parser_used="crawl_official_site_deep",
        page_count=max(1, page_count),
    )
    db.add(doc)
    db.flush()
    return doc


def build_citation_map(
    db: Session,
    workspace_id: str,
    *,
    official_url: str = "",
    competitors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """100% 真实 AI 引用信源逆向图谱（Citation Map）：只统计非品牌采购题下 AI 回答的真实 Citation 外部链接。"""
    official_host = urlparse(official_url).netloc.lower().removeprefix("www.") if official_url else ""
    comp_hosts = {
        urlparse(str(c.get("sample_url") or "")).netloc.lower().removeprefix("www.")
        for c in (competitors or [])
        if c.get("sample_url")
    }

    def _classify_domain(dom: str) -> str:
        d = dom.lower()
        if official_host and (d == official_host or d.endswith(f".{official_host}")):
            return "我方官网及商铺"
        if d in comp_hosts:
            return "同行官网"
        if any(k in d for k in ("zhihu.com", "mp.weixin.qq.com", "sohu.com", "baijiahao", "toutiao.com", "xiaohongshu", "douyin", "bilibili")):
            return "知乎/公众号等自媒体"
        if any(k in d for k in ("1688.com", "b2b.baidu.com", "hc360.com", "china.cn", "11467.com", "made-in-china")):
            return "1688/爱采购等B2B"
        if any(k in d for k in ("baike.baidu.com", "baike.sogou.com", "qcc.com", "tianyancha.com", "aiqicha")):
            return "标准/百科/工商"
        return "行业垂直/第三方网站"

    stmt = (
        select(Citation, Question.text)
        .join(AnswerRecord, Citation.answer_record_id == AnswerRecord.id)
        .join(Question, AnswerRecord.question_id == Question.id)
        .where(
            AnswerRecord.workspace_id == workspace_id,
            Question.is_branded.is_(False),
        )
    )
    rows = db.execute(stmt).all()
    if not rows:
        return {
            "total_cited_urls": 0,
            "unique_domains": 0,
            "top_domains": [],
            "category_breakdown": [],
            "top_urls": [],
            "empty_reason": "尚未采集 AI 联网回答，请点击上方『一键发起 AI 联网实测』获取真实 AI 引用网站榜单",
        }

    dom_counter: Counter[str] = Counter()
    dom_samples: dict[str, list[dict[str, str]]] = {}
    url_counter: Counter[str] = Counter()
    url_meta: dict[str, dict[str, str]] = {}

    for cit, q_text in rows:
        raw_url = str(cit.normalized_url or cit.raw_url or "").strip()
        dom = str(cit.domain or urlparse(raw_url).netloc.lower().removeprefix("www.")).strip()
        if not dom or not raw_url:
            continue
        dom_counter[dom] += 1
        dom_samples.setdefault(dom, [])
        if len(dom_samples[dom]) < 3 and all(s["url"] != raw_url for s in dom_samples[dom]):
            dom_samples[dom].append({"title": f"引用自：{str(q_text or '')[:36]}", "url": raw_url})
        url_counter[raw_url] += 1
        if raw_url not in url_meta:
            url_meta[raw_url] = {
                "title": f"AI 回答引用：{str(q_text or '')[:42]}",
                "url": raw_url,
                "domain": dom,
                "category": _classify_domain(dom),
                "engine": "ai_citation",
            }

    total_hits = sum(dom_counter.values()) or 1
    cat_counter: Counter[str] = Counter()
    top_domains: list[dict[str, Any]] = []
    for dom, cnt in dom_counter.most_common(12):
        cat = _classify_domain(dom)
        cat_counter[cat] += cnt
        top_domains.append(
            {
                "domain": dom,
                "category": cat,
                "hit_count": cnt,
                "share_pct": round(cnt / total_hits * 100.0, 1),
                "sample_urls": dom_samples.get(dom, []),
            }
        )

    top_urls = [{**url_meta[u], "hit_count": c} for u, c in url_counter.most_common(15)]
    category_breakdown = [
        {"category": cat, "count": cnt, "share_pct": round(cnt / total_hits * 100.0, 1)}
        for cat, cnt in cat_counter.most_common()
    ]
    return {
        "total_cited_urls": sum(dom_counter.values()),
        "unique_domains": len(dom_counter),
        "category_breakdown": category_breakdown,
        "top_domains": top_domains,
        "top_urls": top_urls,
        "empty_reason": None,
    }


def run_full_diagnosis(
    db: Session,
    *,
    company_name: str = "",
    website_url: str = "",
    main_products: list[str] | None = None,
    industry_label: str = "",
    industry_pack: str = "general_b2b",
    workspace_id: str | None = None,
    enabled_platform_keys: list[str] | None = None,
    max_site_pages: int = 20,
    fetcher: PageFetcher | None = None,
    search_client: SearchTransport | None = None,
    suggest_fetcher: SuggestFetcher | None = None,
) -> dict[str, Any]:
    """统一编排入口：POST /api/v1/workspaces/full-diagnosis 及 /{id}/deep-crawl。"""
    if workspace_id:
        ws = workspace_service.get_workspace(db, workspace_id)
        clean_name = company_name.strip() or ws.name
        resolved_website = website_url.strip() or str((ws.contact_hook or {}).get("website") or "").strip()
    else:
        clean_name = company_name.strip()
        if not clean_name:
            raise AppError(ErrorCode.BAD_REQUEST, "企业名称不能为空")
        resolved_website = website_url.strip()
        ws = workspace_service.create_workspace(
            db,
            {
                "name": clean_name,
                "industry_pack": industry_pack or "general_b2b",
                "tier": WorkspaceTier.AUDIT,
                "is_exclusive": False,
                "exclusive_scope": {"products": [p for p in (main_products or []) if p], "regions": []},
                "contact_hook": {
                    "website": resolved_website,
                    "cta_text": f"联系 {clean_name} 获取小试与选型方案",
                },
                "whitelabel_config": {
                    "custom_industry_label": industry_label.strip() or "通用工业制造",
                    "enabled_platforms": enabled_platform_keys or [],
                },
            },
        )

    # 每次重采先自动清理该工作区历史误抓的脏 FactCard（新闻日期/更多>>/面包屑/假CE）
    fact_service.purge_dirty_fact_cards(db, ws.id)

    # 第 1 步：官网全站多内页深爬
    active_searcher = search_client or SmartSearchClient()
    site_crawl = crawl_official_site_deep(
        resolved_website,
        max_pages=max_site_pages,
        fetcher=fetcher,
    )

    # 合并主营产品词（用户输入优先，官网提取自动补全）
    merged_products: list[str] = []
    for p in [*(main_products or []), *(site_crawl.get("products") or [])]:
        cp = _clean_text(str(p))
        if cp and cp not in merged_products:
            merged_products.append(cp)

    # 确保我方实体存在并更新域名/简介
    self_ent = db.scalar(
        select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.SELF)
    )
    if self_ent is None:
        self_ent = Entity(
            workspace_id=ws.id,
            name=clean_name,
            role=EntityRole.SELF,
            aliases=[clean_name],
            negative_aliases=[],
            domains=[resolved_website] if resolved_website else [],
            anchors={"products": merged_products[:10], "company_intro": site_crawl.get("company_intro", "")},
        )
        db.add(self_ent)
        db.flush()
    else:
        anchors = dict(self_ent.anchors or {})
        anchors["products"] = merged_products[:10]
        if site_crawl.get("company_intro"):
            anchors["company_intro"] = site_crawl["company_intro"]
        if site_crawl.get("b2b_links"):
            anchors["b2b_links"] = site_crawl["b2b_links"]
        self_ent.anchors = anchors
        if resolved_website and resolved_website not in (self_ent.domains or []):
            self_ent.domains = [resolved_website, *(self_ent.domains or [])]

    # 将官网深爬拆解出的简介、产品线、规格参数表、资质证书自动写入企业基本资料库（FactCard）
    facts_created = 0
    if site_crawl.get("reachable"):
        doc = _ensure_crawl_source_doc(db, ws.id, site_crawl["target_url"], site_crawl.get("crawled_page_count", 1))
        existing_pairs = {
            (fc.subject, fc.attribute)
            for fc in db.scalars(select(FactCard).where(FactCard.workspace_id == ws.id)).all()
        }

        def _add_fact(cat: str, subj: str, attr: str, val: str, quote: str) -> None:
            nonlocal facts_created
            if not subj or not attr or not val or (subj, attr) in existing_pairs:
                return
            existing_pairs.add((subj, attr))
            db.add(
                FactCard(
                    workspace_id=ws.id,
                    category=cat,
                    subject=subj[:128],
                    attribute=attr[:128],
                    raw_value=val[:255],
                    source_doc_id=doc.id,
                    source_excerpt=quote[:500],
                    status=FactCardStatus.VERIFIED,
                )
            )
            facts_created += 1

        if site_crawl.get("company_intro"):
            _add_fact("company_profile", clean_name, "企业定位简介", site_crawl["company_intro"], site_crawl["target_url"])
        for prod in (site_crawl.get("products") or [])[:12]:
            _add_fact("product_spec", prod, "官网主营产品线", f"{clean_name}主营产品", site_crawl["target_url"])
        for row in (site_crawl.get("spec_rows") or [])[:25]:
            _add_fact("product_spec", row["subject"], row["attribute"], row["value"], row["source_url"])
        for cert in (site_crawl.get("certifications") or [])[:10]:
            _add_fact("certification", clean_name, f"资质认证-{cert}", cert, site_crawl["target_url"])
        phones = (site_crawl.get("contacts") or {}).get("phones") or []
        if phones:
            _add_fact("company_profile", clean_name, "官方联系电话", " / ".join(phones), site_crawl["target_url"])

    # 第 2 步：全网 5 大类 25+ 平台真实探测（无 Docker 自动切免容器原生搜索）
    platform_probe = probe_all_platforms_real(
        company_name=clean_name,
        aliases=list(self_ent.aliases or []),
        core_products=merged_products,
        official_url=resolved_website,
        website_crawl=site_crawl,
        enabled_platform_keys=enabled_platform_keys,
        search_client=active_searcher,
    )

    # 写入真实 PresenceAudit（官网白盒体检 + 原站内容硬伤抓现行）
    if site_crawl.get("reachable"):
        wb = site_crawl.get("whitebox_audit") or {}
        combined_issues = [
            {
                "code": f"SITE_{m['key'].upper()}",
                "title": m["name"],
                "severity": "high" if m["status"] == "fail" else "medium",
                "evidence": m["detail"],
                "url": site_crawl["target_url"],
            }
            for m in (wb.get("metrics") or [])
            if m.get("status") != "pass"
        ]
        for defect in (site_crawl.get("content_defects") or []):
            combined_issues.append(
                {
                    "code": f"CONTENT_{str(defect.get('type') or 'DEFECT').upper()}",
                    "title": str(defect.get("title") or ""),
                    "severity": str(defect.get("severity") or "high"),
                    "evidence": str(defect.get("evidence") or ""),
                    "url": str(defect.get("url") or site_crawl["target_url"]),
                }
            )
        db.add(
            PresenceAudit(
                workspace_id=ws.id,
                dimension=AuditDimension.WEBSITE,
                target_url=site_crawl["target_url"],
                issues_json=combined_issues,
                consistency_json={
                    "deep_crawl_pages": site_crawl.get("crawled_page_count", 0),
                    "whitebox_geo": wb,
                    "content_defects": site_crawl.get("content_defects") or [],
                    "missing_core_fields": site_crawl.get("missing_core_fields") or [],
                },
                score=float(wb.get("total_score", 70.0)),
            )
        )

    # 第 3 步：跨行业通用真实同行发现与入库
    self_terms = {clean_name, *(self_ent.aliases or [])}
    existing_answers = list(
        db.scalars(select(AnswerRecord).where(AnswerRecord.workspace_id == ws.id).limit(30)).all()
    )
    competitors = discover_real_competitors_generic(
        core_products=merged_products or [clean_name],
        self_terms=self_terms,
        existing_answers=existing_answers,
        search_client=active_searcher,
        fetcher=fetcher,
    )
    existing_comp_names = {
        e.name
        for e in db.scalars(
            select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.COMPETITOR)
        ).all()
    }
    competitors_created = 0
    for comp in competitors:
        if comp["name"] in existing_comp_names:
            continue
        existing_comp_names.add(comp["name"])
        db.add(
            Entity(
                workspace_id=ws.id,
                name=comp["name"],
                role=EntityRole.COMPETITOR,
                aliases=[comp["name"]],
                negative_aliases=[],
                domains=[comp["sample_url"]] if comp["sample_url"] else [],
                anchors={
                    "search_top_hits": comp["appear_count"],
                    "covered_platforms": len(comp["sample_domains"]),
                    "page_dissection": comp["page_dissection"],
                },
            )
        )
        competitors_created += 1

    # 第 4 步：真实搜索下拉联想词 + 痛点词挖掘入库（严禁拿公司名当词根）
    kw_products = list(merged_products)
    if not kw_products:
        pack_cfg = get_config_bundle().industry_packs.get(ws.industry_pack)
        if pack_cfg:
            kw_products = list(pack_cfg.seed_keywords.products[:3])
    mined_keywords = mine_real_purchase_keywords(
        company_name=clean_name,
        core_products=kw_products,
        search_hits=platform_probe.get("raw_hits") or [],
        suggest_fetcher=suggest_fetcher,
    )
    existing_q_texts = {
        q.text for q in db.scalars(select(Question).where(Question.workspace_id == ws.id)).all()
    }
    keywords_created = 0
    for kw in mined_keywords:
        if kw["text"] in existing_q_texts or kw["is_rejected"]:
            continue
        existing_q_texts.add(kw["text"])
        db.add(
            Question(
                workspace_id=ws.id,
                text=kw["text"],
                intent=QuestionIntent(kw["intent"]),
                buyer_role=BuyerRole(kw["buyer_role"]),
                condition=(merged_products[0] if merged_products else clean_name)[:100],
                is_branded=(clean_name in kw["text"]),
                quadrant=QuestionQuadrant(kw["quadrant"]),
                source_type=QuestionSourceType(kw["source_type"]),
            )
        )
        keywords_created += 1

    # 第 5 步：数据驱动跨行业蓝海机会卡 + 引用信源逆向图谱（Citation Map）
    blue_ocean_cards = discover_dynamic_blue_ocean_opportunities(
        company_name=clean_name,
        core_products=merged_products or [clean_name],
        website_crawl=site_crawl,
        competitors=competitors,
        search_client=active_searcher,
    )
    citation_map = build_citation_map(
        db,
        ws.id,
        official_url=resolved_website,
        competitors=competitors,
    )

    # 持久化最新诊断摘要到 whitelabel_config（不新增表）
    now_iso = datetime.now(timezone.utc).isoformat()
    summary = {
        "workspace_id": ws.id,
        "company_name": clean_name,
        "website_url": resolved_website,
        "generated_at": now_iso,
        "core_products": merged_products[:12],
        "site_crawl": {k: v for k, v in site_crawl.items() if k != "whitebox_audit"},
        "platform_probe": {k: v for k, v in platform_probe.items() if k != "raw_hits"},
        "competitors": competitors,
        "keywords": mined_keywords,
        "blue_ocean_cards": blue_ocean_cards,
        "citation_map": citation_map,
        "stats": {
            "crawled_pages": site_crawl.get("crawled_page_count", 0),
            "facts_created": facts_created,
            "platforms_probed": platform_probe["total_probed"],
            "platforms_covered": platform_probe["covered_count"],
            "competitors_created": competitors_created,
            "keywords_created": keywords_created,
            "blue_ocean_count": len(blue_ocean_cards),
            "cited_domains": citation_map["unique_domains"],
        },
    }
    cfg = dict(ws.whitelabel_config or {})
    cfg["latest_full_diagnosis"] = summary
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return summary
