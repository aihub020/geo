"""changedetection.io 网页变更监控信号适配器（通过外部容器 HTTP API 调用）。"""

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


class ChangedetectionSignalProvider(SignalProvider):
    provider_key = "changedetection"
    display_name = "changedetection 页面变更"
    signal_type = "page_change"
    scope = "public"
    description = "读取外部 changedetection.io 服务监控的政策目录、标准委与行业协会页面变更。"

    def _resolve_base_url(self, bundle: AppConfigBundle) -> str:
        raw = bundle.env.changedetection_base_url or bundle.settings.signals.changedetection.base_url
        return raw.rstrip("/")

    def describe_config(self, bundle: AppConfigBundle) -> str:
        return f"外部容器 {self._resolve_base_url(bundle)}"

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
                message=f"离线演练模式已加载 {len(items)} 条页面变更信号",
                items=items,
            )

        base_url = self._resolve_base_url(context.bundle)
        cfg = context.bundle.settings.signals.changedetection
        timeout_s = context.bundle.settings.signals.http_timeout_s
        max_items = min(cfg.max_watches, context.bundle.settings.signals.max_items_per_provider)
        expected_tags = {t.strip().lower() for t in context.pack.signal_sources.changedetection_tags if t.strip()}

        headers: dict[str, str] = {}
        if context.bundle.env.changedetection_api_key:
            headers["x-api-key"] = context.bundle.env.changedetection_api_key

        try:
            with httpx.Client(timeout=timeout_s) as client:
                resp = client.get(f"{base_url}/api/v1/watch", headers=headers)
                resp.raise_for_status()
                watches_map: dict[str, Any] = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="degraded",
                message=(
                    f"外部 changedetection.io 服务（{base_url}）不可达或鉴权未配置，已优雅降级（{exc}）。"
                ),
            )

        watches_list: list[tuple[str, dict[str, Any]]] = [
            (str(uid), dict(info))
            for uid, info in watches_map.items()
            if isinstance(info, dict)
        ]
        watches_list.sort(key=lambda pair: float(pair[1].get("last_changed") or 0), reverse=True)

        collected: list[CollectedSignal] = []
        for uid, info in watches_list:
            last_changed = int(info.get("last_changed") or 0)
            if last_changed <= 0:
                continue

            raw_tags = info.get("tags") or info.get("tag") or []
            if isinstance(raw_tags, str):
                watch_tags = [t.strip().lower() for t in raw_tags.split(",") if t.strip()]
            elif isinstance(raw_tags, list):
                watch_tags = [str(t).strip().lower() for t in raw_tags if str(t).strip()]
            else:
                watch_tags = []

            if expected_tags and watch_tags and not (expected_tags & set(watch_tags)):
                continue

            watch_url = str(info.get("url") or "").strip() or None
            watch_title = str(info.get("title") or watch_url or f"监控页 {uid}").strip()
            summary = f"changedetection.io 检测到目标页面发生内容变更（监控 ID: {uid}）。"
            collected.append(
                CollectedSignal(
                    provider=self.provider_key,
                    signal_type=self.signal_type,
                    title=f"页面变更：{watch_title}",
                    url=watch_url,
                    published_at=str(last_changed),
                    summary=summary,
                    raw_payload={
                        "watch_uuid": uid,
                        "last_changed": last_changed,
                        "tags": watch_tags,
                        "summary": summary,
                        "source_name": "changedetection.io",
                        "fetch_mode": "live",
                    },
                    scope="public",
                )
            )
            if len(collected) >= max_items:
                break

        return ProviderFetchResult(
            provider=self.provider_key,
            display_name=self.display_name,
            signal_type=self.signal_type,
            scope="public",
            status="ok",
            message=f"changedetection.io 拉取到 {len(collected)} 条有效页面变更信号",
            items=collected,
        )
