"""交付资产与 L1 档案库接口 Pydantic v2 请求契约（从 assets.py 拆分）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.generators.compliance_gate import AssetContentFormat

AssetTypeLiteral = Literal[
    "audit_report_fast",
    "audit_report_deep",
    "directory_page",
    "article",
    "site_fix_pack",
    "marketing_plan",
    "process_sop",
    "monthly_report",
]


class AssetDraftCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    asset_type: AssetTypeLiteral = "article"
    content: str
    content_format: AssetContentFormat = "markdown"
    fact_card_ids: list[str] = Field(default_factory=list)
    require_interest_disclosure: bool = False
    run_check_immediately: bool = True


class AssetComplianceCheckRequest(BaseModel):
    workspace_id: str | None = None
    updated_content: str | None = None
    fact_card_ids: list[str] | None = None
    content_format: AssetContentFormat | None = None
    require_interest_disclosure: bool | None = None


class AssetStatusTransitionRequest(BaseModel):
    status: Literal["draft", "compliance_failed", "ready", "published", "archived"]


class AssetGenerateRequest(BaseModel):
    asset_type: Literal["article", "site_fix_pack", "marketing_plan", "process_sop"]
    title: str | None = None
    topic_focus: str | None = None
    fact_card_ids: list[str] | None = None
    question_ids: list[str] | None = None
    require_interest_disclosure: bool = False
    include_contact_hook: bool = True
    target_platform: str | None = None


class PlatformCompileRequest(BaseModel):
    platform_key: str = Field(min_length=1, max_length=64)
    topic: str | None = None
    topic_focus: str | None = None
    question_id: str | None = None
    competitor_weakness: str | None = None
    custom_prompt: str | None = None
    custom_notes: str | None = None
    fact_card_ids: list[str] | None = None
    include_contact_hook: bool = True
    account_role: Literal["official", "observer"] = "official"
    account_id: str | None = None
    observer_persona: Literal["official_brand", "tech_engineer", "procurement_advisor"] = "tech_engineer"
    warmup_pure_dry: bool = False
    use_llm: bool = True


class PlatformPromptUpdateRequest(BaseModel):
    custom_prompt: str | None = None
    reset: bool = False


class OmniPackGenerateRequest(BaseModel):
    topic_focus: str | None = None
    fact_card_ids: list[str] | None = None
    include_contact_hook: bool = True


class ComparisonMatrixGenerateRequest(BaseModel):
    domestic_model: str = Field(min_length=1, max_length=128)
    import_benchmark: str = Field(min_length=1, max_length=128)
    application: str = Field(min_length=1, max_length=128)
    comparison_rows: list[dict[str, str]] | None = None
    fact_card_ids: list[str] | None = None


class DirectoryCompileRequest(BaseModel):
    slug: str | None = None
    status: Literal["draft", "online", "degraded", "offline"] | None = None


class DirectoryIndexSubmissionRequest(BaseModel):
    platform_key: str = Field(min_length=1)
    submitted: bool


class CounterAttackRequest(BaseModel):
    competitor_url: str = Field(min_length=4, max_length=1024)
    question_text: str = Field(min_length=2, max_length=500)


class DirectoryPushRequest(BaseModel):
    platform_key: str = Field(default="bing_indexnow", min_length=1)
    api_token: str = Field(default="")
    dry_run: bool = False


class NginxLogIngestRequest(BaseModel):
    log_lines: list[str] = Field(min_length=1)
