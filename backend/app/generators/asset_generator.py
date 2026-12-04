"""交付物资产编译引擎统一门面（已按职责拆分为 ≤ 500 行子模块）。

子模块职责划分：
- asset_plugins.py      : 4 类交付物插件、官网改造 5 件套、公共格式化工具
- asset_packs.py        : 一源四态发布包、国产平替矩阵、同行反超稿
- asset_contract_qa.py  : 统一结构化契约包装（geoflow.me 标准）、观察号隔离、4 维真实质检
- platform_compiler.py  : 分平台真格式编译引擎（在线大模型与离线模板统一走结构化契约与质检）
- article_rewriter.py   : 旧文章一键 4 步改写升级
- video_geo_studio.py   : 短视频三分栏实拍脚本生成器 + 5 维内容诊断与 3 步急救包
"""

from __future__ import annotations

from app.generators.article_rewriter import rewrite_legacy_article
from app.generators.asset_contract_qa import (
    compute_text_similarity,
    package_structured_asset,
    run_four_dim_quality_gate,
    sanitize_observer_content,
    select_relevant_facts_and_boundaries,
)
from app.generators.asset_packs import (
    generate_counter_attack_article,
    generate_import_replacement_matrix,
    generate_omni_channel_pack,
)
from app.generators.asset_plugins import (
    ArticleAssetGenerator,
    AssetGenerationContext,
    AssetGeneratorPlugin,
    MarketingPlanAssetGenerator,
    ProcessSopAssetGenerator,
    SiteFixPackAssetGenerator,
    build_site_fix_pack_bundle,
    generate_workspace_asset,
    list_supported_generators,
)
from app.generators.platform_compiler import (
    compile_platform_asset,
    get_workspace_platform_prompts,
    load_platform_recipes,
    save_workspace_platform_prompt,
)
from app.generators.video_geo_studio import (
    diagnose_short_video_geo,
    generate_video_three_column_script,
)

__all__ = [
    "AssetGenerationContext",
    "AssetGeneratorPlugin",
    "ArticleAssetGenerator",
    "SiteFixPackAssetGenerator",
    "MarketingPlanAssetGenerator",
    "ProcessSopAssetGenerator",
    "list_supported_generators",
    "generate_workspace_asset",
    "build_site_fix_pack_bundle",
    "generate_omni_channel_pack",
    "generate_import_replacement_matrix",
    "generate_counter_attack_article",
    "load_platform_recipes",
    "get_workspace_platform_prompts",
    "save_workspace_platform_prompt",
    "compile_platform_asset",
    "package_structured_asset",
    "run_four_dim_quality_gate",
    "sanitize_observer_content",
    "select_relevant_facts_and_boundaries",
    "compute_text_similarity",
    "rewrite_legacy_article",
    "generate_video_three_column_script",
    "diagnose_short_video_geo",
]
