"""网页抓取协议、HTML 静态解析、robots/JSON-LD 解析与竞品页正文抽取。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from lxml import html as lxml_html
from pydantic import BaseModel, Field

from app.core.config import AIBotEntry, AuditRuleItem, get_config_bundle

@dataclass
class FetchResponse:
    """HTTP 页面抓取响应轻量封装。"""

    url: str
    status_code: int
    text: str
    content_type: str = "text/html"
    error: str | None = None


class PageFetcher(Protocol):
    """网页抓取协议，支持单测注入离线 MockFetcher。"""

    def fetch(self, url: str, timeout_s: float) -> FetchResponse:
        ...


class HttpxPageFetcher:
    """默认基于 httpx 的轻量 HTTP 抓取器。"""

    def fetch(self, url: str, timeout_s: float) -> FetchResponse:
        headers = {
            "User-Agent": "Mozilla/5.0 (compatible; GEOWorkbenchAuditor/1.0)",
            "Accept": "text/html,application/xhtml+xml,application/xml,text/plain;q=0.9,*/*;q=0.8",
        }
        try:
            with httpx.Client(follow_redirects=True, timeout=timeout_s, verify=False) as client:
                resp = client.get(url, headers=headers)
            raw_bytes = resp.content or b""
            decoded_text = resp.text
            # 兼容国内传统工业老官网 GB2312/GBK 编码，防止 httpx 默认 utf-8 解码导致中文乱码
            if raw_bytes:
                ctype_low = (resp.headers.get("content-type") or "").lower()
                head_snip = raw_bytes[:4096].decode("ascii", errors="ignore").lower()
                if (
                    "gbk" in ctype_low
                    or "gb2312" in ctype_low
                    or "gb18030" in ctype_low
                    or "charset=gb" in head_snip
                    or 'charset="gb' in head_snip
                    or "charset='gb" in head_snip
                ):
                    decoded_text = raw_bytes.decode("gb18030", errors="replace")
                else:
                    try:
                        decoded_text = raw_bytes.decode("utf-8")
                    except UnicodeDecodeError:
                        decoded_text = raw_bytes.decode("gb18030", errors="replace")
            return FetchResponse(
                url=str(resp.url),
                status_code=resp.status_code,
                text=decoded_text,
                content_type=resp.headers.get("content-type", ""),
            )
        except Exception as exc:
            return FetchResponse(
                url=url,
                status_code=0,
                text="",
                error=str(exc),
            )


class WebsitePageSummary(BaseModel):
    url: str
    status_code: int
    title: str = ""
    description: str = ""
    h1_count: int = 0
    has_viewport: bool = False
    jsonld_types: list[str] = Field(default_factory=list)
    visible_text_chars: int = 0
    rendered_text_chars: int | None = None
    js_render_gap_ratio: float | None = None
    suspected_js_shell: bool = False


def crawl_with_crawl4ai(url: str, timeout_s: float = 25.0) -> dict[str, Any]:
    """使用 Crawl4AI 无头浏览器动态渲染网页并提取纯净 Markdown（未安装时优雅降级）。"""
    try:
        import asyncio
        from crawl4ai import AsyncWebCrawler, BrowserConfig, CrawlerRunConfig  # type: ignore[import-not-found]
    except ImportError:
        return {"available": False, "error": "crawl4ai 未安装", "markdown": "", "rendered_text_chars": 0}

    async def _run() -> dict[str, Any]:
        browser_cfg = BrowserConfig(headless=True, verbose=False)
        run_cfg = CrawlerRunConfig(page_timeout=int(timeout_s * 1000))
        async with AsyncWebCrawler(config=browser_cfg) as crawler:
            res = await crawler.arun(url=url, config=run_cfg)
            md_obj = getattr(res, "markdown", "")
            md_text = str(getattr(md_obj, "raw_markdown", None) or md_obj or "").strip()
            plain = re.sub(r"\s+", " ", md_text).strip()
            return {
                "available": True,
                "success": bool(getattr(res, "success", True)),
                "markdown": md_text,
                "rendered_text_chars": len(plain),
                "error": getattr(res, "error_message", None),
            }

    try:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop and loop.is_running():
            # 在已有事件循环中用独立线程跑，防止嵌套 asyncio.run 冲突
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(lambda: asyncio.run(_run())).result(timeout=timeout_s + 5)
        return asyncio.run(_run())
    except Exception as exc:
        return {"available": True, "success": False, "error": str(exc), "markdown": "", "rendered_text_chars": 0}


def extract_competitor_page_markdown(
    url: str,
    *,
    timeout_s: float = 25.0,
    fetcher: PageFetcher | None = None,
) -> dict[str, Any]:
    """一键剥离竞品霸榜网页正文为纯净 Markdown 与标题大纲（优先 Crawl4AI，未装时自动降级 httpx）。"""
    target_url = normalize_website_url(url)
    engine_used = "httpx+lxml"
    markdown_text = ""
    title = ""
    headings: list[str] = []

    if fetcher is None:
        c4_res = crawl_with_crawl4ai(target_url, timeout_s=timeout_s)
        if c4_res.get("available") and c4_res.get("success") and c4_res.get("markdown"):
            engine_used = "crawl4ai"
            markdown_text = str(c4_res["markdown"])
            for line in markdown_text.splitlines():
                m = re.match(r"^\s*#{1,3}\s+(.+)$", line)
                if m:
                    h = m.group(1).strip()
                    if h and h not in headings:
                        headings.append(h)
            title = headings[0] if headings else target_url

    if not markdown_text:
        active_fetcher = fetcher or HttpxPageFetcher()
        resp = active_fetcher.fetch(target_url, min(timeout_s, 15.0))
        if resp.status_code == 0 or resp.status_code >= 400 or not resp.text.strip():
            return {
                "url": target_url,
                "engine_used": engine_used,
                "success": False,
                "title": "",
                "headings": [],
                "markdown": "",
                "char_count": 0,
                "numeric_highlights": [],
                "error": resp.error or f"HTTP {resp.status_code}",
            }
        tree = lxml_html.fromstring(resp.text)
        t_nodes = tree.xpath("//title/text()")
        title = t_nodes[0].strip() if t_nodes else target_url
        for h_node in tree.xpath("//h1 | //h2 | //h3"):
            ht = re.sub(r"\s+", " ", h_node.text_content() or "").strip()
            if ht and ht not in headings:
                headings.append(ht)
        body_nodes = tree.xpath("//body")
        if body_nodes:
            body_clone = lxml_html.fromstring(lxml_html.tostring(body_nodes[0]))
            for bad in body_clone.xpath(".//script | .//style | .//noscript | .//nav | .//footer"):
                bad.drop_tree()
            lines = [
                re.sub(r"\s+", " ", ln).strip()
                for ln in (body_clone.text_content() or "").splitlines()
            ]
            markdown_text = "\n".join(ln for ln in lines if len(ln) >= 2)

    numeric_highlights = list(
        dict.fromkeys(
            re.findall(
                r"[^\n，,。；;]{2,18}\d+(?:\.\d+)?\s*(?:%|％|目|mesh|μm|um|mg/kg|ppm|达西|mD|℃|°C|年|吨)[^\n，,。；;]{0,12}",
                markdown_text,
            )
        )
    )[:20]

    return {
        "url": target_url,
        "engine_used": engine_used,
        "success": bool(markdown_text),
        "title": title,
        "headings": headings[:20],
        "markdown": markdown_text[:20000],
        "char_count": len(markdown_text),
        "numeric_highlights": numeric_highlights,
        "error": None,
    }


class WebsiteAuditOutput(BaseModel):
    target_url: str
    pages_checked: int
    score: float
    issues: list[dict[str, Any]]
    check_items: list[dict[str, Any]] = Field(default_factory=list)
    consistency: dict[str, Any]
    ai_bot_status: list[dict[str, Any]]
    pages: list[WebsitePageSummary]


def normalize_website_url(raw_url: str) -> str:
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("官网 URL 不能为空")
    if not cleaned.startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"
    parsed = urlparse(cleaned)
    if not parsed.netloc:
        raise ValueError(f"无效的官网 URL: {raw_url}")
    return cleaned


def _extract_jsonld_types(html_text: str, page_url: str, tree: Any) -> list[str]:
    """优先使用可选 extruct 抽取 JSON-LD；未安装时使用 lxml 安全解析 script 标签。"""
    types: list[str] = []
    try:
        import extruct  # type: ignore[import-not-found]

        extracted = extruct.extract(html_text, base_url=page_url, syntaxes=["json-ld"])
        for item in extracted.get("json-ld", []):
            if isinstance(item, dict) and item.get("@type"):
                val = item["@type"]
                if isinstance(val, list):
                    types.extend(str(v) for v in val)
                else:
                    types.append(str(val))
        if types:
            return list(dict.fromkeys(types))
    except ImportError:
        pass
    except Exception:
        pass

    for node in tree.xpath("//script[@type='application/ld+json']"):
        raw = (node.text_content() or "").strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = parsed if isinstance(parsed, list) else [parsed]
        for item in items:
            if isinstance(item, dict):
                t = item.get("@type")
                if isinstance(t, list):
                    types.extend(str(v) for v in t)
                elif t:
                    types.append(str(t))
                for graph_item in item.get("@graph", []) or []:
                    if isinstance(graph_item, dict) and graph_item.get("@type"):
                        types.append(str(graph_item["@type"]))
    return list(dict.fromkeys(types))


def _analyze_html_page(
    resp: FetchResponse,
    min_visible_text_chars: int,
) -> tuple[WebsitePageSummary, list[str], str]:
    """解析单页 DOM 结构，返回页面指标摘要、同域名内链与纯文本内容。"""
    if not resp.text.strip():
        return (
            WebsitePageSummary(url=resp.url, status_code=resp.status_code),
            [],
            "",
        )
    try:
        tree = lxml_html.fromstring(resp.text)
    except Exception:
        return (
            WebsitePageSummary(url=resp.url, status_code=resp.status_code),
            [],
            "",
        )

    title_nodes = tree.xpath("//title/text()")
    title = title_nodes[0].strip() if title_nodes else ""

    desc_nodes = tree.xpath("//meta[translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='description']/@content")
    description = desc_nodes[0].strip() if desc_nodes else ""

    h1_nodes = tree.xpath("//h1")
    viewport_nodes = tree.xpath("//meta[translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='viewport']/@content")
    jsonld_types = _extract_jsonld_types(resp.text, resp.url, tree)

    # 提取可见正文（剔除 script/style）
    body_nodes = tree.xpath("//body")
    visible_text = ""
    if body_nodes:
        body_clone = lxml_html.fromstring(lxml_html.tostring(body_nodes[0]))
        for bad in body_clone.xpath(".//script | .//style | .//noscript"):
            bad.drop_tree()
        visible_text = re.sub(r"\s+", " ", body_clone.text_content() or "").strip()

    has_spa_root = bool(tree.xpath("//*[@id='root' or @id='app' or @id='__next']"))
    script_count = len(tree.xpath("//script"))
    suspected_js_shell = len(visible_text) < min_visible_text_chars and (has_spa_root or script_count >= 2)

    base_host = urlparse(resp.url).netloc.lower()
    internal_links: list[str] = []
    for href in tree.xpath("//a[@href]/@href"):
        joined = urljoin(resp.url, str(href).strip())
        parsed = urlparse(joined)
        if parsed.scheme in {"http", "https"} and parsed.netloc.lower() == base_host:
            clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path or '/'}"
            if clean_url not in internal_links and clean_url.rstrip("/") != resp.url.rstrip("/"):
                internal_links.append(clean_url)

    summary = WebsitePageSummary(
        url=resp.url,
        status_code=resp.status_code,
        title=title,
        description=description,
        h1_count=len(h1_nodes),
        has_viewport=bool(viewport_nodes),
        jsonld_types=jsonld_types,
        visible_text_chars=len(visible_text),
        suspected_js_shell=suspected_js_shell,
    )
    return summary, internal_links, visible_text


def _evaluate_robots_for_ai_bots(
    robots_resp: FetchResponse,
    target_url: str,
    bots: list[AIBotEntry],
) -> tuple[bool, list[dict[str, Any]], list[str]]:
    """检查 robots.txt 是否存在及对国内外 AI 爬虫 UA 的放行情况。"""
    if robots_resp.status_code >= 400 or robots_resp.status_code == 0 or not robots_resp.text.strip():
        statuses = [
            {
                "name": b.name,
                "vendor": b.vendor,
                "ua": b.ua_substrings[0],
                "allowed": True,
                "note": "未配置 robots.txt（默认放行但建议显式声明）",
            }
            for b in bots
        ]
        return False, statuses, []

    rp = RobotFileParser()
    rp.parse(robots_resp.text.splitlines())

    statuses: list[dict[str, Any]] = []
    blocked_names: list[str] = []
    for bot in bots:
        allowed_all = True
        for ua in bot.ua_substrings:
            if not rp.can_fetch(ua, target_url):
                allowed_all = False
                break
        if not allowed_all:
            blocked_names.append(f"{bot.name}({bot.vendor})")
        statuses.append(
            {
                "name": bot.name,
                "vendor": bot.vendor,
                "ua": bot.ua_substrings[0],
                "allowed": allowed_all,
                "note": "允许抓取" if allowed_all else "被 robots.txt 拦截",
            }
        )
    return True, statuses, blocked_names


def _make_issue(rule: AuditRuleItem, evidence: str, affected_urls: list[str] | None = None) -> dict[str, Any]:
    return {
        "code": rule.code,
        "dimension": rule.dimension,
        "severity": rule.severity,
        "title": rule.title,
        "business_impact": rule.business_impact,
        "deduction": rule.deduction,
        "recommendation": rule.recommendation,
        "evidence": evidence,
        "affected_urls": affected_urls or [],
    }
