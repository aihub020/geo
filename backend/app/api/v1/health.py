"""系统健康检查与公开启动配置接口（GET /api/v1/health）。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.config import get_config_bundle, resolve_project_path
from app.core.errors import ApiResponse

router = APIRouter(tags=["system"])


def _probe_http_service(url: str, timeout_s: float = 1.5) -> dict[str, Any]:
    """发起真实 HTTP 探活，如实返回 online / offline 状态。"""
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
            resp = client.get(url)
        is_ok = resp.status_code < 500
        return {
            "status": "online" if is_ok else "offline",
            "http_status": resp.status_code,
            "url": url,
        }
    except Exception as exc:
        return {
            "status": "offline",
            "error": str(exc)[:120],
            "url": url,
        }


def _probe_playwright_chromium() -> bool:
    """检查 Playwright Chromium 浏览器内核是否已就绪。"""
    if importlib.util.find_spec("playwright") is None:
        return False
    try:
        from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

        with sync_playwright() as p:
            exe = Path(p.chromium.executable_path)
            return exe.exists()
    except ImportError:
        return False
    except Exception:
        return False


def probe_crawler_engines() -> dict[str, Any]:
    """真实探测五大本地/容器采集与文档识别组件健康状态。"""
    bundle = get_config_bundle()
    crawl4ai_installed = importlib.util.find_spec("crawl4ai") is not None
    chromium_ready = _probe_playwright_chromium() if crawl4ai_installed else False
    trafilatura_ok = importlib.util.find_spec("trafilatura") is not None
    pdfplumber_ok = importlib.util.find_spec("pdfplumber") is not None
    rapidocr_ok = importlib.util.find_spec("rapidocr_onnxruntime") is not None

    searxng_probe = _probe_http_service(f"{bundle.settings.signals.searxng.base_url.rstrip('/')}/")
    changedetection_probe = _probe_http_service(f"{bundle.settings.signals.changedetection.base_url.rstrip('/')}/")
    rsshub_probe = _probe_http_service(f"{bundle.settings.signals.rsshub.base_url.rstrip('/')}/")

    return {
        "direct_web_searcher": {
            "status": "online",
            "mode": "内置免 Docker 原生多引擎公开搜索（必应/360/搜狗网页/微信/知乎）",
            "license": "内置开源组件",
        },
        "trafilatura": {
            "status": "online" if trafilatura_ok else "offline",
            "installed": trafilatura_ok,
            "license": "Apache-2.0",
        },
        "crawl4ai": {
            "status": "online" if (crawl4ai_installed and chromium_ready) else "offline",
            "installed": crawl4ai_installed,
            "chromium_ready": chromium_ready,
            "license": "Apache-2.0",
        },
        "document_parser": {
            "status": "online" if (pdfplumber_ok and rapidocr_ok) else "offline",
            "pdfplumber": pdfplumber_ok,
            "rapidocr_onnxruntime": rapidocr_ok,
            "license": "MIT / Apache-2.0",
        },
        "searxng": {**searxng_probe, "license": "AGPL-3.0"},
        "changedetection": {**changedetection_probe, "license": "Apache-2.0"},
        "rsshub": {**rsshub_probe, "license": "AGPL-3.0"},
    }


class BannedWordsUpdate(BaseModel):
    words: list[str] = Field(default_factory=list)


@router.get("/health", response_model=ApiResponse[dict[str, Any]])
def get_health() -> ApiResponse[dict[str, Any]]:
    """返回服务健康状态、已校验加载的行业包摘要、通道统计及前端主题令牌。"""
    bundle = get_config_bundle()
    packs_summary = [
        {
            "pack_id": pack.pack_id,
            "name": pack.name,
            "version": pack.version,
            "product_keyword_count": len(pack.seed_keywords.products),
            "application_count": len(pack.seed_keywords.applications),
            "parameter_count": len(pack.units.key_parameters),
        }
        for pack in bundle.industry_packs.values()
    ]

    active_channels = [ch for ch in bundle.channels.channels if ch.is_active]
    channels_by_kind: dict[str, int] = {}
    for ch in active_channels:
        channels_by_kind[ch.kind] = channels_by_kind.get(ch.kind, 0) + 1

    return ApiResponse(
        data={
            "status": "healthy",
            "app_name": bundle.settings.app.name,
            "version": bundle.settings.app.version,
            "environment": bundle.env.app_env,
            "default_industry_pack": bundle.settings.app.default_industry_pack,
            "loaded_industry_packs": packs_summary,
            "active_channels_count": len(active_channels),
            "active_channels_by_kind": channels_by_kind,
            "banned_words_count": len(bundle.banned_words),
            "sqlite_separated": True,
            "fact_config": bundle.settings.fact.model_dump(),
            "question_config": {
                "control_ratio_min": bundle.settings.design.control_ratio_min,
                "quadrant_thresholds": bundle.settings.quadrant.thresholds.model_dump(),
                "cluster_similarity_threshold": bundle.settings.question_mining.cluster_similarity_threshold,
                "max_template_expand_default": bundle.settings.question_mining.max_template_expand_default,
            },
            "theme_tokens": bundle.theme_tokens.model_dump(),
            "engines_health": probe_crawler_engines(),
        }
    )


@router.get("/system/admin-overview", response_model=ApiResponse[dict[str, Any]])
def get_admin_overview() -> ApiResponse[dict[str, Any]]:
    """获取超管控制塔所需的全局涉法禁用词库、平台偏好规则与抓取引擎状态摘要。"""
    bundle = get_config_bundle()
    platform_prefs_path = resolve_project_path("config/platform_preferences.yaml")
    platform_prefs: dict[str, Any] = {}
    if platform_prefs_path.exists():
        import yaml

        with platform_prefs_path.open("r", encoding="utf-8") as fh:
            loaded = yaml.safe_load(fh)
            if isinstance(loaded, dict):
                platform_prefs = loaded

    channels_list = [
        {
            "id": ch.channel_key,
            "name": ch.name,
            "kind": ch.kind,
            "provider": ch.provider,
            "model_id": ch.model_id,
            "is_active": ch.is_active,
        }
        for ch in bundle.channels.channels
    ]

    engines = probe_crawler_engines()
    crawler_nodes = [
        {
            "name": "SearXNG 全网元搜索聚合节点",
            "role": "免费聚合全网搜索联想词、新闻与外链探测",
            "status": engines["searxng"]["status"],
            "license": "AGPL-3.0（内部自用）",
        },
        {
            "name": "Crawl4AI 同行网页逆向拆解引擎",
            "role": "渲染前后官网对照与同行霸榜网页结构剥离",
            "status": engines["crawl4ai"]["status"],
            "license": "Apache-2.0",
        },
        {
            "name": "changedetection.io 同行网页改版监控",
            "role": "同行产品页与价格交期变动实时对比",
            "status": engines["changedetection"]["status"],
            "license": "Apache-2.0",
        },
        {
            "name": "RSSHub 行业资讯与专栏订阅",
            "role": "公开资讯与行业信号聚合",
            "status": engines["rsshub"]["status"],
            "license": "AGPL-3.0（内部自用）",
        },
        {
            "name": "文档与画册表格 OCR 识别引擎",
            "role": "pdfplumber + RapidOCR 解析画册表格与扫描件",
            "status": engines["document_parser"]["status"],
            "license": "MIT / Apache-2.0",
        },
    ]

    return ApiResponse(
        data={
            "banned_words": bundle.banned_words,
            "compliance_rules": bundle.compliance_rules.model_dump(),
            "platform_preferences": platform_prefs,
            "channels": channels_list,
            "crawler_nodes": crawler_nodes,
            "monthly_budget_default_cny": bundle.settings.budget.monthly_default_cny,
        }
    )


@router.put("/system/banned-words", response_model=ApiResponse[dict[str, Any]])
def update_banned_words(body: BannedWordsUpdate) -> ApiResponse[dict[str, Any]]:
    """在线维护全局涉法禁用词库并立即刷新进程内配置缓存。"""
    bundle = get_config_bundle()
    file_path = resolve_project_path(bundle.settings.paths.banned_words_file)
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in body.words:
        w = str(raw).strip()
        if w and w not in seen:
            seen.add(w)
            cleaned.append(w)

    header = "# 全局广告法绝对化禁用词与涉法红线词库（每行一个词，支持超管后台在线维护）\n"
    file_path.write_text(header + "\n".join(cleaned) + ("\n" if cleaned else ""), encoding="utf-8")
    get_config_bundle.cache_clear()
    refreshed = get_config_bundle()
    return ApiResponse(
        data={
            "banned_words": refreshed.banned_words,
            "count": len(refreshed.banned_words),
        }
    )


@router.get("/system/platforms", response_model=ApiResponse[dict[str, Any]])
def get_platforms_catalog() -> ApiResponse[dict[str, Any]]:
    """获取全网 5 大类 25+ 平台矩阵字典（支持系统后台增删改）。"""
    from app.services import full_diagnosis_service

    return ApiResponse(data=full_diagnosis_service.load_platforms_catalog())


@router.put("/system/platforms", response_model=ApiResponse[dict[str, Any]])
def update_platforms_catalog(body: dict[str, Any]) -> ApiResponse[dict[str, Any]]:
    """在线新增、编辑或删除自定义自媒体与行业垂直平台。"""
    from app.services import full_diagnosis_service

    updated = full_diagnosis_service.save_platforms_catalog(
        categories=list(body.get("categories") or []),
        platforms=list(body.get("platforms") or []),
    )
    return ApiResponse(data=updated)
