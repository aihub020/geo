"""RSSHub 政策与公告信号适配器（AGPL-3.0 隔离：仅通过外部 HTTP/RSS 读取 XML）。"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import httpx

from app.core.config import AppConfigBundle
from app.providers.signals.base import (
    CollectedSignal,
    ProviderFetchResult,
    SignalFetchContext,
    SignalProvider,
    load_signal_fixtures,
)

_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _strip_html(text: str | None, max_chars: int = 240) -> str:
    if not text:
        return ""
    cleaned = _HTML_TAG_RE.sub(" ", text)
    cleaned = " ".join(cleaned.split())
    if len(cleaned) > max_chars:
        return f"{cleaned[:max_chars].rstrip()}..."
    return cleaned


def _parse_rss_or_atom(xml_text: str) -> list[dict[str, str]]:
    """使用 Python 标准库解析 RSS 2.0 与 Atom XML 订阅条目。"""
    root = ET.fromstring(xml_text)
    entries: list[dict[str, str]] = []

    # RSS 2.0: <rss><channel><item>...
    rss_items = root.findall("./channel/item")
    if rss_items:
        for item in rss_items:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            desc = _strip_html(item.findtext("description"))
            if title:
                entries.append(
                    {
                        "title": title,
                        "url": link,
                        "published_at": pub_date,
                        "summary": desc,
                    }
                )
        return entries

    # Atom: <feed xmlns="http://www.w3.org/2005/Atom"><entry>...
    atom_ns = "{http://www.w3.org/2005/Atom}"
    atom_entries = root.findall(f"./{atom_ns}entry") or root.findall("./entry")
    for entry in atom_entries:
        title = (entry.findtext(f"{atom_ns}title") or entry.findtext("title") or "").strip()
        link_el = entry.find(f"{atom_ns}link") or entry.find("link")
        link = ""
        if link_el is not None:
            link = (link_el.attrib.get("href") or link_el.text or "").strip()
        pub_date = (
            entry.findtext(f"{atom_ns}updated")
            or entry.findtext(f"{atom_ns}published")
            or entry.findtext("updated")
            or ""
        ).strip()
        summary = _strip_html(
            entry.findtext(f"{atom_ns}summary")
            or entry.findtext(f"{atom_ns}content")
            or entry.findtext("summary")
        )
        if title:
            entries.append(
                {
                    "title": title,
                    "url": link,
                    "published_at": pub_date,
                    "summary": summary,
                }
            )
    return entries


class RssHubSignalProvider(SignalProvider):
    provider_key = "rsshub"
    display_name = "RSSHub 政策与公告"
    signal_type = "policy_or_announcement"
    scope = "public"
    description = "调用独立外部 RSSHub 容器读取行业政策、标准与下游上市公司扩产公告（AGPL 严格隔离）。"

    def _resolve_base_url(self, bundle: AppConfigBundle) -> str:
        raw = bundle.env.rsshub_base_url or bundle.settings.signals.rsshub.base_url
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
                message=f"离线演练模式已加载 {len(items)} 条政策与扩产公告信号",
                items=items,
            )

        routes = context.pack.signal_sources.rsshub_routes
        if not routes:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="skipped",
                message="当前行业包未配置 rsshub_routes，已跳过",
            )

        base_url = self._resolve_base_url(context.bundle)
        cfg = context.bundle.settings.signals.rsshub
        timeout_s = context.bundle.settings.signals.http_timeout_s
        max_items = context.bundle.settings.signals.max_items_per_provider
        watch_keywords = [kw.strip() for kw in context.pack.signal_sources.policy_watch_keywords if kw.strip()]

        collected: list[CollectedSignal] = []
        route_errors: list[str] = []
        succeeded_routes = 0

        try:
            with httpx.Client(timeout=timeout_s) as client:
                for route in routes:
                    if len(collected) >= max_items:
                        break
                    normalized_route = route if route.startswith("/") else f"/{route}"
                    target_url = f"{base_url}{normalized_route}"
                    try:
                        resp = client.get(target_url)
                        resp.raise_for_status()
                        parsed_entries = _parse_rss_or_atom(resp.text)
                        succeeded_routes += 1
                    except (httpx.HTTPError, ET.ParseError) as exc:
                        route_errors.append(f"{normalized_route}: {exc}")
                        continue

                    for entry in parsed_entries[: cfg.per_route_limit]:
                        combined = f"{entry['title']} {entry['summary']}"
                        matched = [kw for kw in watch_keywords if kw in combined]
                        if watch_keywords and not matched:
                            continue
                        summary = entry["summary"] or f"来自外部 RSSHub 路由 {normalized_route} 的行业信号。"
                        collected.append(
                            CollectedSignal(
                                provider=self.provider_key,
                                signal_type=self.signal_type,
                                title=entry["title"],
                                url=entry["url"] or None,
                                published_at=entry["published_at"] or None,
                                summary=summary,
                                raw_payload={
                                    "route": normalized_route,
                                    "matched_keywords": matched,
                                    "summary": summary,
                                    "source_name": f"RSSHub ({normalized_route})",
                                    "fetch_mode": "live",
                                },
                                scope="public",
                            )
                        )
                        if len(collected) >= max_items:
                            break
        except httpx.HTTPError as exc:
            route_errors.append(str(exc))

        if succeeded_routes == 0 and route_errors:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="public",
                status="degraded",
                message=(
                    f"外部 RSSHub 容器（{base_url}）未连接或超时，已优雅降级（{route_errors[0]}）。"
                    "本地开发无需重建 Docker，可使用离线演练模式验证。"
                ),
            )

        return ProviderFetchResult(
            provider=self.provider_key,
            display_name=self.display_name,
            signal_type=self.signal_type,
            scope="public",
            status="ok",
            message=f"外部 RSSHub 路由命中 {len(collected)} 条行业相关信号（成功路由 {succeeded_routes}/{len(routes)}）",
            items=collected,
        )
