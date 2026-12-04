"""引用 URL 规范化、公众号指纹兜底与信源实体/平台/台账归因引擎。"""

from __future__ import annotations

import hashlib
import re
import time
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from app.core.config import IndustryPackConfig
from app.providers.ai.probe_client import extract_domain
from app.services.run_service import normalize_citation_url

# 302 跳转解析内存缓存（默认 7 天 TTL，超时降级返回原 URL）
_REDIRECT_CACHE: dict[str, tuple[float, str]] = {}
_REDIRECT_TTL_SECONDS = 7 * 24 * 3600


def resolve_redirect_url(
    raw_url: str,
    *,
    timeout_s: float = 5.0,
    enable_network: bool = False,
) -> str:
    """解析短链/302 跳转后的最终目标 URL（缓存 7 天，超时或离线安全降级返回原 URL）。"""
    clean = (raw_url or "").strip()
    if not clean or not clean.lower().startswith(("http://", "https://")) or not enable_network:
        return clean

    now = time.time()
    cached = _REDIRECT_CACHE.get(clean)
    if cached and (now - cached[0]) < _REDIRECT_TTL_SECONDS:
        return cached[1]

    final = clean
    try:
        with httpx.Client(follow_redirects=True, timeout=timeout_s) as client:
            resp = client.head(clean)
            if resp.url:
                final = str(resp.url)
    except Exception:
        final = clean

    _REDIRECT_CACHE[clean] = (now, final)
    return final


def compute_wechat_fingerprint(title: str, publish_date: str) -> str:
    """计算微信公众号文章稳定指纹：sha256(normalize(title) + '|' + publish_date)。"""
    norm_title = re.sub(r"[\s\W_]+", "", (title or "").strip().lower())
    clean_date = (publish_date or "").strip()
    raw = f"{norm_title}|{clean_date}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _domain_matches(domain: str, target_domain: str) -> bool:
    d = (domain or "").strip().lower()
    t = (target_domain or "").strip().lower()
    if not d or not t:
        return False
    return d == t or d.endswith(f".{t}")


def classify_platform_type(
    domain: str,
    pack: IndustryPackConfig,
    entity_domains: set[str] | None = None,
) -> str:
    """依据实体官网域名与行业包高权重平台清单归类信源类型。"""
    clean_domain = (domain or "").strip().lower()
    if entity_domains and any(_domain_matches(clean_domain, ed) for ed in entity_domains):
        return "official"

    for entry in pack.platforms.b2b:
        if _domain_matches(clean_domain, entry.domain):
            return "b2b"
    for entry in pack.platforms.media_and_associations:
        if _domain_matches(clean_domain, entry.domain):
            return "media_and_associations"
    for entry in pack.platforms.wiki_and_registry:
        if _domain_matches(clean_domain, entry.domain):
            return "wiki_and_registry"
    return "other"


def _extract_entity_content_terms(ent: Mapping[str, Any]) -> list[str]:
    """提取实体用于网页正文归因的全部正向词：全称、简称/别名、品牌词及店铺号。"""
    raw_terms: list[str] = []
    if ent.get("name"):
        raw_terms.append(str(ent["name"]))
    for alias in ent.get("aliases") or []:
        if alias:
            raw_terms.append(str(alias))
    anchors = ent.get("anchors") or {}
    if isinstance(anchors, Mapping):
        for key in ("brand", "brands", "shop_name", "shop_names", "store_id", "store_ids", "shop_id", "keywords", "short_name"):
            val = anchors.get(key)
            if isinstance(val, str) and val.strip():
                raw_terms.append(val.strip())
            elif isinstance(val, (list, tuple)):
                for item in val:
                    if item and str(item).strip():
                        raw_terms.append(str(item).strip())
    # 去重并按长度降序，优先匹配更具体的全称/店铺号
    cleaned = sorted({t.strip() for t in raw_terms if len(t.strip()) >= 2}, key=len, reverse=True)
    return cleaned


def _strip_neg_terms(text: str, negative_aliases: Sequence[Any]) -> str:
    cleaned = text
    for neg in sorted({str(n).strip() for n in negative_aliases if len(str(n).strip()) >= 2}, key=len, reverse=True):
        cleaned = re.sub(re.escape(neg), " ", cleaned, flags=re.IGNORECASE)
    return cleaned


def match_entity_in_page_content(
    page_text: str,
    entities: Sequence[Mapping[str, Any]],
    *,
    page_title: str = "",
) -> tuple[str | None, str | None]:
    """在引用网页标题与正文中匹配我方/竞品（解决爱采购/1688/搜狐/百家号/知乎同域名归因）。

    返回 (matched_entity_id, matched_term)。优先按命中权重（标题权重更高 + 频次 + 词长）选出最归属实体。
    """
    combined = f"{page_title}\n{page_text}".strip()
    if not combined:
        return None, None
    title_low = (page_title or "").lower()

    best_ent_id: str | None = None
    best_term: str | None = None
    best_score = 0

    for ent in entities:
        terms = _extract_entity_content_terms(ent)
        if not terms:
            continue
        sanitized_low = _strip_neg_terms(combined, ent.get("negative_aliases") or []).lower()
        ent_score = 0
        ent_best_term: str | None = None
        for term in terms:
            t_low = term.lower()
            hits = sanitized_low.count(t_low)
            if hits <= 0:
                continue
            in_title = 1 if t_low in title_low else 0
            # 标题命中 +50，正文每次命中按词长加权
            term_score = in_title * 50 + min(hits, 10) * (4 + min(len(term), 12))
            if term_score > ent_score:
                ent_score = term_score
                ent_best_term = term
        if ent_score > best_score and ent_best_term is not None:
            best_score = ent_score
            best_ent_id = str(ent.get("id"))
            best_term = ent_best_term

    return best_ent_id, best_term


def match_citation_attribution(
    raw_url: str,
    entities: Sequence[Mapping[str, Any]],
    action_logs: Sequence[Mapping[str, Any]],
    pack: IndustryPackConfig,
    url_rules: dict[str, Any] | None = None,
    *,
    final_url: str | None = None,
    wechat_fingerprint: str | None = None,
    page_title: str = "",
    page_text: str = "",
    fetch_status: str | None = None,
) -> dict[str, Any]:
    """对单条引用 URL 执行域名归因 + 内容级正文归因（公共平台穿透）+ 发布台账命中匹配。

    匹配顺序：
    1. 实体登记域名精确/子域匹配；
    2. 域名未命中时，在已抓取网页标题与正文中匹配实体全称/简称/品牌词/店铺号；
    3. 遇反爬/登录墙未抓到正文时，诚实标 fetch_status='unfetched'；
    4. 发布台账匹配（规范化 URL 或公众号指纹）。
    """
    norm_url = normalize_citation_url(raw_url, url_rules)
    final_norm = normalize_citation_url(final_url, url_rules) if final_url else ""
    domain = extract_domain(final_norm or norm_url or raw_url)

    all_entity_domains: set[str] = set()
    matched_entity_id: str | None = None
    attribution_method = "unmatched"
    matched_term: str | None = None

    for ent in entities:
        ent_domains = [str(d).strip().lower() for d in (ent.get("domains") or []) if str(d).strip()]
        all_entity_domains.update(ent_domains)
        if matched_entity_id is None and any(_domain_matches(domain, ed) for ed in ent_domains):
            matched_entity_id = str(ent.get("id"))
            attribution_method = "domain"
            matched_term = domain

    # 公共平台（爱采购/1688/搜狐/百家号/知乎等）同域名穿透：用网页正文内容归因
    if matched_entity_id is None:
        if page_text or page_title:
            c_ent_id, c_term = match_entity_in_page_content(page_text, entities, page_title=page_title)
            if c_ent_id is not None:
                matched_entity_id = c_ent_id
                attribution_method = "content_match"
                matched_term = c_term
        elif fetch_status == "unfetched":
            attribution_method = "unfetched"

    candidate_urls = {u for u in (norm_url, final_norm) if u}
    cite_fp = (wechat_fingerprint or "").strip()

    matched_action_log_id: str | None = None
    for log in action_logs:
        pub_raw = str(log.get("published_url") or "").strip()
        if pub_raw:
            pub_norm = normalize_citation_url(pub_raw, url_rules)
            if pub_norm and pub_norm in candidate_urls:
                matched_action_log_id = str(log.get("id"))
                break
        log_fp = str(log.get("wechat_fingerprint") or "").strip()
        if cite_fp and log_fp and cite_fp == log_fp:
            matched_action_log_id = str(log.get("id"))
            break

    platform_type = classify_platform_type(domain, pack, all_entity_domains)
    if fetch_status == "unfetched" and matched_entity_id is None and platform_type == "other":
        platform_type = "unfetched"

    return {
        "normalized_url": norm_url,
        "domain": domain,
        "platform_type": platform_type,
        "matched_entity_id": matched_entity_id,
        "matched_action_log_id": matched_action_log_id,
        "attribution_method": attribution_method,
        "matched_term": matched_term,
        "fetch_status": fetch_status or ("fetched" if (page_text or page_title) else "unfetched"),
    }
