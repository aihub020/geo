"""公开搜索下拉联想词信号适配器（失败优雅降级，不报错）。"""

from __future__ import annotations

import json
import re

import httpx

from app.core.config import AppConfigBundle
from app.providers.signals.base import (
    CollectedSignal,
    ProviderFetchResult,
    SignalFetchContext,
    SignalProvider,
)

_BAIDU_SUG_RE = re.compile(r"s:\s*(\[.*?\])\s*\}?\s*\)\s*;?\s*$")


def _parse_suggest_response(text: str) -> list[str]:
    """兼容标准 OpenSearch JSON 数组与百度联想词 JSONP 返回格式。"""
    stripped = text.strip()
    if stripped.startswith("["):
        data = json.loads(stripped)
        if isinstance(data, list) and len(data) >= 2 and isinstance(data[1], list):
            return [str(x).strip() for x in data[1] if str(x).strip()]
    match = _BAIDU_SUG_RE.search(stripped)
    if match:
        items = json.loads(match.group(1))
        if isinstance(items, list):
            return [str(x).strip() for x in items if str(x).strip()]
    return []


class SuggestSignalProvider(SignalProvider):
    provider_key = "suggest"
    display_name = "公开搜索联想词"
    signal_type = "search_suggest"
    scope = "public"
    description = "围绕行业种子词探测公开搜索下拉长尾联想词（非官方接口，失败自动降级）。"

    def describe_config(self, bundle: AppConfigBundle) -> str:
        cfg = bundle.settings.signals.suggest
        return f"每次最多探测 {cfg.max_queries} 个种子词"

    def fetch(self, context: SignalFetchContext) -> ProviderFetchResult:
        cfg = context.bundle.settings.signals.suggest
        timeout_s = context.bundle.settings.signals.http_timeout_s
        seed_queries = (
            context.pack.signal_sources.suggest_seed_queries
            or context.pack.seed_keywords.products
        )[: cfg.max_queries]
        if not seed_queries:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="skipped",
                message="当前行业包未配置种子检索词，已跳过",
            )

        collected: list[CollectedSignal] = []
        errors: list[str] = []

        try:
            with httpx.Client(timeout=timeout_s) as client:
                for seed in seed_queries:
                    resp = client.get(cfg.endpoint_url, params={"wd": seed, "p": "3", "cb": "window.baidu.sug"})
                    resp.raise_for_status()
                    suggestions = _parse_suggest_response(resp.text)[: cfg.per_query_limit]
                    if not suggestions:
                        continue
                    top_text = "、".join(suggestions[:4])
                    request_url = str(resp.request.url)
                    summary = (
                        f"种子词「{seed}」在公开搜索联想接口实际返回 {len(suggestions)} 条联想词：{top_text}。"
                        "（联想词为接口原样返回，未代表搜索量或竞争度）"
                    )
                    collected.append(
                        CollectedSignal(
                            provider=self.provider_key,
                            signal_type=self.signal_type,
                            title=f"搜索联想词发现：{suggestions[0]}",
                            url=request_url,
                            published_at=None,
                            summary=summary,
                            raw_payload={
                                "seed_query": seed,
                                "suggestions": suggestions,
                                "summary": summary,
                                "source_name": "公开搜索联想接口原始返回",
                                "source_url": request_url,
                                "fetch_mode": "live",
                            },
                            scope="public",
                        )
                    )
        except (httpx.HTTPError, ValueError) as exc:
            errors.append(str(exc))

        if not collected and errors:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="degraded",
                message=f"公开搜索联想接口暂不可用，已优雅降级不阻断（{errors[0]}）",
            )

        return ProviderFetchResult(
            provider=self.provider_key,
            display_name=self.display_name,
            signal_type=self.signal_type,
            scope="public",
            status="ok",
            message=f"成功探测 {len(collected)} 组搜索下拉长尾词线索",
            items=collected,
        )
