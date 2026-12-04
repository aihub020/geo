"""官网技术体检抓取器统一门面（已按职责拆分为 page_fetcher + whitebox_auditor）。"""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from lxml import html as lxml_html

from app.core.config import get_config_bundle
from app.providers.crawl.page_fetcher import (
    FetchResponse,
    HttpxPageFetcher,
    PageFetcher,
    WebsiteAuditOutput,
    WebsitePageSummary,
    _analyze_html_page,
    _evaluate_robots_for_ai_bots,
    _extract_jsonld_types,
    _make_issue,
    crawl_with_crawl4ai,
    extract_competitor_page_markdown,
    normalize_website_url,
)
from app.providers.crawl.whitebox_auditor import (
    _product_link_priority,
    run_geo_whitebox_audit,
)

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
