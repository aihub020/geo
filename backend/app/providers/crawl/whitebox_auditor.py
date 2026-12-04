"""官网 GEO 4 维白盒体检引擎（robots AI 放行 / Schema JSON-LD / JS 渲染损失 / HTML 规格表）。"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse

from lxml import html as lxml_html

from app.core.config import get_config_bundle
from app.providers.crawl.page_fetcher import (
    FetchResponse,
    HttpxPageFetcher,
    PageFetcher,
    _analyze_html_page,
    _evaluate_robots_for_ai_bots,
    _extract_jsonld_types,
    crawl_with_crawl4ai,
    normalize_website_url,
)

def _product_link_priority(url: str) -> int:
    low = (url or "").lower()
    if any(k in low for k in ("product", "prod", "cp", "goods", "item", "spec", "model", "detail", "show")):
        return 3
    if any(k in low for k in ("tech", "case", "solution", "about", "cert", "quality")):
        return 2
    return 1


def run_geo_whitebox_audit(
    raw_url: str,
    *,
    fetcher: PageFetcher | None = None,
    sample_pages: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """GEO 白盒可读性体检打分仪（零大模型费用，配置化权重，抽样首页+核心产品内页）。

    配置化指标（权重读取 config/audit_rules.yaml -> whitebox_weights）：
    1. robots.txt AI 爬虫放行（无 robots.txt 视为默认放行不扣分）
    2. Schema.org JSON-LD 覆盖（首页+核心产品内页合并统计）
    3. llms.txt 存在性（低权重前瞻加分项，不倒扣基础分）
    4. JS 渲染前后正文丢失率（未装无头浏览器时标 not_measured 且不计入分母）
    5. 核心参数纯文本 HTML 表格化（首页+核心产品内页合并统计）
    """
    from datetime import datetime, timezone

    bundle = get_config_bundle()
    crawl_cfg = bundle.settings.crawl
    thresholds = bundle.audit_rules.thresholds
    weights = bundle.audit_rules.whitebox_weights
    all_bots = [
        *bundle.ai_bot_user_agents.domestic_ai_and_search_bots,
        *bundle.ai_bot_user_agents.global_ai_bots,
    ]

    target_url = normalize_website_url(raw_url)
    parsed_root = urlparse(target_url)
    origin = f"{parsed_root.scheme}://{parsed_root.netloc}"
    active_fetcher = fetcher or HttpxPageFetcher()
    timeout_s = min(float(crawl_cfg.timeout_s), 8.0) if fetcher is None else float(crawl_cfg.timeout_s)

    if sample_pages:
        home_url_0, home_html_0 = sample_pages[0]
        home_resp = FetchResponse(url=home_url_0 or target_url, status_code=200 if (home_html_0 or "").strip() else 0, text=home_html_0 or "")
        target_url = home_resp.url or target_url
        parsed_root = urlparse(target_url)
        origin = f"{parsed_root.scheme}://{parsed_root.netloc}"
    else:
        home_resp = active_fetcher.fetch(target_url, timeout_s)

    # 通用工业老官网适配：若 https:// 连接失败或超时，自动依次回退探测 http://、https://www.、http://www.
    if not sample_pages and fetcher is None and (home_resp.status_code == 0 or home_resp.status_code >= 400):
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

    # 1. robots.txt AI 爬虫放行（无 robots.txt 视为默认放行，不扣分）
    w_robots = int(weights.robots_ai_allow)
    has_robots, ai_bot_status, blocked_bots = _evaluate_robots_for_ai_bots(
        robots_resp, target_url, all_bots
    )
    if has_robots and not blocked_bots:
        m1_score, m1_status = w_robots, "pass"
        m1_detail = f"已配置 robots.txt 且放行全部 {len(ai_bot_status)} 个主流 AI 爬虫。"
    elif not has_robots:
        m1_score, m1_status = w_robots, "pass"
        m1_detail = f"未检测到 {robots_url}（HTTP {robots_resp.status_code}），按标准协议视为默认放行全部 AI 爬虫（不扣分）。"
    else:
        m1_score, m1_status = 0, "fail"
        m1_detail = f"robots.txt 拦截了以下 AI 爬虫：{', '.join(blocked_bots)}。"

    # DOM 分析（抽样首页 + 核心产品内页，用于指标 2、4、5）
    page_title = ""
    text_excerpt = ""
    jsonld_types: list[str] = []
    visible_chars = 0
    suspected_js_shell = False
    rendered_chars: int | None = None
    js_loss_pct: float | None = None
    table_count = 0
    table_rows = 0
    spec_table_count = 0
    spec_table_rows = 0
    img_count = 0
    spec_img_count = 0
    sampled_urls: list[str] = []

    if reachable:
        summary, home_internal_links, visible_text = _analyze_html_page(home_resp, thresholds.min_visible_text_chars)
        page_title = summary.title
        text_excerpt = visible_text[:300]
        visible_chars = summary.visible_text_chars
        suspected_js_shell = summary.suspected_js_shell

        audited_page_pairs: list[tuple[str, str]] = [(target_url, home_resp.text)]
        max_inner = int(weights.max_sample_product_pages)
        if sample_pages and len(sample_pages) > 1:
            inner_candidates = sorted(sample_pages[1:], key=lambda kv: -_product_link_priority(kv[0]))
            for p_u, p_h in inner_candidates[:max_inner]:
                if p_u and (p_h or "").strip():
                    audited_page_pairs.append((p_u, p_h))
        elif max_inner > 0 and home_internal_links:
            prioritized_links = sorted(home_internal_links, key=lambda u: -_product_link_priority(u))
            for link_u in prioritized_links[:max_inner]:
                sub_resp = active_fetcher.fetch(link_u, timeout_s)
                if 200 <= sub_resp.status_code < 400 and (sub_resp.text or "").strip():
                    audited_page_pairs.append((sub_resp.url or link_u, sub_resp.text))

        sampled_urls = [u for u, _ in audited_page_pairs]
        seen_jsonld: list[str] = []
        spec_cell_re = re.compile(
            r"(?:\d+(?:\.\d+)?\s*(?:%|℃|°C|mm|cm|m|μm|um|kg|g|t|吨|目|MPa|kPa|Pa|bar|W|kW|V|A|Hz|rpm|m³/h|pH)|"
            r"(?:GB/?T?\s*\d+|ISO\s*\d+|ASTM|DN\d+|PN\d+|≥|≤|±))"
        )
        for p_u, p_html in audited_page_pairs:
            p_resp = FetchResponse(url=p_u, status_code=200, text=p_html)
            p_sum, _, _ = _analyze_html_page(p_resp, thresholds.min_visible_text_chars)
            for jt in p_sum.jsonld_types:
                if jt not in seen_jsonld:
                    seen_jsonld.append(jt)
            try:
                tree = lxml_html.fromstring(p_html)
                tables = tree.xpath("//table")
                table_count += len(tables)
                table_rows += len(tree.xpath("//table//tr"))
                for tbl in tables:
                    if len(tbl.xpath(".//a")) >= 6:
                        continue
                    valid_spec_tr = 0
                    for tr in tbl.xpath(".//tr"):
                        cells = [re.sub(r"\s+", " ", c.text_content() or "").strip() for c in tr.xpath("./th|./td")]
                        non_empty = [c for c in cells if c]
                        if len(non_empty) >= 2 and any(spec_cell_re.search(c) for c in non_empty[1:]):
                            valid_spec_tr += 1
                    if valid_spec_tr >= 2:
                        spec_table_count += 1
                        spec_table_rows += valid_spec_tr
                imgs = tree.xpath("//img")
                img_count += len(imgs)
                for img in imgs:
                    alt = str(img.get("alt") or "") + " " + str(img.get("src") or "")
                    if any(k in alt.lower() for k in ("spec", "param", "参数", "规格", "检测", "详情", "表")):
                        spec_img_count += 1
            except Exception:
                pass
        jsonld_types = seen_jsonld

        if fetcher is None and crawl_cfg.enable_crawl4ai:
            c4 = crawl_with_crawl4ai(target_url, timeout_s=float(crawl_cfg.crawl4ai_timeout_s))
            if c4.get("available") and c4.get("success"):
                rendered_chars = int(c4.get("rendered_text_chars") or 0)
                if rendered_chars > 0:
                    js_loss_pct = round(max(0.0, (rendered_chars - visible_chars) / rendered_chars) * 100.0, 1)

    sampled_n = len(sampled_urls) or (1 if reachable else 0)

    # 2. Schema.org JSON-LD 覆盖（配置化权重，首页+核心产品内页合并统计）
    w_jsonld = int(weights.schema_jsonld)
    if not reachable:
        m2_score, m2_status = 0, "fail"
        m2_detail = f"目标页不可达（HTTP {home_resp.status_code} {home_resp.error or ''}）。".strip()
    elif len(jsonld_types) >= 2:
        m2_score, m2_status = w_jsonld, "pass"
        m2_detail = f"抽样 {sampled_n} 页检出完整 Schema.org JSON-LD 类型：{', '.join(jsonld_types)}。"
    elif len(jsonld_types) == 1:
        m2_score, m2_status = round(w_jsonld * 0.6), "warn"
        m2_detail = f"抽样 {sampled_n} 页仅检出 1 种 JSON-LD（{jsonld_types[0]}），建议补齐 Organization + Product + FAQPage。"
    else:
        m2_score, m2_status = 0, "fail"
        m2_detail = f"抽样 {sampled_n} 页均未检出 <script type='application/ld+json'> 结构化数据，AI 难以稳定抽取实体参数。"

    # 3. llms.txt 存在性（低权重前瞻加分项，不倒扣基础分，防软 404 返回 HTML 误判）
    w_llms_bonus = int(weights.llms_txt_bonus)
    llms_raw = (llms_resp.text or "").strip()
    llms_lower = llms_raw.lower()
    llms_is_html_soft404 = (
        llms_lower.startswith(("<!doctype html", "<html", "<head", "<body"))
        or ("<html" in llms_lower[:400] and "</html>" in llms_lower)
    )
    has_llms = 200 <= llms_resp.status_code < 400 and len(llms_raw) >= 20 and not llms_is_html_soft404
    if has_llms:
        m3_score, m3_status = w_llms_bonus, "pass"
        m3_detail = f"已部署纯文本 {llms_url}（约 {len(llms_raw)} 字符），获得前瞻加分 +{w_llms_bonus} 分。"
    elif llms_is_html_soft404 and 200 <= llms_resp.status_code < 400:
        m3_score, m3_status = 0, "info"
        m3_detail = f"访问 {llms_url} 返回的是 HTML 网页（软 404 兜底页），并非真实纯文本 llms.txt（前瞻加分项，不倒扣基础分）。"
    else:
        m3_score, m3_status = 0, "info"
        m3_detail = f"未检测到有效 {llms_url}（HTTP {llms_resp.status_code}），属低权重前瞻加分项（不倒扣基础分）。"

    # 4. JS 渲染前后正文丢失率（未运行无头浏览器时诚实标记 not_measured 且不计入总分分母）
    w_js = int(weights.js_render_loss)
    m4_max_score = w_js
    if not reachable:
        m4_score, m4_status = 0, "fail"
        m4_detail = "页面抓取失败，无法评估 JS 渲染正文丢失率。"
    elif js_loss_pct is not None:
        if js_loss_pct <= 20.0:
            m4_score, m4_status = w_js, "pass"
            m4_detail = f"JS 渲染丢失率仅 {js_loss_pct}%（静态 {visible_chars} 字 vs 渲染 {rendered_chars} 字），AI 爬虫可直接读取。"
        elif js_loss_pct <= 60.0:
            m4_score, m4_status = round(w_js * 0.5), "warn"
            m4_detail = f"JS 渲染丢失率 {js_loss_pct}%（静态 {visible_chars} 字 vs 渲染 {rendered_chars} 字），部分参数依赖前端脚本加载。"
        else:
            m4_score, m4_status = 0, "fail"
            m4_detail = f"严重 JS 空壳：正文丢失率高达 {js_loss_pct}%（静态仅 {visible_chars} 字），AI 爬虫几乎看不到正文。"
    elif suspected_js_shell:
        m4_score, m4_status = 0, "fail"
        m4_detail = f"静态 HTML 可见正文仅 {visible_chars} 字且含 SPA 挂载点，疑似纯 JS 渲染空壳，丢失率预估 >80%。"
    else:
        m4_score, m4_max_score, m4_status = 0, 0, "not_measured"
        m4_detail = (
            f"未启用无头浏览器（crawl4ai/Chromium），无法实测 JS 渲染前后正文丢失率"
            f"（本项诚实标注为 not_measured，不计入总分分母；静态 HTML 检出 {visible_chars} 字）。"
        )

    # 5. 核心参数是否为纯文本 HTML 表格而非图片（首页+核心产品内页合并统计）
    w_table = int(weights.html_table_params)
    if not reachable:
        m5_score, m5_status = 0, "fail"
        m5_detail = "页面抓取失败，无法评估参数表格文本化程度。"
    elif spec_table_count >= 1 and spec_table_rows >= 2:
        m5_score, m5_status = w_table, "pass"
        m5_detail = f"抽样 {sampled_n} 页检出 {spec_table_count} 个含真实参数数值的纯文本 HTML 规格表（有效参数行 {spec_table_rows} 行），AI 可无损抽取。"
    elif table_count >= 1:
        m5_score, m5_status = round(w_table * 0.4), "warn"
        m5_detail = f"抽样 {sampled_n} 页虽有 {table_count} 个 HTML 表格，但均为普通排版/导航表，未检出含真实型号与数字参数的纯文本规格表。"
    elif img_count >= 3 and table_count == 0:
        m5_score, m5_status = 0, "fail"
        m5_detail = (
            f"抽样 {sampled_n} 页未检出 HTML 表格，但发现 {img_count} 张图片（含疑似参数/详情图 {spec_img_count} 张），"
            "AI 文本爬虫无法读取图片里的型号与参数！"
        )
    else:
        m5_score, m5_status = round(w_table * 0.5), "warn"
        m5_detail = f"抽样 {sampled_n} 页未检出含数字参数的 HTML <table> 规格表（当前图片 {img_count} 张），建议将核心规格表改为纯文本 HTML 表格。"

    metrics = [
        {
            "key": "robots_ai_allow",
            "name": "robots.txt AI 爬虫放行",
            "max_score": w_robots,
            "score": m1_score,
            "deduction": max(0, w_robots - m1_score),
            "status": m1_status,
            "is_bonus": False,
            "detail": m1_detail,
            "evidence_url": robots_url,
        },
        {
            "key": "schema_jsonld",
            "name": "Schema.org JSON-LD 覆盖",
            "max_score": w_jsonld,
            "score": m2_score,
            "deduction": max(0, w_jsonld - m2_score),
            "status": m2_status,
            "is_bonus": False,
            "detail": m2_detail,
            "evidence_url": target_url,
        },
        {
            "key": "llms_txt",
            "name": "llms.txt 前瞻协议（加分项）",
            "max_score": 0,
            "bonus_max_score": w_llms_bonus,
            "score": m3_score,
            "deduction": 0,
            "status": m3_status,
            "is_bonus": True,
            "detail": m3_detail,
            "evidence_url": llms_url,
        },
        {
            "key": "js_render_loss",
            "name": "JS 渲染前后正文丢失率",
            "max_score": m4_max_score,
            "score": m4_score,
            "deduction": max(0, m4_max_score - m4_score),
            "status": m4_status,
            "is_bonus": False,
            "detail": m4_detail,
            "evidence_url": target_url,
        },
        {
            "key": "html_table_params",
            "name": "核心参数纯文本 HTML 表格化",
            "max_score": w_table,
            "score": m5_score,
            "deduction": max(0, w_table - m5_score),
            "status": m5_status,
            "is_bonus": False,
            "detail": m5_detail,
            "evidence_url": target_url,
        },
    ]
    base_score = sum(item["score"] for item in metrics if not item.get("is_bonus"))
    bonus_score = sum(item["score"] for item in metrics if item.get("is_bonus"))
    max_score = sum(item["max_score"] for item in metrics if not item.get("is_bonus"))
    total_score = min(max_score, base_score + bonus_score) if max_score > 0 else 0
    score_ratio = (total_score / max_score) if max_score > 0 else 0.0
    grade = "A (AI 友好)" if score_ratio >= 0.85 else ("B (部分缺失)" if score_ratio >= 0.60 else "C (AI 失明高风险)")

    return {
        "target_url": target_url,
        "reachable": reachable,
        "http_status": home_resp.status_code,
        "page_title": page_title,
        "text_excerpt": text_excerpt,
        "base_score": base_score,
        "bonus_score": bonus_score,
        "total_score": total_score,
        "max_score": max_score,
        "grade": grade,
        "checked_at": now_iso,
        "source_badge": "real_crawl" if reachable else "not_detected",
        "metrics": metrics,
        "ai_bot_status": ai_bot_status,
        "stats": {
            "sampled_pages_count": sampled_n,
            "sampled_urls": sampled_urls,
            "visible_text_chars": visible_chars,
            "rendered_text_chars": rendered_chars,
            "js_loss_pct": js_loss_pct,
            "table_count": table_count,
            "table_rows": table_rows,
            "spec_table_count": spec_table_count,
            "spec_table_rows": spec_table_rows,
            "img_count": img_count,
            "jsonld_types": jsonld_types,
            "has_llms_txt": has_llms,
        },
    }
