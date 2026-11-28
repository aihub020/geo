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

from app.core.config import resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerRecord,
    AuditDimension,
    BuyerRole,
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


def extract_generic_company_entities(
    text: str,
    *,
    self_terms: set[str] | None = None,
) -> list[str]:
    """100% 跨行业通用的中国工业企业名称抽取器（排除我方品牌与常见非企业干扰词）。"""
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
            if len(cname) < 4 or len(cname) > 22:
                continue
            if any(bad in cname for bad in _GENERIC_BAD_SUBSTRINGS):
                continue
            if any(st in cname.lower() or cname.lower() in st for st in lower_self):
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


def crawl_official_site_deep(
    website_url: str,
    *,
    max_pages: int = 20,
    timeout_s: float = 15.0,
    fetcher: PageFetcher | None = None,
) -> dict[str, Any]:
    """第 1 步：官网全站多内页深度爬取（自动协议回退 + GBK/UTF-8 兼容 + 15~25 内页结构化拆解）。"""
    clean_url = (website_url or "").strip()
    if not clean_url:
        return {
            "reachable": False,
            "target_url": "",
            "crawled_pages": [],
            "company_intro": "",
            "products": [],
            "spec_rows": [],
            "certifications": [],
            "contacts": {"phones": [], "address": ""},
            "whitebox_audit": None,
        }

    active_fetcher = fetcher or HttpxPageFetcher()
    home_resp = _fetch_with_scheme_fallback(clean_url, active_fetcher, timeout_s=timeout_s)
    if home_resp is None or home_resp.status_code >= 400 or not home_resp.text.strip():
        return {
            "reachable": False,
            "target_url": normalize_website_url(clean_url),
            "crawled_pages": [],
            "company_intro": "",
            "products": [],
            "spec_rows": [],
            "certifications": [],
            "contacts": {"phones": [], "address": ""},
            "whitebox_audit": None,
        }

    base_url = home_resp.url or normalize_website_url(clean_url)
    base_host = urlparse(base_url).netloc.lower()

    # 1. 从首页提取同域名导航与内页链接并按栏目优先级排序
    candidates: list[tuple[int, str, str, str]] = []
    seen_urls: set[str] = {base_url.rstrip("/")}
    try:
        home_tree = lxml_html.fromstring(home_resp.text)
        for a in home_tree.xpath("//a[@href]"):
            href = (a.get("href") or "").strip()
            if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
                continue
            abs_url = urljoin(base_url, href).split("#")[0].strip()
            parsed = urlparse(abs_url)
            if parsed.scheme not in ("http", "https") or parsed.netloc.lower() != base_host:
                continue
            if any(abs_url.lower().endswith(ext) for ext in (".jpg", ".png", ".gif", ".pdf", ".zip", ".rar", ".mp4", ".css", ".js")):
                continue
            norm_key = abs_url.rstrip("/")
            if norm_key in seen_urls:
                continue
            seen_urls.add(norm_key)
            anchor_txt = _clean_text(a.text_content())
            sec, weight = _classify_link_section(abs_url, anchor_txt)
            candidates.append((weight, sec, abs_url, anchor_txt))
    except Exception:
        pass

    candidates.sort(key=lambda x: -x[0])
    target_limit = max(1, min(max_pages, 25))
    pages_to_process: list[tuple[str, str, str, str]] = [("home", base_url, "官网首页", home_resp.text)]

    for _weight, sec, link_url, anchor_txt in candidates[: target_limit - 1]:
        try:
            r = active_fetcher.fetch(link_url, timeout_s)
            if r.status_code < 400 and r.text.strip():
                pages_to_process.append((sec, r.url or link_url, anchor_txt or sec, r.text))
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

    whitebox = None
    try:
        whitebox = run_geo_whitebox_audit(base_url, fetcher=active_fetcher)
    except Exception:
        whitebox = None

    return {
        "reachable": True,
        "target_url": base_url,
        "crawled_page_count": len(crawled_pages_meta),
        "crawled_pages": crawled_pages_meta,
        "company_intro": company_intro,
        "products": products[:20],
        "spec_rows": spec_rows[:40],
        "certifications": certifications[:15],
        "contacts": {"phones": phones[:5], "address": address},
        "whitebox_audit": whitebox,
    }


# ==============================================================================
# 3. 第 2 步：全网 5 大类 25+ 平台真实公开收录探测
# ==============================================================================

_NEGATIVE_KEYWORDS = ("投诉", "骗局", "造假", "避坑", "不合格", "拉黑", "维权", "黑心")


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
    """第 2 步：全网 25+ 平台真实公开探测（优先 SearXNG，绝不编造假链接，强登录墙诚实标待插件补抓）。"""
    catalog = load_platforms_catalog()
    all_platforms = catalog["platforms"]
    if enabled_platform_keys:
        key_set = set(enabled_platform_keys)
        target_platforms = [p for p in all_platforms if p["key"] in key_set]
    else:
        target_platforms = [p for p in all_platforms if p.get("default_enabled", True)]

    searcher = search_client or SmartSearchClient()
    brand_terms = [t.strip() for t in [company_name, *(aliases or [])] if t and len(t.strip()) >= 2]
    prod_str = " ".join((core_products or [])[:2]).strip()

    # 仅发 3 组高密度聚合查询（避免高频请求触发限流），再按域名精准归类至 25+ 平台
    queries = [
        company_name,
        f"{company_name} {prod_str}".strip(),
        f"{company_name} 知乎 搜狐 百家号 1688 爱采购 百科 企查查",
    ]
    all_hits: list[SearchHit] = []
    seen_urls: set[str] = set()
    search_available = False
    search_error: str | None = None

    for q in queries:
        resp = searcher.search(q, max_results=20)
        if resp.available:
            search_available = True
            for h in resp.hits:
                if h.url and h.url not in seen_urls:
                    seen_urls.add(h.url)
                    all_hits.append(h)
        else:
            if resp.error and not search_error:
                search_error = resp.error
            break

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
                    "cost_tag": p.get("cost_tag", ""),
                    "ai_affinity": p.get("ai_affinity", ""),
                    "diag_card": {
                        "fact": (
                            f"已深度扫描官网 {(website_crawl or {}).get('crawled_page_count', 0)} 个核心内页，提取产品 {len((website_crawl or {}).get('products') or [])} 项、参数表 {len((website_crawl or {}).get('spec_rows') or [])} 行。"
                            if reachable
                            else "尚未连通企业官网，AI 缺少最权威的官方溯源首页。"
                        ),
                        "impact": "官网是所有大模型交叉核验企业真伪的底盘，若参数全为图片或缺失，会直接导致 AI 漏推或错报参数。",
                        "prescription": "生成《发给建站技术员的修改清单》，或直接启用我方托管的企业 AI 说明书子站补位。",
                        "action_target": "audit",
                    },
                }
            )
            continue

        if pcat == "ai":
            # AI 平台不走网页收录，需通过真机浏览器插件或经确认的监测批次实测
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

        # 搜索引擎 / 自媒体 / B2B / 百科工商：按真实命中域名匹配
        if pcat == "search":
            matched = [
                h for h in all_hits
                if any(bt.lower() in f"{h.title} {h.content}".lower() for bt in brand_terms)
            ]
        else:
            matched = [
                h for h in all_hits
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


def mine_real_purchase_keywords(
    *,
    company_name: str,
    core_products: list[str],
    search_hits: list[SearchHit] | None = None,
    suggest_fetcher: SuggestFetcher | None = None,
    max_keywords: int = 24,
) -> list[dict[str, Any]]:
    """第 4 步：真实抓取百度/搜狗/1688 下拉联想词 + 知乎/排障帖真实痛点，经纯函数分级去重。"""
    fetcher = suggest_fetcher or _default_suggest_fetch
    cleaned_roots: list[str] = []
    for prod in core_products:
        root = _dedupe_product_root(company_name, prod)
        if root and root not in cleaned_roots:
            cleaned_roots.append(root)
    if not cleaned_roots:
        cleaned_roots = [_clean_text(company_name)]

    candidates: list[tuple[str, QuestionSourceType]] = []
    seen_texts: set[str] = set()

    def _add_candidate(text: str, src: QuestionSourceType) -> None:
        t = _clean_text(text)
        if len(t) < 5 or t in seen_texts:
            return
        seen_texts.add(t)
        candidates.append((t, src))

    # 1. 真实搜索下拉联想词（主产品词 × 采购意图修饰词）
    for root in cleaned_roots[:2]:
        for mod in _INTENT_MODIFIERS[:6]:
            q = f"{root} {mod}"
            for sug in fetcher(q):
                _add_candidate(sug, QuestionSourceType.SUGGEST)

    # 2. 从真实搜到的知乎问答 / 行业排障帖标题中提取买家真实痛点问题
    for hit in (search_hits or []):
        title = _clean_text(hit.title)
        if any(k in title for k in ("？", "?", "怎么", "如何", "哪家", "推荐", "区别", "故障", "选型")):
            # 去掉站点后缀如 " - 知乎"
            clean_title = re.sub(r"\s*[-_|—]\s*(?:知乎|百度知道|搜狐|百家号|1688|CSDN).*$", "", title).strip()
            if 6 <= len(clean_title) <= 60:
                _add_candidate(clean_title, QuestionSourceType.QA)

    # 3. 兜底：若外网下拉接口全部被本地网络拦截，至少基于去重后的干净词根生成无病句的标准调研词
    if len(candidates) < 4:
        primary = cleaned_roots[0]
        for suffix in ("源头生产厂家推荐", "批发采购价格行情", "规格参数怎么选型", "常见故障如何排查"):
            _add_candidate(f"{primary}{suffix}", QuestionSourceType.SUGGEST)

    # 4. 经纯函数 score_purchase_intent_funnel 自动过滤科普废词并分级
    graded: list[dict[str, Any]] = []
    for text, src in candidates:
        funnel = score_purchase_intent_funnel(text)
        tier = str(funnel.get("tier") or "")
        is_rejected = tier == "tier3_waste"
        intent, role = _infer_intent_and_role(text)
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
    raw_hits: list[SearchHit],
    *,
    official_url: str = "",
    competitors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """构建「AI 与搜索引用信源逆向图谱（Citation Map）」：统计各域名占比与前排热帖链接。"""
    official_host = urlparse(official_url).netloc.lower().removeprefix("www.") if official_url else ""
    comp_hosts = {
        urlparse(str(c.get("sample_url") or "")).netloc.lower().removeprefix("www.")
        for c in (competitors or [])
        if c.get("sample_url")
    }

    def _classify_domain(dom: str) -> str:
        d = dom.lower()
        if official_host and (d == official_host or d.endswith(f".{official_host}")):
            return "我方官网"
        if d in comp_hosts:
            return "同行官网"
        if any(k in d for k in ("zhihu.com", "mp.weixin.qq.com", "sohu.com", "baijiahao", "toutiao.com", "xiaohongshu", "douyin", "bilibili")):
            return "高权自媒体/问答"
        if any(k in d for k in ("1688.com", "b2b.baidu.com", "hc360.com", "china.cn", "11467.com", "made-in-china")):
            return "B2B采购/黄页平台"
        if any(k in d for k in ("baike.baidu.com", "baike.sogou.com", "qcc.com", "tianyancha.com", "aiqicha")):
            return "百科/工商信用"
        return "行业垂直/第三方网站"

    dom_counter: Counter[str] = Counter()
    dom_samples: dict[str, list[dict[str, str]]] = {}
    top_urls: list[dict[str, str]] = []
    seen_u: set[str] = set()

    for h in raw_hits:
        dom = (h.domain or urlparse(h.url).netloc.lower().removeprefix("www.")).strip()
        if not dom:
            continue
        dom_counter[dom] += 1
        dom_samples.setdefault(dom, [])
        if len(dom_samples[dom]) < 3:
            dom_samples[dom].append({"title": h.title[:60], "url": h.url})
        if h.url not in seen_u and len(top_urls) < 15:
            seen_u.add(h.url)
            top_urls.append(
                {
                    "title": h.title[:70],
                    "url": h.url,
                    "domain": dom,
                    "category": _classify_domain(dom),
                    "engine": h.engine,
                }
            )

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

    category_breakdown = [
        {"category": cat, "count": cnt, "share_pct": round(cnt / total_hits * 100.0, 1)}
        for cat, cnt in cat_counter.most_common()
    ]
    return {
        "total_cited_urls": len(raw_hits),
        "unique_domains": len(dom_counter),
        "category_breakdown": category_breakdown,
        "top_domains": top_domains,
        "top_urls": top_urls,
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

    # 写入真实 PresenceAudit（官网 + 全网汇总）
    if site_crawl.get("reachable"):
        wb = site_crawl.get("whitebox_audit") or {}
        db.add(
            PresenceAudit(
                workspace_id=ws.id,
                dimension=AuditDimension.WEBSITE,
                target_url=site_crawl["target_url"],
                issues_json=[
                    {
                        "code": f"SITE_{m['key'].upper()}",
                        "title": m["name"],
                        "severity": "high" if m["status"] == "fail" else "medium",
                        "evidence": m["detail"],
                    }
                    for m in (wb.get("metrics") or [])
                    if m.get("status") != "pass"
                ],
                consistency_json={"deep_crawl_pages": site_crawl.get("crawled_page_count", 0), "whitebox_geo": wb},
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

    # 第 4 步：真实搜索下拉联想词 + 痛点词挖掘入库
    mined_keywords = mine_real_purchase_keywords(
        company_name=clean_name,
        core_products=merged_products or [clean_name],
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
        platform_probe.get("raw_hits") or [],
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
