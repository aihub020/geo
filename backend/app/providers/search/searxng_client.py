"""SearXNG 本地自托管元搜索客户端与全网 5 维自动体检探测引擎。

用途（根治 OQ-03 人工开关痛点）：
1. 零 API 费用聚合抓取百度、必应、搜狗等多引擎搜索结果；
2. 一键自动探测企业在 SEO 收录、B2B 平台入驻、百科词条、工商信息、自媒体 5 个维度的真实快照与证据 URL；
3. 支持离线注入自定义 SearchTransport 进行 100% 确定性单测；当本地容器未启动时优雅降级不崩溃。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from app.core.config import IndustryPackConfig, get_config_bundle


@dataclass
class SearchHit:
    title: str
    url: str
    content: str = ""
    engine: str = "searxng"
    domain: str = ""


@dataclass
class SearchResponse:
    query: str
    available: bool
    hits: list[SearchHit] = field(default_factory=list)
    error: str | None = None


class SearchTransport(Protocol):
    """元搜索传输协议，便于单测注入离线 Mock。"""

    def search(
        self,
        query: str,
        *,
        engines: list[str] | None = None,
        max_results: int = 10,
    ) -> SearchResponse:
        ...


def _extract_host(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


class SearxngClient:
    """调用本地 SearXNG 容器 `/search?format=json` 接口。"""

    def __init__(
        self,
        base_url: str | None = None,
        *,
        engines: list[str] | None = None,
        timeout_s: float | None = None,
    ) -> None:
        cfg = get_config_bundle().settings.signals.searxng
        self.base_url = (base_url or cfg.base_url).rstrip("/")
        self.default_engines = engines if engines is not None else list(cfg.engines)
        self.timeout_s = float(timeout_s if timeout_s is not None else cfg.timeout_s)

    def search(
        self,
        query: str,
        *,
        engines: list[str] | None = None,
        max_results: int = 10,
    ) -> SearchResponse:
        clean_q = (query or "").strip()
        if not clean_q:
            return SearchResponse(query="", available=True, hits=[])

        use_engines = engines if engines is not None else self.default_engines
        params: dict[str, Any] = {
            "q": clean_q,
            "format": "json",
            "language": "zh-CN",
        }
        if use_engines:
            params["engines"] = ",".join(use_engines)

        try:
            with httpx.Client(timeout=httpx.Timeout(self.timeout_s, connect=2.5), follow_redirects=True) as client:
                resp = client.get(f"{self.base_url}/search", params=params)
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            return SearchResponse(
                query=clean_q,
                available=False,
                hits=[],
                error=f"SearXNG 服务（{self.base_url}）不可达或超时：{exc}",
            )

        hits: list[SearchHit] = []
        seen_urls: set[str] = set()
        for row in (payload.get("results") or [])[: max(1, max_results)]:
            url = str(row.get("url") or "").strip()
            title = str(row.get("title") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            hits.append(
                SearchHit(
                    title=title,
                    url=url,
                    content=str(row.get("content") or "").strip(),
                    engine=str(row.get("engine") or "searxng"),
                    domain=_extract_host(url),
                )
            )
        return SearchResponse(query=clean_q, available=True, hits=hits)


_NEGATIVE_SERP_TERMS = ("投诉", "避坑", "骗局", "造假", "不合格", "拉黑", "劣质", "黑心")
_WIKI_DOMAINS = ("baike.baidu.com", "baike.sogou.com", "baike.so.com")
_REGISTRY_DOMAINS = ("tianyancha.com", "qcc.com", "aiqicha.baidu.com", "gsxt.gov.cn")
_SOCIAL_DOMAINS = ("zhihu.com", "mp.weixin.qq.com", "toutiao.com", "baijiahao.baidu.com", "sohu.com", "douyin.com")


def _domain_in_list(domain: str, targets: tuple[str, ...] | list[str]) -> bool:
    d = (domain or "").lower()
    return any(d == t or d.endswith(f".{t}") for t in targets)


def auto_probe_presence_via_searxng(
    *,
    company_name: str,
    aliases: list[str] | None = None,
    official_domains: list[str] | None = None,
    pack: IndustryPackConfig | None = None,
    client: SearchTransport | None = None,
) -> dict[str, Any]:
    """通过 SearXNG 自动探测企业在 SEO/B2B/百科/工商/自媒体 5 个维度的真实收录现状。"""
    searcher = client or SearxngClient()
    name = (company_name or "").strip()
    brand_terms = [t.strip() for t in [name, *(aliases or [])] if t and len(t.strip()) >= 2]
    b2b_domains = [p.domain.lower() for p in (pack.platforms.b2b if pack else []) if p.domain]

    brand_resp = searcher.search(name, max_results=15)
    b2b_resp = searcher.search(f"{name} 爱采购 1688 厂家", max_results=10)
    wiki_resp = searcher.search(f"{name} 百科 企业信用", max_results=10)

    if not brand_resp.available and not b2b_resp.available and not wiki_resp.available:
        return {
            "available": False,
            "error": brand_resp.error or b2b_resp.error or "SearXNG 本地服务未启动",
            "dimensions": {},
        }

    all_hits: list[SearchHit] = []
    seen: set[str] = set()
    for resp in (brand_resp, b2b_resp, wiki_resp):
        for h in resp.hits:
            if h.url not in seen:
                seen.add(h.url)
                all_hits.append(h)

    # 1. SEO 维度
    seo_hits = [
        h for h in brand_resp.hits
        if any(bt.lower() in f"{h.title} {h.content}".lower() for bt in brand_terms)
    ]
    brand_indexed = len(seo_hits) > 0 or (
        bool(official_domains)
        and any(_domain_in_list(h.domain, [d.lower() for d in official_domains]) for h in all_hits)
    )
    negative_hits = [
        h for h in seo_hits
        if any(neg in f"{h.title} {h.content}" for neg in _NEGATIVE_SERP_TERMS)
    ]

    # 2. B2B 平台维度
    matched_b2b_domains: list[str] = []
    b2b_urls: list[str] = []
    for h in all_hits:
        for bd in b2b_domains:
            if _domain_in_list(h.domain, [bd]):
                if bd not in matched_b2b_domains:
                    matched_b2b_domains.append(bd)
                b2b_urls.append(h.url)

    # 3. 百科维度
    wiki_hits = [h for h in all_hits if _domain_in_list(h.domain, _WIKI_DOMAINS)]

    # 4. 工商信息维度
    registry_hits = [h for h in all_hits if _domain_in_list(h.domain, _REGISTRY_DOMAINS)]

    # 5. 自媒体矩阵维度
    social_hits = [h for h in all_hits if _domain_in_list(h.domain, _SOCIAL_DOMAINS)]

    return {
        "available": True,
        "total_hits": len(all_hits),
        "dimensions": {
            "seo": {
                "brand_indexed": brand_indexed,
                "indexed_pages": len(seo_hits),
                "has_negative_serp": len(negative_hits) > 0,
                "negative_note": f"发现 {len(negative_hits)} 条疑似负面/争议搜索结果" if negative_hits else "",
                "evidence_urls": [h.url for h in seo_hits[:8]],
            },
            "b2b": {
                "registered_domains": matched_b2b_domains,
                "has_fact_conflict": False,
                "evidence_urls": b2b_urls[:8],
            },
            "wiki": {
                "has_wiki_entry": len(wiki_hits) > 0,
                "has_fact_conflict": False,
                "evidence_urls": [h.url for h in wiki_hits[:5]],
            },
            "registry": {
                "is_consistent": len(registry_hits) > 0,
                "mismatch_note": "" if registry_hits else "未在公开工商平台搜索到该企业主词条，建议核对工商公示信息",
                "evidence_urls": [h.url for h in registry_hits[:5]],
            },
            "social": {
                "active_channels": len({h.domain for h in social_hits}),
                "has_active_social": len(social_hits) > 0,
                "evidence_urls": [h.url for h in social_hits[:8]],
            },
        },
    }
