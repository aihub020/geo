"""官网技术体检抓取器（TDK / H1 / JSON-LD / AI 爬虫 robots / sitemap / JS 渲染 / 移动端）。

设计原则：
- 核心逻辑基于轻量协议依赖（httpx + lxml + urllib.robotparser），并通过 try/except ImportError
  预留 extruct / advertools / crawl4ai 可选增强挂钩，避免基础容器体积膨胀；
- 全部阈值、问题码、AI 爬虫 UA 从 config/ 读取，支持注入离线 PageFetcher 做 100% 确定性单测。
"""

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


def run_website_audit(
    raw_url: str,
    verified_fact_terms: list[str] | None = None,
    fetcher: PageFetcher | None = None,
) -> WebsiteAuditOutput:
    """执行官网全维度技术体检，输出结构化问题码清单、AI 爬虫放行情况与事实一致性。"""
    bundle = get_config_bundle()
    rules_map = {r.code: r for r in bundle.audit_rules.rules}
    thresholds = bundle.audit_rules.thresholds
    crawl_cfg = bundle.settings.crawl
    all_bots = [
        *bundle.ai_bot_user_agents.domestic_ai_and_search_bots,
        *bundle.ai_bot_user_agents.global_ai_bots,
    ]

    target_url = normalize_website_url(raw_url)
    parsed_root = urlparse(target_url)
    origin = f"{parsed_root.scheme}://{parsed_root.netloc}"
    active_fetcher = fetcher or HttpxPageFetcher()

    probe_timeout = min(float(crawl_cfg.timeout_s), 8.0) if fetcher is None else float(crawl_cfg.timeout_s)
    home_resp = active_fetcher.fetch(target_url, probe_timeout)

    # 传统工业老官网常未配置 HTTPS 或仅开 www. 域名：真实抓取失败时自动依次回退探测 http:// 与 www.
    if fetcher is None and (home_resp.status_code == 0 or home_resp.status_code >= 400):
        host = parsed_root.netloc
        path_part = parsed_root.path or ""
        alt_candidates: list[str] = []
        if parsed_root.scheme == "https":
            alt_candidates.append(f"http://{host}{path_part}")
        if not host.lower().startswith("www."):
            alt_candidates.append(f"https://www.{host}{path_part}")
            alt_candidates.append(f"http://www.{host}{path_part}")
        for alt_url in alt_candidates:
            alt_resp = active_fetcher.fetch(alt_url, probe_timeout)
            if 200 <= alt_resp.status_code < 400:
                home_resp = alt_resp
                target_url = alt_resp.url or alt_url
                parsed_root = urlparse(target_url)
                origin = f"{parsed_root.scheme}://{parsed_root.netloc}"
                break

    issues: list[dict[str, Any]] = []

    if home_resp.status_code == 0 or home_resp.status_code >= 400:
        issues.append(
            _make_issue(
                rules_map["WEB_UNREACHABLE"],
                evidence=f"HTTP {home_resp.status_code} {home_resp.error or ''}".strip(),
                affected_urls=[target_url],
            )
        )
        return WebsiteAuditOutput(
            target_url=target_url,
            pages_checked=0,
            score=float(max(0, 100 - rules_map["WEB_UNREACHABLE"].deduction)),
            issues=issues,
            check_items=[
                {
                    "code": "WEB_UNREACHABLE",
                    "title": rules_map["WEB_UNREACHABLE"].title,
                    "passed": False,
                    "detail": f"首页抓取失败：{home_resp.status_code} {home_resp.error or ''}".strip(),
                    "evidence_urls": [target_url],
                }
            ],
            consistency={"verified_terms_total": len(verified_fact_terms or []), "matched_terms": [], "coverage_rate": 0.0},
            ai_bot_status=[],
            pages=[],
        )

    home_summary, internal_links, home_text = _analyze_html_page(
        home_resp, thresholds.min_visible_text_chars
    )
    pages: list[WebsitePageSummary] = [home_summary]
    all_visible_texts: list[str] = [f"{home_summary.title} {home_summary.description} {home_text}"]

    max_sample = min(crawl_cfg.max_pages, thresholds.max_crawl_sample_pages)
    for link in internal_links[: max(0, max_sample - 1)]:
        sub_resp = active_fetcher.fetch(link, float(crawl_cfg.timeout_s))
        if 200 <= sub_resp.status_code < 400:
            sub_summary, _, sub_text = _analyze_html_page(sub_resp, thresholds.min_visible_text_chars)
            pages.append(sub_summary)
            all_visible_texts.append(f"{sub_summary.title} {sub_summary.description} {sub_text}")

    # TDK / H1 / JSON-LD / Viewport / JS 渲染校验
    missing_title_urls = [p.url for p in pages if not p.title]
    if missing_title_urls:
        issues.append(
            _make_issue(
                rules_map["WEB_MISSING_TITLE"],
                evidence=f"{len(missing_title_urls)}/{len(pages)} 个页面缺少 <title>",
                affected_urls=missing_title_urls,
            )
        )

    titles = [p.title for p in pages if p.title]
    if len(titles) > 1 and len(set(titles)) < len(titles):
        issues.append(
            _make_issue(
                rules_map["WEB_DUPLICATE_TITLE"],
                evidence=f"抽样 {len(pages)} 页发现重复 Title",
                affected_urls=[p.url for p in pages],
            )
        )

    missing_desc_urls = [p.url for p in pages if not p.description]
    if missing_desc_urls:
        issues.append(
            _make_issue(
                rules_map["WEB_MISSING_DESCRIPTION"],
                evidence=f"{len(missing_desc_urls)}/{len(pages)} 个页面缺少 Meta Description",
                affected_urls=missing_desc_urls,
            )
        )

    descs = [p.description for p in pages if p.description]
    if len(descs) > 1 and len(set(descs)) < len(descs):
        issues.append(
            _make_issue(
                rules_map["WEB_DUPLICATE_DESCRIPTION"],
                evidence=f"抽样 {len(pages)} 页发现重复 Description",
                affected_urls=[p.url for p in pages],
            )
        )

    missing_h1_urls = [p.url for p in pages if p.h1_count == 0]
    if missing_h1_urls:
        issues.append(
            _make_issue(
                rules_map["WEB_MISSING_H1"],
                evidence=f"{len(missing_h1_urls)}/{len(pages)} 个页面缺少 <h1> 标签",
                affected_urls=missing_h1_urls,
            )
        )

    if not any(p.jsonld_types for p in pages):
        issues.append(
            _make_issue(
                rules_map["WEB_MISSING_JSONLD"],
                evidence="抽样页面均未检出有效 JSON-LD 结构化数据",
                affected_urls=[p.url for p in pages],
            )
        )

    if not all(p.has_viewport for p in pages):
        issues.append(
            _make_issue(
                rules_map["WEB_NO_VIEWPORT"],
                evidence="存在页面未声明移动端 viewport meta 标签",
                affected_urls=[p.url for p in pages if not p.has_viewport],
            )
        )

    # 若启用了 Crawl4AI 且为真实在线抓取（未注入离线 fetcher），对首页做 JS 渲染前后正文量对比
    if fetcher is None and crawl_cfg.enable_crawl4ai and pages:
        c4_home = crawl_with_crawl4ai(pages[0].url, timeout_s=float(crawl_cfg.crawl4ai_timeout_s))
        if c4_home.get("available") and c4_home.get("success"):
            rendered_chars = int(c4_home.get("rendered_text_chars") or 0)
            pages[0].rendered_text_chars = rendered_chars
            static_chars = max(pages[0].visible_text_chars, 1)
            gap_ratio = round(rendered_chars / static_chars, 2)
            pages[0].js_render_gap_ratio = gap_ratio
            if rendered_chars >= thresholds.min_visible_text_chars and gap_ratio >= 3.0:
                pages[0].suspected_js_shell = True

    js_shell_urls = [p.url for p in pages if p.suspected_js_shell]
    if js_shell_urls:
        home_p = pages[0] if pages else None
        if home_p and home_p.rendered_text_chars is not None and home_p.js_render_gap_ratio:
            js_evidence = (
                f"Crawl4AI 动态渲染对比：人眼可见约 {home_p.rendered_text_chars} 字，"
                f"但 AI 爬虫静态抓取仅见 {home_p.visible_text_chars} 字（膨胀比 {home_p.js_render_gap_ratio}x），存在严重 JS 空壳风险"
            )
        else:
            js_evidence = f"首页或子页纯 HTML 可见字符不足 {thresholds.min_visible_text_chars} 字且含 SPA 挂载点"
        issues.append(
            _make_issue(
                rules_map["WEB_JS_RENDER_RISK"],
                evidence=js_evidence,
                affected_urls=js_shell_urls,
            )
        )

    # robots.txt 与 AI 爬虫放行检查
    robots_url = f"{origin}/robots.txt"
    robots_resp = active_fetcher.fetch(robots_url, float(crawl_cfg.timeout_s))
    has_robots, ai_bot_status, blocked_bots = _evaluate_robots_for_ai_bots(
        robots_resp, target_url, all_bots
    )
    if not has_robots:
        issues.append(
            _make_issue(
                rules_map["WEB_MISSING_ROBOTS"],
                evidence=f"请求 {robots_url} 返回 HTTP {robots_resp.status_code}",
                affected_urls=[robots_url],
            )
        )
    elif blocked_bots:
        issues.append(
            _make_issue(
                rules_map["WEB_ROBOTS_BLOCK_AI_BOT"],
                evidence=f"以下 AI 爬虫被禁止抓取：{', '.join(blocked_bots)}",
                affected_urls=[robots_url],
            )
        )

    # sitemap.xml 检查
    sitemap_url = f"{origin}/sitemap.xml"
    sitemap_resp = active_fetcher.fetch(sitemap_url, float(crawl_cfg.timeout_s))
    has_sitemap = (
        200 <= sitemap_resp.status_code < 400
        and ("<urlset" in sitemap_resp.text.lower() or "<sitemapindex" in sitemap_resp.text.lower())
    )
    if not has_sitemap:
        issues.append(
            _make_issue(
                rules_map["WEB_MISSING_SITEMAP"],
                evidence=f"未检测到有效 XML 站点地图 ({sitemap_url}, HTTP {sitemap_resp.status_code})",
                affected_urls=[sitemap_url],
            )
        )

    # 官网文案与已核验事实卡关键词一致性检查
    combined_corpus = "\n".join(all_visible_texts).lower()
    unique_terms = [t.strip() for t in dict.fromkeys(verified_fact_terms or []) if t and t.strip()]
    matched_terms = [term for term in unique_terms if term.lower() in combined_corpus]
    coverage = round(len(matched_terms) / len(unique_terms), 4) if unique_terms else 1.0

    total_deduction = sum(int(item["deduction"]) for item in issues)
    final_score = float(max(0, min(100, 100 - total_deduction)))

    failed_map = {iss["code"]: iss for iss in issues}
    website_check_codes = [
        ("WEB_UNREACHABLE", f"官网首页返回 HTTP {home_resp.status_code}，共抽样 {len(pages)} 页"),
        ("WEB_MISSING_TITLE", f"抽样 {len(pages)} 页均已配置 <title> 标题"),
        ("WEB_DUPLICATE_TITLE", f"抽样 {len(pages)} 页标题无重复"),
        ("WEB_MISSING_DESCRIPTION", f"抽样 {len(pages)} 页均已配置 Meta Description"),
        ("WEB_MISSING_H1", f"抽样 {len(pages)} 页均包含 <h1> 主标题"),
        ("WEB_MISSING_JSONLD", f"已检测到结构化数据：{', '.join({t for p in pages for t in p.jsonld_types}) or '—'}"),
        ("WEB_NO_VIEWPORT", f"抽样 {len(pages)} 页均已配置移动端 viewport"),
        ("WEB_JS_RENDER_RISK", "纯 HTML 可见正文充足，无 SPA 空壳风险"),
        ("WEB_MISSING_ROBOTS", f"已配置 {robots_url}"),
        ("WEB_ROBOTS_BLOCK_AI_BOT", f"已放行全部 {len(ai_bot_status)} 个国内外 AI 爬虫"),
        ("WEB_MISSING_SITEMAP", f"已配置有效站点地图 {sitemap_url}"),
    ]
    check_items = []
    for code, pass_detail in website_check_codes:
        rule = rules_map[code]
        if code in failed_map:
            iss = failed_map[code]
            check_items.append(
                {
                    "code": code,
                    "title": rule.title,
                    "passed": False,
                    "detail": iss["evidence"],
                    "evidence_urls": iss["affected_urls"],
                }
            )
        else:
            check_items.append(
                {
                    "code": code,
                    "title": rule.title,
                    "passed": True,
                    "detail": pass_detail,
                    "evidence_urls": [target_url],
                }
            )

    return WebsiteAuditOutput(
        target_url=target_url,
        pages_checked=len(pages),
        score=final_score,
        issues=issues,
        check_items=check_items,
        consistency={
            "verified_terms_total": len(unique_terms),
            "matched_terms": matched_terms,
            "missing_terms": [t for t in unique_terms if t not in matched_terms],
            "coverage_rate": coverage,
        },
        ai_bot_status=ai_bot_status,
        pages=pages,
    )


def run_geo_whitebox_audit(
    raw_url: str,
    *,
    fetcher: PageFetcher | None = None,
) -> dict[str, Any]:
    """GEO 白盒可读性体检打分仪（零大模型费用，100% 确定性规则，5 项硬指标每项 20 分）。

    5 项硬指标：
    1. robots.txt AI 爬虫放行
    2. Schema.org JSON-LD 覆盖
    3. llms.txt 存在性
    4. JS 渲染前后正文丢失率
    5. 核心参数是否为纯文本 HTML 表格而非图片
    """
    from datetime import datetime, timezone

    bundle = get_config_bundle()
    crawl_cfg = bundle.settings.crawl
    thresholds = bundle.audit_rules.thresholds
    all_bots = [
        *bundle.ai_bot_user_agents.domestic_ai_and_search_bots,
        *bundle.ai_bot_user_agents.global_ai_bots,
    ]

    target_url = normalize_website_url(raw_url)
    parsed_root = urlparse(target_url)
    origin = f"{parsed_root.scheme}://{parsed_root.netloc}"
    active_fetcher = fetcher or HttpxPageFetcher()
    timeout_s = min(float(crawl_cfg.timeout_s), 8.0) if fetcher is None else float(crawl_cfg.timeout_s)

    home_resp = active_fetcher.fetch(target_url, timeout_s)

    # 通用工业老官网适配：若 https:// 连接失败或超时，自动依次回退探测 http://、https://www.、http://www.
    if fetcher is None and (home_resp.status_code == 0 or home_resp.status_code >= 400):
        host = parsed_root.netloc
        path_part = parsed_root.path or ""
        alt_candidates: list[str] = []
        if parsed_root.scheme == "https":
            alt_candidates.append(f"http://{host}{path_part}")
        if not host.lower().startswith("www."):
            alt_candidates.append(f"http://www.{host}{path_part}")
            alt_candidates.append(f"https://www.{host}{path_part}")
        for alt_url in alt_candidates:
            alt_resp = active_fetcher.fetch(alt_url, timeout_s)
            if 200 <= alt_resp.status_code < 400 and (alt_resp.text or "").strip():
                home_resp = alt_resp
                target_url = alt_resp.url or alt_url
                parsed_root = urlparse(target_url)
                origin = f"{parsed_root.scheme}://{parsed_root.netloc}"
                break

    robots_url = f"{origin}/robots.txt"
    robots_resp = active_fetcher.fetch(robots_url, timeout_s)
    llms_url = f"{origin}/llms.txt"
    llms_resp = active_fetcher.fetch(llms_url, timeout_s)

    now_iso = datetime.now(timezone.utc).isoformat()
    reachable = 200 <= home_resp.status_code < 400 and bool(home_resp.text.strip())

    # 1. robots.txt AI 爬虫放行（20 分）
    has_robots, ai_bot_status, blocked_bots = _evaluate_robots_for_ai_bots(
        robots_resp, target_url, all_bots
    )
    if has_robots and not blocked_bots:
        m1_score, m1_status = 20, "pass"
        m1_detail = f"已配置 robots.txt 且放行全部 {len(ai_bot_status)} 个主流 AI 爬虫。"
    elif not has_robots:
        m1_score, m1_status = 12, "warn"
        m1_detail = f"未检测到 {robots_url}（HTTP {robots_resp.status_code}），虽默认放行但建议显式声明放行规则。"
    else:
        m1_score, m1_status = 0, "fail"
        m1_detail = f"robots.txt 拦截了以下 AI 爬虫：{', '.join(blocked_bots)}。"

    # DOM 分析（用于指标 2、4、5）
    page_title = ""
    text_excerpt = ""
    jsonld_types: list[str] = []
    visible_chars = 0
    suspected_js_shell = False
    rendered_chars: int | None = None
    js_loss_pct: float | None = None
    table_count = 0
    table_rows = 0
    img_count = 0
    spec_img_count = 0

    if reachable:
        summary, _, visible_text = _analyze_html_page(home_resp, thresholds.min_visible_text_chars)
        page_title = summary.title
        text_excerpt = visible_text[:300]
        jsonld_types = summary.jsonld_types
        visible_chars = summary.visible_text_chars
        suspected_js_shell = summary.suspected_js_shell
        try:
            tree = lxml_html.fromstring(home_resp.text)
            tables = tree.xpath("//table")
            table_count = len(tables)
            table_rows = len(tree.xpath("//table//tr"))
            imgs = tree.xpath("//img")
            img_count = len(imgs)
            for img in imgs:
                alt = str(img.get("alt") or "") + " " + str(img.get("src") or "")
                if any(k in alt.lower() for k in ("spec", "param", "参数", "规格", "检测", "详情", "表")):
                    spec_img_count += 1
        except Exception:
            pass

        if fetcher is None and crawl_cfg.enable_crawl4ai:
            c4 = crawl_with_crawl4ai(target_url, timeout_s=float(crawl_cfg.crawl4ai_timeout_s))
            if c4.get("available") and c4.get("success"):
                rendered_chars = int(c4.get("rendered_text_chars") or 0)
                if rendered_chars > 0:
                    js_loss_pct = round(max(0.0, (rendered_chars - visible_chars) / rendered_chars) * 100.0, 1)

    # 2. Schema.org JSON-LD 覆盖（20 分）
    if not reachable:
        m2_score, m2_status = 0, "fail"
        m2_detail = f"目标页不可达（HTTP {home_resp.status_code} {home_resp.error or ''}）。".strip()
    elif len(jsonld_types) >= 2:
        m2_score, m2_status = 20, "pass"
        m2_detail = f"检出完整 Schema.org JSON-LD 类型：{', '.join(jsonld_types)}。"
    elif len(jsonld_types) == 1:
        m2_score, m2_status = 12, "warn"
        m2_detail = f"仅检出 1 种 JSON-LD（{jsonld_types[0]}），建议补齐 Organization + Product + FAQPage。"
    else:
        m2_score, m2_status = 0, "fail"
        m2_detail = "未检出任何 <script type='application/ld+json'> 结构化数据，AI 难以稳定抽取实体参数。"

    # 3. llms.txt 存在性（20 分）
    has_llms = 200 <= llms_resp.status_code < 400 and len((llms_resp.text or "").strip()) >= 20
    if has_llms:
        m3_score, m3_status = 20, "pass"
        m3_detail = f"已部署 {llms_url}（约 {len(llms_resp.text.strip())} 字符），支持 AI 索引直达核心档案。"
    else:
        m3_score, m3_status = 0, "fail"
        m3_detail = f"未检测到有效 {llms_url}（HTTP {llms_resp.status_code}），建议部署标准 llms.txt 导航文件。"

    # 4. JS 渲染前后正文丢失率（20 分）
    if not reachable:
        m4_score, m4_status = 0, "fail"
        m4_detail = "页面抓取失败，无法评估 JS 渲染正文丢失率。"
    elif js_loss_pct is not None:
        if js_loss_pct <= 20.0:
            m4_score, m4_status = 20, "pass"
            m4_detail = f"JS 渲染丢失率仅 {js_loss_pct}%（静态 {visible_chars} 字 vs 渲染 {rendered_chars} 字），AI 爬虫可直接读取。"
        elif js_loss_pct <= 60.0:
            m4_score, m4_status = 10, "warn"
            m4_detail = f"JS 渲染丢失率 {js_loss_pct}%（静态 {visible_chars} 字 vs 渲染 {rendered_chars} 字），部分参数依赖前端脚本加载。"
        else:
            m4_score, m4_status = 0, "fail"
            m4_detail = f"严重 JS 空壳：正文丢失率高达 {js_loss_pct}%（静态仅 {visible_chars} 字），AI 爬虫几乎看不到正文。"
    elif suspected_js_shell:
        m4_score, m4_status = 0, "fail"
        m4_detail = f"静态 HTML 可见正文仅 {visible_chars} 字且含 SPA 挂载点，疑似纯 JS 渲染空壳，丢失率预估 >80%。"
    else:
        m4_score, m4_status = 20, "pass"
        m4_detail = f"静态 HTML 可见正文 {visible_chars} 字，无 SPA 空壳特征，AI 爬虫可直接解析。"

    # 5. 核心参数是否为纯文本 HTML 表格而非图片（20 分）
    if not reachable:
        m5_score, m5_status = 0, "fail"
        m5_detail = "页面抓取失败，无法评估参数表格文本化程度。"
    elif table_count >= 1 and table_rows >= 2:
        m5_score, m5_status = 20, "pass"
        m5_detail = f"检出 {table_count} 个纯文本 HTML <table>（共 {table_rows} 行），参数可被 AI 无损抽取。"
    elif img_count >= 3 and table_count == 0:
        m5_score, m5_status = 0, "fail"
        m5_detail = (
            f"未检出 HTML 表格，但发现 {img_count} 张图片（含疑似参数/详情图 {spec_img_count} 张），"
            "AI 文本爬虫无法读取图片里的型号与参数！"
        )
    else:
        m5_score, m5_status = 10, "warn"
        m5_detail = f"未检出标准 HTML <table> 参数表（当前图片 {img_count} 张），建议将核心规格表改为纯文本 HTML 表格。"

    metrics = [
        {
            "key": "robots_ai_allow",
            "name": "robots.txt AI 爬虫放行",
            "max_score": 20,
            "score": m1_score,
            "deduction": 20 - m1_score,
            "status": m1_status,
            "detail": m1_detail,
            "evidence_url": robots_url,
        },
        {
            "key": "schema_jsonld",
            "name": "Schema.org JSON-LD 覆盖",
            "max_score": 20,
            "score": m2_score,
            "deduction": 20 - m2_score,
            "status": m2_status,
            "detail": m2_detail,
            "evidence_url": target_url,
        },
        {
            "key": "llms_txt",
            "name": "llms.txt 存在性",
            "max_score": 20,
            "score": m3_score,
            "deduction": 20 - m3_score,
            "status": m3_status,
            "detail": m3_detail,
            "evidence_url": llms_url,
        },
        {
            "key": "js_render_loss",
            "name": "JS 渲染前后正文丢失率",
            "max_score": 20,
            "score": m4_score,
            "deduction": 20 - m4_score,
            "status": m4_status,
            "detail": m4_detail,
            "evidence_url": target_url,
        },
        {
            "key": "html_table_params",
            "name": "核心参数纯文本 HTML 表格化",
            "max_score": 20,
            "score": m5_score,
            "deduction": 20 - m5_score,
            "status": m5_status,
            "detail": m5_detail,
            "evidence_url": target_url,
        },
    ]
    total_score = sum(item["score"] for item in metrics)
    grade = "A (AI 友好)" if total_score >= 85 else ("B (部分缺失)" if total_score >= 60 else "C (AI 失明高风险)")

    return {
        "target_url": target_url,
        "reachable": reachable,
        "http_status": home_resp.status_code,
        "page_title": page_title,
        "text_excerpt": text_excerpt,
        "total_score": total_score,
        "max_score": 100,
        "grade": grade,
        "checked_at": now_iso,
        "source_badge": "real_crawl" if reachable else "not_detected",
        "metrics": metrics,
        "ai_bot_status": ai_bot_status,
        "stats": {
            "visible_text_chars": visible_chars,
            "rendered_text_chars": rendered_chars,
            "js_loss_pct": js_loss_pct,
            "table_count": table_count,
            "table_rows": table_rows,
            "img_count": img_count,
            "jsonld_types": jsonld_types,
            "has_llms_txt": has_llms,
        },
    }
