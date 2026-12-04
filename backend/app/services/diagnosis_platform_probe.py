"""第 2 步：全网 5 大类 25+ 平台字典读写与公开收录精准探测。"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx
import yaml

from app.core.config import get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.providers.search.direct_web_searcher import SmartSearchClient
from app.providers.search.searxng_client import SearchHit, SearchResponse, SearchTransport
from app.services import site_extractor_helpers
from app.services.diagnosis_site_quality import _clean_text

_PLATFORMS_CATALOG_PATH = "config/platforms_catalog.yaml"


def load_platforms_catalog() -> dict[str, Any]:
    """从 config/platforms_catalog.yaml 读取 5 大类 25+ 平台矩阵字典。"""
    path = resolve_project_path(_PLATFORMS_CATALOG_PATH)
    if not path.exists():
        return {"categories": [], "platforms": []}
    with path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh) or {}
    return {
        "categories": list(data.get("categories") or []),
        "platforms": list(data.get("platforms") or []),
    }


def save_platforms_catalog(categories: list[dict[str, Any]], platforms: list[dict[str, Any]]) -> dict[str, Any]:
    """支持后台配置中心在线增删改全网平台字典并持久化写回 YAML。"""
    path = resolve_project_path(_PLATFORMS_CATALOG_PATH)
    cleaned_platforms: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for p in platforms:
        key = str(p.get("key") or "").strip()
        name = str(p.get("name") or "").strip()
        if not key or not name or key in seen_keys:
            continue
        seen_keys.add(key)
        cleaned_platforms.append(
            {
                "key": key,
                "name": name,
                "category": str(p.get("category") or "media").strip(),
                "domain": str(p.get("domain") or "").strip().lower(),
                "cost_tag": str(p.get("cost_tag") or "🟢 免费自媒体/行业站").strip(),
                "ai_affinity": str(p.get("ai_affinity") or "综合搜索引擎与主流 AI").strip(),
                "login_wall": bool(p.get("login_wall", False)),
                "default_enabled": bool(p.get("default_enabled", True)),
                "advice": str(p.get("advice") or "保持官方口径与核心参数一致。").strip(),
            }
        )
    if not cleaned_platforms:
        raise AppError(ErrorCode.BAD_REQUEST, "平台字典不能为空，请至少保留 1 个平台")
    payload = {
        "categories": categories or load_platforms_catalog().get("categories", []),
        "platforms": cleaned_platforms,
    }
    with path.open("w", encoding="utf-8") as fh:
        yaml.safe_dump(payload, fh, allow_unicode=True, sort_keys=False)
    return payload


_NEGATIVE_KEYWORDS = ("投诉", "骗局", "造假", "避坑", "不合格", "拉黑", "维权", "黑心")


def _probe_single_platform_searxng(query: str, max_results: int = 5) -> tuple[bool, list[SearchHit], str | None]:
    """通过本地 SearXNG 对单个平台执行独立精准检索（屏蔽系统代理）。"""
    bundle = get_config_bundle()
    base = bundle.settings.signals.searxng.base_url.rstrip("/")
    try:
        with httpx.Client(timeout=4.5, trust_env=False) as client:
            resp = client.get(f"{base}/search", params={"q": query, "format": "json"})
        if resp.status_code != 200:
            return False, [], f"SearXNG HTTP {resp.status_code}"
        hits: list[SearchHit] = []
        for item in (resp.json().get("results") or [])[:max_results]:
            u = str(item.get("url") or "").strip()
            if not u:
                continue
            dom = urlparse(u).netloc.lower().removeprefix("www.")
            hits.append(
                SearchHit(
                    title=_clean_text(str(item.get("title") or "")),
                    url=u,
                    content=_clean_text(str(item.get("content") or "")),
                    domain=dom,
                    engine=str(item.get("engine") or "searxng"),
                )
            )
        return True, hits, None
    except Exception as exc:
        return False, [], str(exc)[:100]


def probe_all_platforms_real(
    *,
    company_name: str,
    aliases: list[str] | None = None,
    core_products: list[str] | None = None,
    official_url: str = "",
    website_crawl: dict[str, Any] | None = None,
    enabled_platform_keys: list[str] | None = None,
    search_client: SearchTransport | None = None,
) -> dict[str, Any]:
    """第 2 步：全网 25+ 平台按独立域名精准探测（严禁多平台词混拼，附带可点击搜索引擎核验链接）。"""
    import concurrent.futures
    from urllib.parse import quote_plus

    catalog = load_platforms_catalog()
    all_platforms = catalog["platforms"]
    if enabled_platform_keys:
        key_set = set(enabled_platform_keys)
        target_platforms = [p for p in all_platforms if p["key"] in key_set]
    else:
        target_platforms = [p for p in all_platforms if p.get("default_enabled", True)]

    brand_terms = [t.strip() for t in [company_name, *(aliases or [])] if t and len(t.strip()) >= 2]
    primary_brand = brand_terms[0] if brand_terms else company_name
    all_hits: list[SearchHit] = []
    seen_urls: set[str] = set()
    search_available = False
    search_error: str | None = None

    # 为每个非官网/非AI平台构建独立精准查询语法
    platform_queries: dict[str, str] = {}
    for p in target_platforms:
        pkey = p["key"]
        pcat = p["category"]
        pdom = str(p.get("domain") or "").lower()
        if pkey == "official_website" or pcat == "ai":
            continue
        if pdom and pcat != "search":
            platform_queries[pkey] = f'"{primary_brand}" site:{pdom}'
        else:
            platform_queries[pkey] = f'"{primary_brand}"'

    per_platform_hits: dict[str, list[SearchHit]] = {}
    if search_client is not None:
        # 并发执行注入的 search_client（SmartSearchClient / DirectWebSearcher / 单测 Mock），大幅缩短 25+ 平台探测耗时
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futs = {pool.submit(search_client.search, q, max_results=6): pkey for pkey, q in platform_queries.items()}
            for fut, pkey in [(f, pk) for f, pk in futs.items()]:
                try:
                    resp = fut.result()
                except Exception as exc:
                    if not search_error:
                        search_error = str(exc)[:100]
                    continue
                if resp.available:
                    search_available = True
                    per_platform_hits[pkey] = list(resp.hits or [])
                    for h in resp.hits or []:
                        if h.url and h.url not in seen_urls:
                            seen_urls.add(h.url)
                            all_hits.append(h)
                elif resp.error and not search_error:
                    search_error = resp.error
    else:
        # 并发请求本地 SearXNG 逐平台独立语法查询
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            futs = {pool.submit(_probe_single_platform_searxng, q, 5): pkey for pkey, q in platform_queries.items()}
            for fut, pkey in [(f, pk) for f, pk in futs.items()]:
                ok, hits, err = fut.result()
                if ok:
                    search_available = True
                    per_platform_hits[pkey] = hits
                    for h in hits:
                        if h.url and h.url not in seen_urls:
                            seen_urls.add(h.url)
                            all_hits.append(h)
                elif err and not search_error:
                    search_error = err

    platform_results: list[dict[str, Any]] = []
    for p in target_platforms:
        pkey = p["key"]
        pcat = p["category"]
        pdom = str(p.get("domain") or "").lower()
        login_wall = bool(p.get("login_wall", False))

        if pkey == "official_website":
            reachable = bool((website_crawl or {}).get("reachable"))
            wb_score = ((website_crawl or {}).get("whitebox_audit") or {}).get("total_score")
            score = float(wb_score) if wb_score is not None else (None if reachable else 0.0)
            platform_results.append(
                {
                    "key": pkey,
                    "name": p["name"],
                    "category": pcat,
                    "domain": urlparse(official_url).netloc if official_url else "",
                    "detected": reachable,
                    "hit_count": int((website_crawl or {}).get("crawled_page_count") or 0),
                    "score": score,
                    "status_label": "已覆盖" if reachable else "官网未连通或未填写",
                    "needs_plugin_capture": False,
                    "has_negative": False,
                    "top_hits": (
                        [{"title": pg["title"] or pg["label"], "url": pg["url"]} for pg in ((website_crawl or {}).get("crawled_pages") or [])[:3]]
                        if reachable
                        else []
                    ),
                    "search_query": official_url or primary_brand,
                    "verify_search_url": official_url or f"https://www.bing.com/search?q={quote_plus(primary_brand)}",
                    "cost_tag": p.get("cost_tag", ""),
                    "ai_affinity": p.get("ai_affinity", ""),
                    "diag_card": {
                        "fact": (
                            f"已深度扫描官网 {(website_crawl or {}).get('crawled_page_count', 0)} 个核心内页，提取产品 {len((website_crawl or {}).get('products') or [])} 项、参数表 {len((website_crawl or {}).get('spec_rows') or [])} 行，检出原站硬伤 {len((website_crawl or {}).get('content_defects') or [])} 处。"
                            if reachable
                            else "尚未连通企业官网，AI 缺少最权威的官方溯源首页。"
                        ),
                        "impact": "官网是所有大模型交叉核验企业真伪的底盘，若参数全为图片或存在违禁词/错字，会直接导致 AI 漏推或误判。",
                        "prescription": "前往「08 基建整改与台账」生成并复制官网整改代码包。",
                        "action_target": "execution",
                    },
                }
            )
            continue

        if pcat == "ai":
            platform_results.append(
                {
                    "key": pkey,
                    "name": p["name"],
                    "category": pcat,
                    "domain": pdom,
                    "detected": False,
                    "hit_count": 0,
                    "score": None,
                    "status_label": "待浏览器助手或实测采集",
                    "needs_plugin_capture": True,
                    "has_negative": False,
                    "top_hits": [],
                    "search_query": primary_brand,
                    "verify_search_url": "",
                    "cost_tag": p.get("cost_tag", ""),
                    "ai_affinity": p.get("ai_affinity", ""),
                    "diag_card": {
                        "fact": f"「{p['name']}」为对话式 AI 平台，需用浏览器采集助手一键回传真实问答截图，或由您确认后发起联网实测。",
                        "impact": f"不摸底「{p['name']}」就不知道买家提问时它究竟推荐了我方还是同行。",
                        "prescription": p.get("advice", ""),
                        "action_target": "monitor",
                    },
                }
            )
            continue

        q_str = platform_queries.get(pkey, primary_brand)
        verify_url = f"https://www.bing.com/search?q={quote_plus(q_str)}"
        raw_p_hits = per_platform_hits.get(pkey, [])
        matched = [
            h
            for h in raw_p_hits
            if site_extractor_helpers.is_platform_hit_relevant(
                h.title,
                h.content,
                h.domain,
                platform_category=pcat,
                platform_domain=pdom,
                company_name=company_name,
                brand_terms=brand_terms,
                core_products=core_products,
            )
        ]

        has_neg = any(any(nk in f"{h.title} {h.content}" for nk in _NEGATIVE_KEYWORDS) for h in matched)
        detected = len(matched) > 0
        snapshot_urls = [h.url for h in matched[:5] if h.url]
        if detected:
            probe_status = "detected_with_risk" if has_neg else "detected"
            score = 60.0 if has_neg else min(100.0, 70.0 + len(matched) * 8.0)
            status_label = "检出疑似负面/错漏" if has_neg else "已覆盖"
        elif login_wall:
            # 微信/抖音/小红书/1688 等有登录墙或反爬拦截时，诚实返回 login_wall_unmeasured，严禁判 0 分
            probe_status = "login_wall_unmeasured"
            score = None
            status_label = "存在登录墙/反爬拦截（待人工或插件补充）"
        elif not search_available:
            probe_status = "search_offline_unmeasured"
            score = None
            status_label = "元搜索引擎离线（待启动 SearXNG 或用浏览器助手补抓）"
        else:
            probe_status = "not_found"
            score = 0.0
            status_label = "暂未检出公开内容（空白待布局）"

        platform_results.append(
            {
                "key": pkey,
                "name": p["name"],
                "category": pcat,
                "domain": pdom,
                "detected": detected,
                "probe_status": probe_status,
                "hit_count": len(matched),
                "score": score,
                "status_label": status_label,
                "needs_plugin_capture": login_wall and not detected,
                "has_negative": has_neg,
                "snapshot_urls": snapshot_urls,
                "top_hits": [{"title": h.title, "url": h.url, "snippet": h.content[:120]} for h in matched[:5]],
                "search_query": q_str,
                "verify_search_url": verify_url,
                "cost_tag": p.get("cost_tag", ""),
                "ai_affinity": p.get("ai_affinity", ""),
                "diag_card": {
                    "fact": (
                        f"在「{p['name']}」检出 {len(matched)} 条公开内容，首条：{matched[0].title[:40]}"
                        if detected
                        else (
                            f"「{p['name']}」存在登录墙/反爬限制，未测得公开结果（login_wall_unmeasured，不判 0 分），请使用浏览器助手补充。"
                            if login_wall
                            else f"在「{p['name']}」暂未检出贵司公开内容（空白阵地）。"
                        )
                    ),
                    "impact": (
                        f"「{p['name']}」是 {p.get('ai_affinity', 'AI')} 的重要参考源，需补充人工或插件核验以确认真实覆盖。"
                        if login_wall and not detected
                        else (
                            f"「{p['name']}」是 {p.get('ai_affinity', 'AI')} 的重要参考源，空白会导致采购商在该生态搜不到贵司。"
                            if not detected
                            else ("存在疑似负面/错漏信息，需优先澄清排雷。" if has_neg else "已具备基础覆盖，持续补充参数对比与案例可稳固推荐位。")
                        )
                    ),
                    "prescription": p.get("advice", ""),
                    "action_target": "content" if not detected else "audit",
                },
            }
        )

    login_wall_unmeasured_count = sum(
        1 for r in platform_results if r.get("probe_status") == "login_wall_unmeasured"
    )
    return {
        "search_available": search_available,
        "search_error": search_error,
        "total_probed": len(platform_results),
        "covered_count": sum(1 for r in platform_results if r["detected"]),
        "login_wall_unmeasured_count": login_wall_unmeasured_count,
        # 仅统计公开可检索且确认空白的平台，严禁把未实测或登录墙平台算作空白 0 分
        "blank_count": (
            0
            if not search_available
            else sum(1 for r in platform_results if r.get("probe_status") == "not_found")
        ),
        "blank_count_note": (
            ""
            if search_available
            else "本轮公开检索服务未启动，各平台未被实际探测，覆盖/空白数量不计入统计"
        ),
        "platforms": platform_results,
        "raw_hits": all_hits,
    }
