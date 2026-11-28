"""全局零硬编码配置与行业包强校验加载器（Pydantic v2）。

职责：
1. 加载并校验 .env 环境变量、config/settings.yaml、config/channels.yaml、config/theme_tokens.yaml；
2. 自动扫描并强校验 config/industry_packs/<pack_id>/pack.yaml（含硅藻土行业包）；
3. 校验 SQLite 业务库与 Huey 队列库物理分离约束、权重和为 1.0 约束及禁止明文 API Key 红线。
"""

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

def _detect_repo_root() -> Path:
    """动态定位项目根目录（兼容宿主机 backend/app 与 Docker 容器 /app/app 两种目录层级）。"""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "config" / "settings.yaml").exists():
            return parent
    for parent in here.parents:
        if (parent / "alembic.ini").exists():
            return parent
    return here.parents[3]


REPO_ROOT = _detect_repo_root()


def resolve_project_path(raw_path: str | Path, base_root: Path = REPO_ROOT) -> Path:
    """将相对路径稳健解析为绝对路径（兼容仓库根目录、backend 目录与 Docker 容器内运行）。"""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    cwd_path = (Path.cwd() / candidate).resolve()
    if cwd_path.exists():
        return cwd_path
    return (base_root / candidate).resolve()


def load_yaml_dict(file_path: Path) -> dict[str, Any]:
    """安全读取 YAML 文件并确保顶层为字典。"""
    if not file_path.exists():
        raise FileNotFoundError(f"配置文件不存在: {file_path}")
    with file_path.open("r", encoding="utf-8") as fh:
        content = yaml.safe_load(fh)
    if not isinstance(content, dict):
        raise ValueError(f"配置文件顶层必须为键值映射对象: {file_path}")
    return content


class StrictSchema(BaseModel):
    """禁止未知多余字段的严格配置基类，防止拼写错误静默失效。"""

    model_config = ConfigDict(extra="forbid")


# ==============================================================================
# 1. 核心系统配置模型 (config/settings.yaml)
# ==============================================================================


class AppMetaConfig(StrictSchema):
    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    api_prefix: str = Field(pattern=r"^/.*")
    default_industry_pack: str = Field(min_length=1)


class SamplingConfig(StrictSchema):
    repeats_default: int = Field(ge=1, le=100)
    alpha: float = Field(gt=0.0, lt=0.5)
    power: float = Field(gt=0.0, lt=1.0)
    bootstrap_iters: int = Field(ge=100, le=50000)
    min_answer_chars: int = Field(ge=1, le=500)
    refusal_keywords: list[str] = Field(min_length=1)


class VisibilityConfig(StrictSchema):
    position_decay: float = Field(gt=0.0, le=1.0)


class DesignConfig(StrictSchema):
    control_ratio_min: float = Field(gt=0.0, le=1.0)


class CalibrationConfig(StrictSchema):
    questions_per_round: int = Field(ge=1, le=200)
    api_mention_threshold: float = Field(gt=0.0, le=1.0)


class ChannelHealthConfig(StrictSchema):
    health_drop_threshold: float = Field(gt=0.0, lt=1.0)


class BudgetConfig(StrictSchema):
    monthly_default_cny: float = Field(gt=0.0)


class JudgeConfig(StrictSchema):
    numeric_tolerance: float = Field(gt=0.0, lt=1.0)
    entity_fuzzy_threshold: int = Field(ge=50, le=100)


class OpportunityWeightsConfig(StrictSchema):
    demand: float = Field(ge=0.0, le=1.0)
    growth: float = Field(ge=0.0, le=1.0)
    low_comp: float = Field(ge=0.0, le=1.0)
    v_gap: float = Field(ge=0.0, le=1.0)
    match: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def check_weights_sum_to_one(self) -> "OpportunityWeightsConfig":
        total = self.demand + self.growth + self.low_comp + self.v_gap + self.match
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"蓝海机会评分各项权重之和必须等于 1.0，当前为 {total:.4f}")
        return self


class OpportunityConfig(StrictSchema):
    weights: OpportunityWeightsConfig
    min_evidence_types: int = Field(ge=1, le=10)


class TrendConfig(StrictSchema):
    window_weeks: int = Field(ge=2, le=52)
    min_docs: int = Field(ge=1)
    cluster_similarity_threshold: float = Field(gt=0.0, lt=1.0)
    top_keywords_per_topic: int = Field(ge=2, le=20)
    max_topics: int = Field(ge=1, le=100)


class QuadrantThresholdsConfig(StrictSchema):
    visibility_mid: float = Field(gt=0.0, lt=1.0)
    demand_mid: float = Field(gt=0.0, lt=1.0)
    hhi_mid: float = Field(gt=0.0, lt=1.0)
    avg_brands_blue_ocean_max: float = Field(gt=0.0, le=20.0)


class QuadrantConfig(StrictSchema):
    thresholds: QuadrantThresholdsConfig


class SourceDemandScoresConfig(StrictSchema):
    inquiry: float = Field(ge=0.0, le=1.0)
    sales_form: float = Field(ge=0.0, le=1.0)
    tender: float = Field(ge=0.0, le=1.0)
    ai_followup: float = Field(ge=0.0, le=1.0)
    qa: float = Field(ge=0.0, le=1.0)
    suggest: float = Field(ge=0.0, le=1.0)
    competitor: float = Field(ge=0.0, le=1.0)
    llm_expand: float = Field(ge=0.0, le=1.0)


class QuestionMiningConfig(StrictSchema):
    cluster_similarity_threshold: float = Field(gt=0.0, le=1.0)
    max_template_expand_default: int = Field(ge=1, le=500)
    min_question_chars: int = Field(ge=2, le=50)
    source_demand_scores: SourceDemandScoresConfig


class RetestConfig(StrictSchema):
    interval_days: int = Field(ge=1, le=365)


class DirectoryIndexPlatformConfig(StrictSchema):
    key: str = Field(min_length=1)
    name: str = Field(min_length=1)
    url: str = Field(min_length=1)


class DirectoryConfig(StrictSchema):
    min_facts_for_index: int = Field(ge=1)
    base_url: str = Field(min_length=1)
    output_dir: str = Field(min_length=1)
    index_platforms: list[DirectoryIndexPlatformConfig] = Field(min_length=1)


class CrawlConfig(StrictSchema):
    max_pages: int = Field(ge=1, le=1000)
    timeout_s: int = Field(ge=1, le=120)
    enable_crawl4ai: bool = True
    crawl4ai_timeout_s: int = Field(default=25, ge=5, le=120)


class FactConfig(StrictSchema):
    cert_expiry_warn_days: int = Field(ge=1, le=365)
    max_upload_size_mb: int = Field(ge=1, le=500)
    allowed_extensions: list[str] = Field(min_length=1)
    pdf_parser_priority: list[str] = Field(default_factory=lambda: ["mineru", "docling"])
    mineru_backend: str = Field(default="pipeline")
    mineru_api_url: str = Field(default="")
    allowed_categories: list[str] = Field(min_length=1)


class ReportConfig(StrictSchema):
    font_path: str = Field(min_length=1)


class UiRefConfig(StrictSchema):
    theme_tokens: str = Field(min_length=1)


class ConfigPaths(StrictSchema):
    channels_config: str = Field(min_length=1)
    industry_packs_dir: str = Field(min_length=1)
    banned_words_file: str = Field(min_length=1)
    compliance_rules_config: str = Field(min_length=1)
    url_normalize_config: str = Field(min_length=1)
    ai_bot_ua_config: str = Field(min_length=1)
    audit_rules_config: str = Field(min_length=1)
    uploads_dir: str = Field(min_length=1)
    exports_dir: str = Field(min_length=1)
    assets_dir: str = Field(min_length=1)
    screenshots_dir: str = Field(min_length=1)


class ComplianceRulesConfig(StrictSchema):
    unconfirmed_markers: list[str] = Field(min_length=1)
    template_placeholder_markers: list[str] = Field(min_length=1)
    fake_review_phrases: list[str] = Field(min_length=1)
    aigc_disclosure_text: str = Field(min_length=1)
    self_media_interest_disclosure: str = Field(min_length=1)
    machine_structured_formats: list[str] = Field(min_length=1)


class OpenAlexSignalConfig(StrictSchema):
    base_url: str = Field(min_length=1)
    mailto: str = Field(min_length=1)
    per_query_limit: int = Field(ge=1, le=50)


class RssHubSignalConfig(StrictSchema):
    base_url: str = Field(min_length=1)
    per_route_limit: int = Field(ge=1, le=50)


class SearxngSignalConfig(StrictSchema):
    base_url: str = Field(default="http://127.0.0.1:18080", min_length=1)
    engines: list[str] = Field(default_factory=lambda: ["baidu", "bing", "sogou"])
    max_results_per_query: int = Field(default=10, ge=1, le=50)
    timeout_s: int = Field(default=12, ge=2, le=60)


class ChangedetectionSignalConfig(StrictSchema):
    base_url: str = Field(min_length=1)
    max_watches: int = Field(ge=1, le=200)


class SuggestSignalConfig(StrictSchema):
    endpoint_url: str = Field(min_length=1)
    max_queries: int = Field(ge=1, le=30)
    per_query_limit: int = Field(ge=1, le=20)


class CompetitorSpikeConfig(StrictSchema):
    min_valid_samples: int = Field(ge=1, le=100)
    min_delta_mention_rate: float = Field(gt=0.0, le=1.0)
    high_delta_mention_rate: float = Field(gt=0.0, le=1.0)
    min_relative_growth: float = Field(ge=0.0, le=10.0)


class SignalsConfig(StrictSchema):
    http_timeout_s: int = Field(ge=1, le=120)
    max_items_per_provider: int = Field(ge=1, le=200)
    fixture_path: str = Field(min_length=1)
    openalex: OpenAlexSignalConfig
    rsshub: RssHubSignalConfig
    searxng: SearxngSignalConfig = Field(default_factory=SearxngSignalConfig)
    changedetection: ChangedetectionSignalConfig
    suggest: SuggestSignalConfig
    competitor_spike: CompetitorSpikeConfig


class ActionTypeOptionConfig(StrictSchema):
    key: str = Field(min_length=1)
    label: str = Field(min_length=1)
    default_layer: str = Field(min_length=1)


class ActionPlatformOptionConfig(StrictSchema):
    name: str = Field(min_length=1)
    domain: str = ""
    category: str = Field(min_length=1)


class ActionLedgerConfig(StrictSchema):
    action_types: list[ActionTypeOptionConfig] = Field(min_length=1)
    default_platforms: list[ActionPlatformOptionConfig] = Field(default_factory=list)


class SettingsConfig(StrictSchema):
    app: AppMetaConfig
    sampling: SamplingConfig
    visibility: VisibilityConfig
    design: DesignConfig
    calibration: CalibrationConfig
    channel: ChannelHealthConfig
    budget: BudgetConfig
    judge: JudgeConfig
    opportunity: OpportunityConfig
    trend: TrendConfig
    quadrant: QuadrantConfig
    question_mining: QuestionMiningConfig
    retest: RetestConfig
    directory: DirectoryConfig
    crawl: CrawlConfig
    fact: FactConfig
    report: ReportConfig
    ui: UiRefConfig
    paths: ConfigPaths
    signals: SignalsConfig
    action_ledger: ActionLedgerConfig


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


# ==============================================================================
# 5. 环境变量与全局配置聚合包
# ==============================================================================


class EnvSettings(BaseSettings):
    """从环境变量或 .env 加载运行期环境参数。"""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    config_dir: str = "./config"
    database_url: str = "sqlite:///./data/geo.db"
    huey_db_path: str = "./data/huey.db"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    rsshub_base_url: str | None = None
    changedetection_base_url: str | None = None
    changedetection_api_key: str | None = None

    @model_validator(mode="after")
    def ensure_sqlite_db_separation(self) -> "EnvSettings":
        """强制校验 SQLite 模式下业务库与 Huey 队列库不能指向同一文件（PITFALLS #3）。"""
        if self.database_url.startswith("sqlite:///"):
            sqlite_path = self.database_url.replace("sqlite:///", "", 1)
            biz_file = Path(sqlite_path).name
            huey_file = Path(self.huey_db_path).name
            if biz_file == huey_file:
                raise ValueError(
                    f"SQLite 业务库 ({biz_file}) 与 Huey 队列库 ({huey_file}) 严禁共用同一文件"
                )
        return self


class AIBotEntry(StrictSchema):
    name: str = Field(min_length=1)
    vendor: str = Field(min_length=1)
    ua_substrings: list[str] = Field(min_length=1)


class AIBotUserAgentsConfig(StrictSchema):
    domestic_ai_and_search_bots: list[AIBotEntry] = Field(default_factory=list)
    global_ai_bots: list[AIBotEntry] = Field(default_factory=list)


class AuditThresholdsConfig(StrictSchema):
    first_response_sla_mins: int = Field(ge=1, le=1440)
    min_followup_target: int = Field(ge=1, le=20)
    max_crawl_sample_pages: int = Field(ge=1, le=50)
    min_visible_text_chars: int = Field(ge=10, le=5000)
    min_social_monthly_posts: int = Field(ge=1, le=100)
    min_seo_indexed_pages: int = Field(ge=1, le=1000)


class InquiryMaskingConfig(StrictSchema):
    phone_placeholder: str = Field(min_length=1)
    email_placeholder: str = Field(min_length=1)
    person_placeholder: str = Field(min_length=1)
    company_placeholder: str = Field(min_length=1)
    social_placeholder: str = Field(min_length=1)


class AuditRuleItem(StrictSchema):
    code: str = Field(min_length=1)
    dimension: Literal["website", "seo", "b2b", "wiki", "registry", "social", "process"]
    severity: Literal["critical", "high", "medium", "low"]
    title: str = Field(min_length=1)
    business_impact: str = Field(min_length=1)
    deduction: int = Field(ge=0, le=100)
    recommendation: str = Field(min_length=1)


class AuditRulesConfig(StrictSchema):
    thresholds: AuditThresholdsConfig
    masking: InquiryMaskingConfig
    rules: list[AuditRuleItem] = Field(min_length=1)

    @model_validator(mode="after")
    def ensure_unique_rule_codes(self) -> "AuditRulesConfig":
        seen: set[str] = set()
        for rule in self.rules:
            if rule.code in seen:
                raise ValueError(f"audit_rules.yaml 存在重复问题码: {rule.code}")
            seen.add(rule.code)
        return self


class AppConfigBundle(BaseModel):
    """已完成全部校验的系统只读配置总成。"""

    env: EnvSettings
    settings: SettingsConfig
    channels: ChannelsConfig
    theme_tokens: ThemeTokensConfig
    industry_packs: dict[str, IndustryPackConfig]
    banned_words: list[str]
    compliance_rules: ComplianceRulesConfig
    ai_bot_user_agents: AIBotUserAgentsConfig
    audit_rules: AuditRulesConfig


def _load_banned_words(file_path: Path) -> list[str]:
    if not file_path.exists():
        raise FileNotFoundError(f"广告法禁用词文件不存在: {file_path}")
    words: list[str] = []
    for line in file_path.read_text(encoding="utf-8").splitlines():
        cleaned = line.strip()
        if cleaned and not cleaned.startswith("#"):
            words.append(cleaned)
    if not words:
        raise ValueError("广告法禁用词清单不能为空")
    return words


def _load_industry_packs(packs_dir: Path) -> dict[str, IndustryPackConfig]:
    if not packs_dir.exists() or not packs_dir.is_dir():
        raise FileNotFoundError(f"行业包目录不存在: {packs_dir}")
    packs: dict[str, IndustryPackConfig] = {}
    for sub in sorted(packs_dir.iterdir()):
        if not sub.is_dir():
            continue
        pack_file = sub / "pack.yaml"
        if not pack_file.exists():
            continue
        pack = IndustryPackConfig.model_validate(load_yaml_dict(pack_file))
        if pack.pack_id != sub.name:
            raise ValueError(
                f"行业包目录名 '{sub.name}' 与 pack.yaml 中 pack_id '{pack.pack_id}' 不一致"
            )
        packs[pack.pack_id] = pack
    if not packs:
        raise ValueError(f"未在 {packs_dir} 下发现任何有效行业包")
    return packs


def load_config_bundle(
    config_dir_override: str | Path | None = None,
    env_override: EnvSettings | None = None,
) -> AppConfigBundle:
    """加载并强校验全部配置文件，任一配置不合法即抛出异常阻断启动。"""
    env = env_override or EnvSettings()
    config_root = resolve_project_path(config_dir_override or env.config_dir)
    base_root = config_root.parent

    settings = SettingsConfig.model_validate(load_yaml_dict(config_root / "settings.yaml"))

    channels_path = resolve_project_path(settings.paths.channels_config, base_root=base_root)
    channels = ChannelsConfig.model_validate(load_yaml_dict(channels_path))

    theme_path = resolve_project_path(settings.ui.theme_tokens, base_root=base_root)
    theme_tokens = ThemeTokensConfig.model_validate(load_yaml_dict(theme_path))

    packs_dir = resolve_project_path(settings.paths.industry_packs_dir, base_root=base_root)
    industry_packs = _load_industry_packs(packs_dir)

    if settings.app.default_industry_pack not in industry_packs:
        raise ValueError(
            f"默认行业包 '{settings.app.default_industry_pack}' 未在 {packs_dir} 中找到"
        )

    banned_words_path = resolve_project_path(settings.paths.banned_words_file, base_root=base_root)
    banned_words = _load_banned_words(banned_words_path)
    compliance_rules = ComplianceRulesConfig.model_validate(
        load_yaml_dict(resolve_project_path(settings.paths.compliance_rules_config, base_root=base_root))
    )

    # 同时验证 URL 规范化、AI 爬虫 UA 与体检规则配置文件存在且格式合法
    load_yaml_dict(resolve_project_path(settings.paths.url_normalize_config, base_root=base_root))
    ai_bot_user_agents = AIBotUserAgentsConfig.model_validate(
        load_yaml_dict(resolve_project_path(settings.paths.ai_bot_ua_config, base_root=base_root))
    )
    audit_rules = AuditRulesConfig.model_validate(
        load_yaml_dict(resolve_project_path(settings.paths.audit_rules_config, base_root=base_root))
    )

    return AppConfigBundle(
        env=env,
        settings=settings,
        channels=channels,
        theme_tokens=theme_tokens,
        industry_packs=industry_packs,
        banned_words=banned_words,
        compliance_rules=compliance_rules,
        ai_bot_user_agents=ai_bot_user_agents,
        audit_rules=audit_rules,
    )


@lru_cache(maxsize=1)
def get_config_bundle() -> AppConfigBundle:
    """获取进程内缓存的全局配置单例。"""
    return load_config_bundle()
