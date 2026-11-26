"""OpenAlex 学术论文公开信号适配器（CC0 开放数据，零费用）。"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import AppConfigBundle
from app.providers.signals.base import (
    CollectedSignal,
    ProviderFetchResult,
    SignalFetchContext,
    SignalProvider,
    load_signal_fixtures,
)


def _reconstruct_abstract(inverted_index: dict[str, list[int]] | None, max_chars: int = 260) -> str:
    """将 OpenAlex 倒排索引摘要还原为可读文本片段。"""
    if not isinstance(inverted_index, dict) or not inverted_index:
        return ""
    positioned: list[tuple[int, str]] = []
    for word, positions in inverted_index.items():
        if not isinstance(positions, list):
            continue
        for pos in positions:
            if isinstance(pos, int):
                positioned.append((pos, str(word)))
    if not positioned:
        return ""
    positioned.sort(key=lambda pair: pair[0])
    text = " ".join(word for _, word in positioned)
    if len(text) > max_chars:
        return f"{text[:max_chars].rstrip()}..."
    return text


class OpenAlexSignalProvider(SignalProvider):
    provider_key = "openalex"
    display_name = "OpenAlex 前沿论文"
    signal_type = "paper"
    scope = "public"
    description = "通过 OpenAlex CC0 开放学术接口追踪行业新材料、新工艺与下游前沿应用论文。"

    def describe_config(self, bundle: AppConfigBundle) -> str:
        cfg = bundle.settings.signals.openalex
        return f"{cfg.base_url}（每词上限 {cfg.per_query_limit} 篇）"

    def fetch(self, context: SignalFetchContext) -> ProviderFetchResult:
        if context.mode == "mock":
            fixtures = load_signal_fixtures(context.bundle, context.industry_pack_id, self.provider_key)
            items = [
                CollectedSignal(
                    provider=self.provider_key,
                    signal_type=self.signal_type,
                    title=str(row.get("title", "")).strip(),
                    url=row.get("url"),
                    published_at=row.get("published_at"),
                    summary=str(row.get("summary", "")).strip(),
                    raw_payload={**row, "fetch_mode": "mock"},
                    scope="public",
                )
                for row in fixtures
                if str(row.get("title", "")).strip()
            ]
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="ok",
                message=f"离线演练模式已加载 {len(items)} 条 OpenAlex 论文信号",
                items=items,
            )

        queries = context.pack.signal_sources.openalex_queries
        if not queries:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="skipped",
                message="当前行业包未配置 openalex_queries，已跳过",
            )

        cfg = context.bundle.settings.signals.openalex
        timeout_s = context.bundle.settings.signals.http_timeout_s
        max_items = context.bundle.settings.signals.max_items_per_provider
        collected: list[CollectedSignal] = []
        errors: list[str] = []

        try:
            with httpx.Client(timeout=timeout_s) as client:
                for query in queries:
                    if len(collected) >= max_items:
                        break
                    resp = client.get(
                        cfg.base_url,
                        params={
                            "search": query,
                            "per-page": cfg.per_query_limit,
                            "sort": "publication_date:desc",
                            "mailto": cfg.mailto,
                        },
                    )
                    resp.raise_for_status()
                    payload: dict[str, Any] = resp.json()
                    for work in payload.get("results", []):
                        title = str(work.get("title") or "").strip()
                        if not title:
                            continue
                        url = work.get("doi") or work.get("id")
                        abstract = _reconstruct_abstract(work.get("abstract_inverted_index"))
                        cited = int(work.get("cited_by_count") or 0)
                        pub_date = work.get("publication_date")
                        summary = abstract or f"检索词「{query}」命中前沿论文（被引用 {cited} 次）。"
                        collected.append(
                            CollectedSignal(
                                provider=self.provider_key,
                                signal_type=self.signal_type,
                                title=title,
                                url=str(url) if url else None,
                                published_at=str(pub_date) if pub_date else None,
                                summary=summary,
                                raw_payload={
                                    "query": query,
                                    "openalex_id": work.get("id"),
                                    "doi": work.get("doi"),
                                    "cited_by_count": cited,
                                    "publication_date": pub_date,
                                    "summary": summary,
                                    "source_name": "OpenAlex (CC0)",
                                    "fetch_mode": "live",
                                },
                                scope="public",
                            )
                        )
                        if len(collected) >= max_items:
                            break
        except httpx.HTTPError as exc:
            errors.append(str(exc))

        if not collected and errors:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="degraded",
                message=f"OpenAlex 接口暂不可达，已优雅降级（{errors[0]}）",
            )

        return ProviderFetchResult(
            provider=self.provider_key,
            display_name=self.display_name,
            signal_type=self.signal_type,
            scope="public",
            status="ok",
            message=f"成功从 OpenAlex 拉取 {len(collected)} 条行业论文信号",
            items=collected,
        )
