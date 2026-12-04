"""settings.yaml 配置 Pydantic Schema 定义。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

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
    allow_paid_ai: bool = False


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


class QuadrantIntentKeywordsConfig(StrictSchema):
    gold: list[str] = Field(default_factory=lambda: ["源头厂家", "生产厂家", "供应商", "报价", "定制", "资质"])
    silver: list[str] = Field(default_factory=lambda: ["选型", "型号", "工况", "标准", "检测报告"])
    waste: list[str] = Field(default_factory=lambda: ["是什么", "百度百科", "定义", "概念"])


class QuadrantConfig(StrictSchema):
    thresholds: QuadrantThresholdsConfig
    intent_keywords: QuadrantIntentKeywordsConfig = Field(default_factory=QuadrantIntentKeywordsConfig)
    invalid_keywords: list[str] = Field(default_factory=list)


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
    vague_terms: list[str] = Field(
        default_factory=lambda: ["高品质", "价格面议", "行业领先", "质量最好", "性价比最高", "一流", "顶级", "极佳", "卓越"]
    )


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

