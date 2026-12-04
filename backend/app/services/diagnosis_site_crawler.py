"""第 1 步：官网全站多内页深度爬取（15~25 个核心内页 -> 自动填充企业资料库）。"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urljoin, urlparse

from lxml import html as lxml_html

from app.core.config import get_config_bundle
from app.providers.crawl.website_auditor import (
    HttpxPageFetcher,
    PageFetcher,
    normalize_website_url,
    run_geo_whitebox_audit,
)
from app.services import site_extractor_helpers
from app.services.diagnosis_site_quality import (
    _CERT_PATTERN,
    _PHONE_PATTERN,
    _SPEC_DATE_RE,
    _SPEC_NOISE_WORDS,
    _classify_link_section,
    _clean_text,
    _extract_clean_page_text,
    _fetch_with_scheme_fallback,
    _is_seo_stuffed_intro,
    _llm_refine_site_facts_and_defects,
    _scan_page_content_defects,
    is_valid_spec_row,
)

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
    snapshot_blocks: list[str] = []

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
        page_raw_parts = [p for p in (f"=== [{p_url}] {title} ===", meta_desc, clean_excerpt, body_text) if p]
        snapshot_blocks.append("\n".join(page_raw_parts))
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

        # 企业简介：严禁使用 SEO 关键词堆砌或纯英文标语，优先从 about/home 页挑选中文企业简介
        intro_candidates: list[str] = []
        if sec == "about" and clean_excerpt:
            intro_candidates.extend(clean_excerpt.splitlines())
        if sec in ("about", "home"):
            intro_candidates.extend(_clean_text(p.text_content()) for p in tree.xpath("//p"))
            if meta_desc:
                intro_candidates.append(meta_desc)
        picked_intro = site_extractor_helpers.pick_clean_company_intro(intro_candidates)
        if picked_intro:
            # 若已有简介是纯英文而新挑到的是中文简介，优先替换为中文简介
            if not company_intro or (
                not re.search(r"[\u4e00-\u9fff]", company_intro)
                and re.search(r"[\u4e00-\u9fff]", picked_intro)
            ):
                company_intro = picked_intro

        # 产品名称提取（兼容现代语义标签 + 正文“名称：xxx” + 产品详情页标题）
        for txt in site_extractor_helpers.extract_products_from_page(
            tree,
            title=title,
            clean_excerpt=clean_excerpt,
            sec=sec,
        ):
            if (
                not _SPEC_DATE_RE.search(txt)
                and not any(sw in txt.lower() for sw in _SPEC_NOISE_WORDS)
                and txt not in seen_products
            ):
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
                        raw_tr_text = _clean_text(" ".join(c for c in cells if c))
                        spec_rows.append(
                            {
                                "subject": cand_subj,
                                "attribute": cand_attr,
                                "value": cand_val,
                                "source_url": p_url,
                                "source_excerpt": raw_tr_text[:500],
                            }
                        )

        # 补充：对非 <table> 排版的正文/参数列表抽取含真实数值/单位/标准号的规格行
        for trow in site_extractor_helpers.extract_text_spec_rows(
            body_text,
            subject=(p_label or title or "主营产品"),
            source_url=p_url,
            max_rows=10,
        ):
            if is_valid_spec_row(trow["subject"], trow["attribute"], trow["value"]):
                spec_rows.append(trow)

        # 资质证书抽取（仅在干净正文上运行严格词边界正则，杜绝把英文词里的 ce 判成 CE认证）
        for cm in _CERT_PATTERN.finditer(clean_excerpt or body_text):
            cval = cm.group(0).strip()
            if cval.isascii():
                cval = cval.upper()
            if cval not in seen_certs:
                seen_certs.add(cval)
                certifications.append(cval)

        # 联系方式与地址（严格边界匹配，杜绝把无关数字与手机号前 8 位拼成假座机）
        for ph in site_extractor_helpers.extract_clean_phones(body_text):
            if ph not in phones:
                phones.append(ph)
        if not address:
            am = re.search(r"(?:地址|厂址|总部)[：:]\s*([^\s。；;]{6,60})", body_text)
            if am:
                address = am.group(1).strip()

    bundle = get_config_bundle()
    content_defects = _scan_page_content_defects(crawled_pages_meta, banned_words=bundle.banned_words)
    allow_paid_ai = bool(getattr(bundle.settings.budget, "allow_paid_ai", False))
    llm_refined = (
        _llm_refine_site_facts_and_defects(base_host, crawled_pages_meta, products, certifications)
        if (fetcher is None and allow_paid_ai)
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
        whitebox = run_geo_whitebox_audit(
            base_url,
            fetcher=active_fetcher,
            sample_pages=[(p_url, p_html) for _sec, p_url, _lbl, p_html in pages_to_process],
        )
    except Exception:
        whitebox = None

    return {
        "reachable": True,
        "target_url": base_url,
        "crawled_page_count": len(clean_pages_meta),
        "crawled_pages": clean_pages_meta,
        "snapshot_text": "\n\n".join(snapshot_blocks),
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
