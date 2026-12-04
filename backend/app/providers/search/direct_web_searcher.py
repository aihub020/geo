"""免 Docker 原生 Python 多引擎公开搜索采集器（Bing 国内版 / 搜狗网页 / 搜狗微信 / 搜狗知乎 / 360搜索）。

设计原则：
1. 当本地 SearXNG 容器（18080 端口）未启动时，自动无缝兜底，确保不装 Docker 也能真实抓回全网 25+ 平台收录、同行与行业信号；
2. 仅访问公开搜索引擎结果页，严禁编写自动化登录或爬取 AI 对话网页的代码；
3. 完整兼容 SearchTransport 协议（支持单测注入 Mock，零外网强耦合）。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
import re
from typing import Any
from urllib.parse import quote_plus, urlparse

import httpx
from lxml import html as lxml_html

from app.providers.search.searxng_client import SearchHit, SearchResponse, SearchTransport, SearxngClient

_BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _extract_host(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _parse_bing_cn(query: str, timeout_s: float) -> list[SearchHit]:
    hits: list[SearchHit] = []
    url = f"https://cn.bing.com/search?q={quote_plus(query)}&ensearch=0"
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True, headers=_BROWSER_HEADERS, trust_env=False) as client:
            resp = client.get(url)
            if resp.status_code >= 400 or not resp.text:
                return hits
            tree = lxml_html.fromstring(resp.text)
            for li in tree.xpath("//li[contains(@class,'b_algo')]")[:12]:
                a_nodes = li.xpath(".//h2//a[@href]")
                if not a_nodes:
                    continue
                href = str(a_nodes[0].get("href") or "").strip()
                title = _clean(a_nodes[0].text_content())
                if not href.startswith("http") or not title:
                    continue
                snippet = _clean(" ".join(li.xpath(".//div[contains(@class,'b_caption')]//p//text()")))
                hits.append(
                    SearchHit(
                        title=title,
                        url=href,
                        content=snippet[:240],
                        engine="bing_cn",
                        domain=_extract_host(href),
                    )
                )
    except Exception:
        pass
    return hits


def _parse_so360(query: str, timeout_s: float) -> list[SearchHit]:
    hits: list[SearchHit] = []
    url = f"https://www.so.com/s?q={quote_plus(query)}"
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True, headers=_BROWSER_HEADERS, trust_env=False) as client:
            resp = client.get(url)
            if resp.status_code >= 400 or not resp.text:
                return hits
            tree = lxml_html.fromstring(resp.text)
            for li in tree.xpath("//li[contains(@class,'res-list')]")[:12]:
                a_nodes = li.xpath(".//h3//a[@href]")
                if not a_nodes:
                    continue
                a = a_nodes[0]
                href = str(a.get("data-mdurl") or a.get("href") or "").strip()
                title = _clean(a.text_content())
                if not href.startswith("http") or not title:
                    continue
                snippet = _clean(" ".join(li.xpath(".//p[contains(@class,'res-desc')]//text()")))
                cite_txt = _clean(" ".join(li.xpath(".//cite//text()")))
                dom = _extract_host(href)
                if "so.com" in dom and cite_txt:
                    m = re.search(r"([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", cite_txt)
                    if m:
                        dom = m.group(1).lower().lstrip("www.")
                hits.append(
                    SearchHit(
                        title=title,
                        url=href,
                        content=snippet[:240],
                        engine="so360",
                        domain=dom,
                    )
                )
    except Exception:
        pass
    return hits


def _parse_sogou_web(query: str, timeout_s: float) -> list[SearchHit]:
    hits: list[SearchHit] = []
    url = f"https://www.sogou.com/web?query={quote_plus(query)}"
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True, headers=_BROWSER_HEADERS, trust_env=False) as client:
            resp = client.get(url)
            if resp.status_code >= 400 or not resp.text:
                return hits
            tree = lxml_html.fromstring(resp.text)
            for div in tree.xpath("//div[contains(@class,'vrwrap') or contains(@class,'rb')]")[:10]:
                a_nodes = div.xpath(".//h3//a[@href]")
                if not a_nodes:
                    continue
                href = str(a_nodes[0].get("href") or "").strip()
                if href.startswith("/"):
                    href = f"https://www.sogou.com{href}"
                title = _clean(a_nodes[0].text_content())
                if not href.startswith("http") or not title:
                    continue
                snippet = _clean(" ".join(div.xpath(".//p//text()|.//div[contains(@class,'space-txt')]//text()")))
                cite = _clean(" ".join(div.xpath(".//div[contains(@class,'citeurl')]//text()|.//cite//text()")))
                dom = _extract_host(href)
                if "sogou.com" in dom and cite:
                    m = re.search(r"([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", cite)
                    if m:
                        dom = m.group(1).lower().removeprefix("www.")
                hits.append(
                    SearchHit(
                        title=title,
                        url=href,
                        content=snippet[:240],
                        engine="sogou_web",
                        domain=dom,
                    )
                )
    except Exception:
        pass
    return hits


def _parse_sogou_weixin(query: str, timeout_s: float) -> list[SearchHit]:
    hits: list[SearchHit] = []
    url = f"https://weixin.sogou.com/weixin?type=2&query={quote_plus(query)}"
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True, headers=_BROWSER_HEADERS, trust_env=False) as client:
            resp = client.get(url)
            if resp.status_code >= 400 or not resp.text:
                return hits
            tree = lxml_html.fromstring(resp.text)
            for li in tree.xpath("//ul[@class='news-list']/li")[:6]:
                a_nodes = li.xpath(".//h3//a[@href]")
                if not a_nodes:
                    continue
                href = str(a_nodes[0].get("href") or "").strip()
                if href.startswith("/"):
                    href = f"https://weixin.sogou.com{href}"
                title = _clean(a_nodes[0].text_content())
                snippet = _clean(" ".join(li.xpath(".//p[@class='txt-info']//text()")))
                if title and href.startswith("http"):
                    hits.append(
                        SearchHit(
                            title=title,
                            url=href,
                            content=snippet[:240],
                            engine="sogou_weixin",
                            domain="mp.weixin.qq.com",
                        )
                    )
    except Exception:
        pass
    return hits


def _parse_sogou_zhihu(query: str, timeout_s: float) -> list[SearchHit]:
    hits: list[SearchHit] = []
    url = f"https://zhihu.sogou.com/zhihu?query={quote_plus(query)}"
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True, headers=_BROWSER_HEADERS, trust_env=False) as client:
            resp = client.get(url)
            if resp.status_code >= 400 or not resp.text:
                return hits
            tree = lxml_html.fromstring(resp.text)
            for box in tree.xpath("//div[contains(@class,'box-result')]")[:6]:
                a_nodes = box.xpath(".//h4//a[@href]|.//h3//a[@href]")
                if not a_nodes:
                    continue
                href = str(a_nodes[0].get("href") or "").strip()
                if href.startswith("/"):
                    href = f"https://zhihu.sogou.com{href}"
                title = _clean(a_nodes[0].text_content())
                snippet = _clean(" ".join(box.xpath(".//p//text()")))
                if title and href.startswith("http"):
                    hits.append(
                        SearchHit(
                            title=title,
                            url=href,
                            content=snippet[:240],
                            engine="sogou_zhihu",
                            domain="zhihu.com",
                        )
                    )
    except Exception:
        pass
    return hits


class DirectWebSearcher:
    """免 Docker 原生多引擎公开搜索器（并发聚合 Bing 国内版 + 360 + 搜狗网页/微信/知乎）。"""

    def __init__(self, timeout_s: float = 7.0) -> None:
        self.timeout_s = float(timeout_s)

    def search(
        self,
        query: str,
        *,
        engines: list[str] | None = None,
        max_results: int = 20,
    ) -> SearchResponse:
        clean_q = _clean(query)
        if not clean_q:
            return SearchResponse(query="", available=True, hits=[])

        runners = [
            _parse_bing_cn,
            _parse_so360,
            _parse_sogou_web,
            _parse_sogou_weixin,
            _parse_sogou_zhihu,
        ]
        all_hits: list[SearchHit] = []
        seen_keys: set[str] = set()

        with ThreadPoolExecutor(max_workers=len(runners)) as pool:
            futs = [pool.submit(fn, clean_q, self.timeout_s) for fn in runners]
            for fut in as_completed(futs):
                try:
                    for h in fut.result() or []:
                        dedupe_key = f"{h.domain}:{h.title[:32]}"
                        if h.url not in seen_keys and dedupe_key not in seen_keys:
                            seen_keys.add(h.url)
                            seen_keys.add(dedupe_key)
                            all_hits.append(h)
                except Exception:
                    continue

        return SearchResponse(
            query=clean_q,
            available=bool(all_hits),
            hits=all_hits[: max(1, max_results)],
            error=None if all_hits else "原生公开搜索引擎未返回命中（可能触发网络限流或断网，诚实标记不可用）",
        )


class SmartSearchClient:
    """智能搜索路由器：优先本地 SearXNG 容器，未启动时自动无缝降级至免 Docker 原生多引擎搜索器。"""

    def __init__(
        self,
        searxng: SearxngClient | None = None,
        direct: DirectWebSearcher | None = None,
    ) -> None:
        self.searxng = searxng or SearxngClient()
        self.direct = direct or DirectWebSearcher()
        self._searxng_offline = False

    def search(
        self,
        query: str,
        *,
        engines: list[str] | None = None,
        max_results: int = 20,
    ) -> SearchResponse:
        if not self._searxng_offline:
            resp = self.searxng.search(query, engines=engines, max_results=max_results)
            if resp.available and resp.hits:
                return resp
            if not resp.available:
                self._searxng_offline = True
        return self.direct.search(query, engines=engines, max_results=max_results)
