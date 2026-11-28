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


def match_citation_attribution(
    raw_url: str,
    entities: Sequence[Mapping[str, Any]],
    action_logs: Sequence[Mapping[str, Any]],
    pack: IndustryPackConfig,
    url_rules: dict[str, Any] | None = None,
    *,
    final_url: str | None = None,
    wechat_fingerprint: str | None = None,
) -> dict[str, Any]:
    """对单条引用 URL 执行规范化、平台分类、追踪实体匹配与发布台账命中匹配。

    匹配顺序：
    1. 规范化 URL（raw_url 或跳转后的 final_url）精确相等；
    2. 微信公众号文章指纹（wechat_fingerprint）兜底匹配。
    """
    norm_url = normalize_citation_url(raw_url, url_rules)
    final_norm = normalize_citation_url(final_url, url_rules) if final_url else ""
    domain = extract_domain(final_norm or norm_url or raw_url)

    all_entity_domains: set[str] = set()
    matched_entity_id: str | None = None
    for ent in entities:
        ent_domains = [str(d).strip().lower() for d in (ent.get("domains") or []) if str(d).strip()]
        all_entity_domains.update(ent_domains)
        if matched_entity_id is None and any(_domain_matches(domain, ed) for ed in ent_domains):
            matched_entity_id = str(ent.get("id"))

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
    return {
        "normalized_url": norm_url,
        "domain": domain,
        "platform_type": platform_type,
        "matched_entity_id": matched_entity_id,
        "matched_action_log_id": matched_action_log_id,
    }
