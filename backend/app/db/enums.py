"""GEO 工作台数据库枚举定义（所有 StrEnum 集中管理）。"""

from __future__ import annotations

import enum

class WorkspaceTier(enum.StrEnum):
    AUDIT = "audit"
    MANAGED = "managed"
    EXCLUSIVE = "exclusive"


class UserRole(enum.StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"
    READONLY = "readonly"


class EntityRole(enum.StrEnum):
    SELF = "self"
    COMPETITOR = "competitor"


class ParseStatus(enum.StrEnum):
    PENDING = "pending"
    PARSED = "parsed"
    FAILED = "failed"


class FactCardStatus(enum.StrEnum):
    DRAFT = "draft"
    VERIFIED = "verified"
    CLIENT_SIGNED = "client_signed"
    REJECTED = "rejected"
    EXPIRED = "expired"


class AuditDimension(enum.StrEnum):
    WEBSITE = "website"
    SEO = "seo"
    B2B = "b2b"
    WIKI = "wiki"
    REGISTRY = "registry"
    SOCIAL = "social"
    PROCESS = "process"


class OpportunityConfidence(enum.StrEnum):
    CREDIBLE = "credible"
    HYPOTHESIS = "hypothesis"


class OpportunityStatus(enum.StrEnum):
    NEW = "new"
    ACCEPTED = "accepted"
    DISMISSED = "dismissed"


class EvidenceSourceType(enum.StrEnum):
    SIGNAL = "signal"
    ANSWER = "answer"
    INQUIRY = "inquiry"


class QuestionIntent(enum.StrEnum):
    SELECTION = "selection"
    COMPARISON = "comparison"
    TROUBLESHOOTING = "troubleshooting"
    SUPPLIER = "supplier"
    PRICING = "pricing"
    COMPLIANCE = "compliance"


class BuyerRole(enum.StrEnum):
    PROCUREMENT = "procurement"
    ENGINEER = "engineer"
    BOSS = "boss"
    UNKNOWN = "unknown"


class QuestionQuadrant(enum.StrEnum):
    BLUE_OCEAN = "blue_ocean"
    COMPETITOR_STEAL = "competitor_steal"
    RED_OCEAN = "red_ocean"
    DROP = "drop"
    UNCLASSIFIED = "unclassified"


class QuestionSourceType(enum.StrEnum):
    INQUIRY = "inquiry"
    SALES_FORM = "sales_form"
    SUGGEST = "suggest"
    QA = "qa"
    AI_FOLLOWUP = "ai_followup"
    TENDER = "tender"
    COMPETITOR = "competitor"
    LLM_EXPAND = "llm_expand"


class ChannelKind(enum.StrEnum):
    API_PROXY = "api_proxy"
    CONSUMER_MANUAL = "consumer_manual"
    SEARCH_PROBE = "search_probe"


class MonitoringRunType(enum.StrEnum):
    BASELINE = "baseline"
    RETEST = "retest"
    EXPLORE = "explore"
    CALIBRATION = "calibration"


class MonitoringRunStatus(enum.StrEnum):
    CREATED = "created"
    BUDGET_REJECTED = "budget_rejected"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SUSPECTED_OUTAGE = "suspected_outage"
    JUDGE_BUG_BLOCKED = "judge_bug_blocked"


class MentionStance(enum.StrEnum):
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"


class AssetType(enum.StrEnum):
    AUDIT_REPORT_FAST = "audit_report_fast"
    AUDIT_REPORT_DEEP = "audit_report_deep"
    DIRECTORY_PAGE = "directory_page"
    ARTICLE = "article"
    SITE_FIX_PACK = "site_fix_pack"
    MARKETING_PLAN = "marketing_plan"
    PROCESS_SOP = "process_sop"
    MONTHLY_REPORT = "monthly_report"


class AssetStatus(enum.StrEnum):
    DRAFT = "draft"
    COMPLIANCE_FAILED = "compliance_failed"
    READY = "ready"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class DirectoryPageStatus(enum.StrEnum):
    DRAFT = "draft"
    ONLINE = "online"
    DEGRADED = "degraded"
    OFFLINE = "offline"
