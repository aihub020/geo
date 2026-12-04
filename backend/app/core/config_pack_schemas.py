"""channels.yaml / industry_packs / ui / compliance 配置 Pydantic Schema 定义。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from app.core.config_settings_schemas import StrictSchema

# ==============================================================================
# 2. 通道配置模型 (config/channels.yaml)
# ==============================================================================


def _validate_env_var_reference(env_name: str | None) -> None:
    """拦截误把真实 sk- 密钥直接写进 YAML 的违规操作。"""
    if env_name is None:
        return
    lowered = env_name.strip().lower()
    if lowered.startswith(("sk-", "ak-", "bearer ")) or not env_name.replace("_", "").isalnum():
        raise ValueError(
            f"检测到疑似明文密钥或非法环境变量名 '{env_name}'；"
            "channels.yaml 中仅允许填写大写环境变量名称（如 DASHSCOPE_API_KEY）"
        )


class ModelTierItem(StrictSchema):
    provider: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    api_key_env: str = Field(min_length=1)
    temperature: float = Field(ge=0.0, le=2.0)

    @model_validator(mode="after")
    def validate_key_ref(self) -> "ModelTierItem":
        _validate_env_var_reference(self.api_key_env)
        return self


class TokenPricingConfig(StrictSchema):
    input: float = Field(ge=0.0)
    output: float = Field(ge=0.0)


class ChannelItemConfig(StrictSchema):
    channel_key: str = Field(min_length=1)
    name: str = Field(min_length=1)
    kind: Literal["api_proxy", "consumer_manual", "search_probe"]
    provider: str = Field(min_length=1)
    model_id: str = Field(min_length=1)
    api_key_env: str | None = None
    endpoint_url: str | None = None
    is_active: bool = True
    estimated_unit_cost_cny: float = Field(ge=0.0)
    pricing_per_1k_tokens_cny: TokenPricingConfig | None = None
    params: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_channel_security(self) -> "ChannelItemConfig":
        _validate_env_var_reference(self.api_key_env)
        if self.kind == "api_proxy" and not self.api_key_env:
            raise ValueError(f"API 代理通道 '{self.channel_key}' 必须声明 api_key_env")
        if self.kind == "api_proxy" and not self.endpoint_url:
            raise ValueError(f"API 代理通道 '{self.channel_key}' 必须声明 endpoint_url")
        return self


class ChannelsConfig(StrictSchema):
    model_tiers: dict[str, ModelTierItem]
    channels: list[ChannelItemConfig] = Field(min_length=1)

    @model_validator(mode="after")
    def ensure_unique_channel_keys(self) -> "ChannelsConfig":
        seen: set[str] = set()
        for ch in self.channels:
            if ch.channel_key in seen:
                raise ValueError(f"存在重复的通道标识 channel_key: {ch.channel_key}")
            seen.add(ch.channel_key)
        return self


# ==============================================================================
# 3. 主题设计令牌配置模型 (config/theme_tokens.yaml)
# ==============================================================================


class ThemeColorsConfig(StrictSchema):
    primary: str
    primary_hover: str
    success: str
    warning: str
    danger: str
    bg_layout: str
    bg_surface: str
    bg_sidebar: str
    bg_sidebar_active: str
    text_primary: str
    text_secondary: str
    text_muted: str
    text_on_dark: str
    border: str


class ThemeSpacingConfig(StrictSchema):
    xs_px: int = Field(ge=0)
    sm_px: int = Field(ge=0)
    md_px: int = Field(ge=0)
    lg_px: int = Field(ge=0)
    xl_px: int = Field(ge=0)


class ThemeRadiusConfig(StrictSchema):
    sm_px: int = Field(ge=0)
    md_px: int = Field(ge=0)
    lg_px: int = Field(ge=0)


class ThemeLayoutConfig(StrictSchema):
    sidebar_width_px: int = Field(ge=160, le=400)
    header_height_px: int = Field(ge=40, le=120)


class ThemeTokensConfig(StrictSchema):
    colors: ThemeColorsConfig
    spacing: ThemeSpacingConfig
    radius: ThemeRadiusConfig
    layout: ThemeLayoutConfig


# ==============================================================================
# 4. 行业包配置模型 (config/industry_packs/<pack_id>/pack.yaml)
# ==============================================================================


class CasAnchorItem(StrictSchema):
    code: str = Field(min_length=1)
    label: str = Field(min_length=1)


class EntityAnchorsConfig(StrictSchema):
    cas_numbers: list[CasAnchorItem] = Field(default_factory=list)
    grade_patterns: list[str] = Field(default_factory=list)
    standards: list[str] = Field(default_factory=list)
    major_origins: list[str] = Field(default_factory=list)


class SeedKeywordsConfig(StrictSchema):
    products: list[str] = Field(min_length=1)
    processes: list[str] = Field(default_factory=list)
    applications: list[str] = Field(min_length=1)


class NonlinearConversionRule(StrictSchema):
    unit_aliases: list[str] = Field(min_length=1)
    target_unit: str = Field(min_length=1)
    formula_fallback: str = Field(min_length=1)
    lookup_table: dict[str, float] = Field(default_factory=dict)


class KeyParameterItem(StrictSchema):
    name: str = Field(min_length=1)
    canonical_unit: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    nonlinear_rule: str | None = None
    tolerance: float = Field(gt=0.0, lt=1.0)


class IndustryUnitsConfig(StrictSchema):
    custom_definitions: list[str] = Field(default_factory=list)
    nonlinear_conversions: dict[str, NonlinearConversionRule] = Field(default_factory=dict)
    key_parameters: list[KeyParameterItem] = Field(min_length=1)

    @model_validator(mode="after")
    def check_nonlinear_rule_references(self) -> "IndustryUnitsConfig":
        seen_names: set[str] = set()
        for param in self.key_parameters:
            if param.name in seen_names:
                raise ValueError(f"行业包存在重复的参数名称: {param.name}")
            seen_names.add(param.name)
            if param.nonlinear_rule and param.nonlinear_rule not in self.nonlinear_conversions:
                raise ValueError(
                    f"参数 '{param.name}' 引用了未定义的非线性换算规则: {param.nonlinear_rule}"
                )
        return self


class PlatformEntry(StrictSchema):
    name: str = Field(min_length=1)
    domain: str = Field(min_length=1)
    priority: Literal["high", "medium", "low"]


class IndustryPlatformsConfig(StrictSchema):
    b2b: list[PlatformEntry] = Field(default_factory=list)
    media_and_associations: list[PlatformEntry] = Field(default_factory=list)
    wiki_and_registry: list[PlatformEntry] = Field(default_factory=list)


class QuestionTemplatesConfig(StrictSchema):
    selection: list[str] = Field(default_factory=list)
    comparison: list[str] = Field(default_factory=list)
    troubleshooting: list[str] = Field(default_factory=list)
    supplier: list[str] = Field(default_factory=list)
    pricing: list[str] = Field(default_factory=list)
    compliance: list[str] = Field(default_factory=list)


class SignalSourcesConfig(StrictSchema):
    openalex_queries: list[str] = Field(default_factory=list)
    policy_watch_keywords: list[str] = Field(default_factory=list)
    rsshub_routes: list[str] = Field(default_factory=list)
    suggest_seed_queries: list[str] = Field(default_factory=list)
    changedetection_tags: list[str] = Field(default_factory=list)


class BenchmarkEnterpriseConfig(StrictSchema):
    brand_name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    sample_competitors: list[str] = Field(default_factory=list)


class CompetitorDimensionConfig(StrictSchema):
    key: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=64)


class IndustryPackConfig(StrictSchema):
    pack_id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    description: str = Field(min_length=1)
    benchmark_enterprise: BenchmarkEnterpriseConfig | None = None
    entity_anchors: EntityAnchorsConfig
    seed_keywords: SeedKeywordsConfig
    units: IndustryUnitsConfig
    platforms: IndustryPlatformsConfig
    question_templates: QuestionTemplatesConfig
    signal_sources: SignalSourcesConfig
    default_competitor_dimensions: list[CompetitorDimensionConfig] = Field(default_factory=list)


