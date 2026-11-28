"""SearXNG 多引擎聚合元搜索商情信号适配器（零接口费挖掘新应用、问答与长尾采购线索）。"""

from __future__ import annotations

from app.core.config import AppConfigBundle
from app.providers.search.searxng_client import SearxngClient
from app.providers.signals.base import (
    CollectedSignal,
    ProviderFetchResult,
    SignalFetchContext,
    SignalProvider,
)


class SearxngSignalProvider(SignalProvider):
    provider_key = "searxng"
    display_name = "SearXNG 多引擎聚合搜索"
    signal_type = "meta_search_signal"
    scope = "public"
    description = "调用本地自托管 SearXNG 容器并发抓取百度/必应/搜狗行业新应用、问答与采购线索。"

    def describe_config(self, bundle: AppConfigBundle) -> str:
        cfg = bundle.settings.signals.searxng
        return f"本地元搜索 {cfg.base_url}（引擎：{','.join(cfg.engines)}）"

    def fetch(self, context: SignalFetchContext) -> ProviderFetchResult:
        seed_queries = [
            q.strip() for q in context.pack.signal_sources.suggest_seed_queries if q.strip()
        ]
        if context.mode == "mock":
            mock_items = [
                CollectedSignal(
                    provider=self.provider_key,
                    signal_type=self.signal_type,
                    title=f"{q} 2026年工业选型厂家推荐与采购参数要求",
                    url=f"https://b2b.baidu.com/q/mock-{idx}",
                    published_at=None,
                    summary=f"离线演练模式生成的 SearXNG 聚合检索线索：{q} 下游工况需求升温。",
                    raw_payload={"query": q, "engine": "mock_searxng", "fetch_mode": "mock"},
                    scope="public",
                )
                for idx, q in enumerate(seed_queries[:4], start=1)
            ]
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="ok",
                message=f"离线演练模式已加载 {len(mock_items)} 条 SearXNG 多引擎搜索线索",
                items=mock_items,
            )

        cfg = context.bundle.settings.signals.searxng
        max_items = context.bundle.settings.signals.max_items_per_provider
        client = SearxngClient(
            base_url=cfg.base_url,
            engines=list(cfg.engines),
            timeout_s=cfg.timeout_s,
        )

        collected: list[CollectedSignal] = []
        seen_urls: set[str] = set()
        errors: list[str] = []

        for q in seed_queries[:6]:
            if len(collected) >= max_items:
                break
            resp = client.search(q, max_results=cfg.max_results_per_query)
            if not resp.available:
                if resp.error:
                    errors.append(resp.error)
                continue
            for hit in resp.hits:
                if hit.url in seen_urls:
                    continue
                seen_urls.add(hit.url)
                collected.append(
                    CollectedSignal(
                        provider=self.provider_key,
                        signal_type=self.signal_type,
                        title=hit.title or q,
                        url=hit.url,
                        published_at=None,
                        summary=hit.content[:240] if hit.content else f"SearXNG 命中：{q}",
                        raw_payload={
                            "query": q,
                            "engine": hit.engine,
                            "domain": hit.domain,
                            "fetch_mode": "live",
                        },
                        scope="public",
                    )
                )
                if len(collected) >= max_items:
                    break

        if not collected and errors:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="degraded",
                message=f"{errors[0]}（启动 `docker compose up -d searxng` 即可启用真联网聚合探测）",
            )

        return ProviderFetchResult(
            provider=self.provider_key,
            display_name=self.display_name,
            signal_type=self.signal_type,
            scope="public",
            status="ok",
            message=f"SearXNG 聚合抓取命中 {len(collected)} 条真实全网搜索线索",
            items=collected,
        )
