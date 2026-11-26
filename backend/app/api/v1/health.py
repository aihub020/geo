"""系统健康检查与公开启动配置接口（GET /api/v1/health）。"""

from typing import Any

from fastapi import APIRouter

from app.core.config import get_config_bundle
from app.core.errors import ApiResponse

router = APIRouter(tags=["system"])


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
