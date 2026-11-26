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
            return FetchResponse(
                url=str(resp.url),
                status_code=resp.status_code,
                text=resp.text,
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
    suspected_js_shell: bool = False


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

    home_resp = active_fetcher.fetch(target_url, float(crawl_cfg.timeout_s))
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

    js_shell_urls = [p.url for p in pages if p.suspected_js_shell]
    if js_shell_urls:
        issues.append(
            _make_issue(
                rules_map["WEB_JS_RENDER_RISK"],
                evidence=f"首页或子页纯 HTML 可见字符不足 {thresholds.min_visible_text_chars} 字且含 SPA 挂载点",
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
