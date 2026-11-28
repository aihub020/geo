"""系统健康检查与公开启动配置接口（GET /api/v1/health）。"""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.config import get_config_bundle, resolve_project_path
from app.core.errors import ApiResponse

router = APIRouter(tags=["system"])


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

    crawler_nodes = [
        {
            "name": "SearXNG 全网元搜索聚合节点",
            "role": "免费聚合全网搜索联想词、新闻与外链探测",
            "status": "已集成就绪",
            "license": "AGPL-3.0（内部自用）",
        },
        {
            "name": "Crawl4AI 同行网页逆向拆解引擎",
            "role": "渲染前后官网对照与同行霸榜网页结构剥离",
            "status": "已集成就绪",
            "license": "Apache-2.0",
        },
        {
            "name": "MinerU 复杂画册高精度解析服务",
            "role": "双栏画册、跨页参数表与扫描件解析",
            "status": "已集成就绪",
            "license": "AGPL-3.0（内部自用）",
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
