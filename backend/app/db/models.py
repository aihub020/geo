"""工业 B2B GEO 与蓝海获客智能工作台 —— 21 张核心业务表 ORM 模型定义。

严格遵循 docs/SPEC.md 第四章（4.1–4.3 节）：
- 21 表封顶：5 张全局/行业共享表 + 16 张租户隔离表；
- 双库兼容：全部采用 SQLAlchemy 通用 JSON 类型与非原生 ENUM，禁止 JSONB/ARRAY 等方言专有类型；
- 不可变保护：answer_records（只增不改）与 question_sets（冻结锁定）由 app/db/events.py 事件钩子强制拦截。
"""

import enum
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TenantMixin, TimestampUUIDMixin, make_enum

# ==============================================================================
# 领域枚举定义（严格对齐 docs/SPEC.md 4.2 节与 4.3 节状态机）
# ==============================================================================



from app.db.enums import (
    AuditDimension,
    BuyerRole,
    ChannelKind,
    DirectoryPageStatus,
    EntityRole,
    EvidenceSourceType,
    FactCardStatus,
    MentionStance,
    MonitoringRunStatus,
    MonitoringRunType,
    OpportunityConfidence,
    OpportunityStatus,
    ParseStatus,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSourceType,
    UserRole,
    WorkspaceTier,
    AssetStatus,
    AssetType,
)

class Workspace(TimestampUUIDMixin, Base):
    """1. 租户工作区根表（全局表）。"""

    __tablename__ = "workspaces"
    __table_args__ = (Index("idx_ws_industry", "industry_pack"),)

    name: Mapped[str] = mapped_column(String(128), nullable=False)
    industry_pack: Mapped[str] = mapped_column(String(64), nullable=False)
    tier: Mapped[WorkspaceTier] = mapped_column(
        make_enum(WorkspaceTier, "workspace_tier"),
        nullable=False,
        default=WorkspaceTier.AUDIT,
    )
    is_exclusive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    exclusive_scope: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    monthly_budget_cny: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("300.00")
    )
    contact_hook: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    whitelabel_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class User(TimestampUUIDMixin, Base):
    """21. 全局账号表（管理员 workspace_id=NULL，V2 只读客户绑定单一工作区）。"""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        make_enum(UserRole, "user_role"),
        nullable=False,
        default=UserRole.OPERATOR,
    )
    workspace_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Channel(TimestampUUIDMixin, Base):
    """13. 全局 AI 采集通道与指纹表（无 workspace_id）。"""

    __tablename__ = "channels"
    __table_args__ = (Index("idx_ch_fp", "fingerprint"),)

    kind: Mapped[ChannelKind] = mapped_column(
        make_enum(ChannelKind, "channel_kind"),
        nullable=False,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    params_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    fingerprint: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    effective_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SignalTopic(TimestampUUIDMixin, Base):
    """8. 行业级公开动态主题聚类表（按 industry_pack 聚合，无 workspace_id）。"""

    __tablename__ = "signal_topics"

    industry_pack: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    topic_label: Mapped[str] = mapped_column(String(255), nullable=False)
    keywords: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    weekly_counts: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    growth_acceleration: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)


class MarketSignal(TimestampUUIDMixin, Base):
    """7. 商情与蓝海信号表（公开信号 workspace_id=NULL 共享；客户专属异动信号非空隔离）。"""

    __tablename__ = "market_signals"

    workspace_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    signal_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    raw_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    industry_pack: Mapped[str] = mapped_column(String(64), nullable=False, index=True)


# ==============================================================================
# 二、16 张租户专属业务表（均强制包含非空 workspace_id 外键 + 索引）
# ==============================================================================


class Entity(TimestampUUIDMixin, TenantMixin, Base):
    """2. 追踪实体表（我方企业与同业竞品，含正负别名与锚点）。"""

    __tablename__ = "entities"
    __table_args__ = (Index("idx_ent_ws_role", "workspace_id", "role"),)

    name: Mapped[str] = mapped_column(String(128), nullable=False)
    role: Mapped[EntityRole] = mapped_column(make_enum(EntityRole, "entity_role"), nullable=False)
    aliases: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    negative_aliases: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    domains: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    anchors: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class SourceDocument(TimestampUUIDMixin, TenantMixin, Base):
    """3. 客户原始资料文档表（同工作区内按 sha256 去重）。"""

    __tablename__ = "source_documents"
    __table_args__ = (UniqueConstraint("workspace_id", "sha256", name="uq_source_docs_ws_sha256"),)

    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    parser_used: Mapped[str | None] = mapped_column(String(32), nullable=True)
    parse_status: Mapped[ParseStatus] = mapped_column(
        make_enum(ParseStatus, "parse_status"),
        nullable=False,
        default=ParseStatus.PENDING,
    )
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_msg: Mapped[str | None] = mapped_column(Text, nullable=True)


class FactCard(TimestampUUIDMixin, TenantMixin, Base):
    """4. 结构化事实卡表（仅 verified / client_signed 可用于比对与资产生成）。"""

    __tablename__ = "fact_cards"
    __table_args__ = (Index("idx_fact_ws_status", "workspace_id", "status"),)

    category: Mapped[str] = mapped_column(String(64), nullable=False)
    subject: Mapped[str] = mapped_column(String(128), nullable=False)
    attribute: Mapped[str] = mapped_column(String(128), nullable=False)
    raw_value: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    normalized_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    normalized_unit: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_doc_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("source_documents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[FactCardStatus] = mapped_column(
        make_enum(FactCardStatus, "fact_card_status"),
        nullable=False,
        default=FactCardStatus.DRAFT,
    )
    expires_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    signed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PresenceAudit(TimestampUUIDMixin, TenantMixin, Base):
    """5. 全网 6 维体检与内部流程诊断表。"""

    __tablename__ = "presence_audits"

    dimension: Mapped[AuditDimension] = mapped_column(
        make_enum(AuditDimension, "audit_dimension"),
        nullable=False,
    )
    target_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    issues_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    consistency_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)


class Inquiry(TimestampUUIDMixin, TenantMixin, Base):
    """6. 客户脱敏询盘与响应诊断表（入库前强制脱敏）。"""

    __tablename__ = "inquiries"

    channel: Mapped[str] = mapped_column(String(64), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    masked_text: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_questions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    first_response_mins: Mapped[int | None] = mapped_column(Integer, nullable=True)
    followup_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_converted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_ai: Mapped[str | None] = mapped_column(String(64), nullable=True)


class OpportunityCard(TimestampUUIDMixin, TenantMixin, Base):
    """9. 蓝海机会卡表。"""

    __tablename__ = "opportunity_cards"

    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    scores_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    total_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    confidence: Mapped[OpportunityConfidence] = mapped_column(
        make_enum(OpportunityConfidence, "opportunity_confidence"),
        nullable=False,
        default=OpportunityConfidence.HYPOTHESIS,
    )
    time_window: Mapped[str | None] = mapped_column(String(64), nullable=True)
    recommended_actions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[OpportunityStatus] = mapped_column(
        make_enum(OpportunityStatus, "opportunity_status"),
        nullable=False,
        default=OpportunityStatus.NEW,
    )


class EvidenceItem(TimestampUUIDMixin, TenantMixin, Base):
    """10. 机会卡证据关联表。"""

    __tablename__ = "evidence_items"

    opportunity_card_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("opportunity_cards.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source_type: Mapped[EvidenceSourceType] = mapped_column(
        make_enum(EvidenceSourceType, "evidence_source_type"),
        nullable=False,
    )
    source_id: Mapped[str] = mapped_column(CHAR(36), nullable=False)
    excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)


class Question(TimestampUUIDMixin, TenantMixin, Base):
    """11. 问题中枢与商机四象限表。"""

    __tablename__ = "questions"
    __table_args__ = (Index("idx_q_ws_cluster", "workspace_id", "cluster_id"),)

    text: Mapped[str] = mapped_column(Text, nullable=False)
    cluster_id: Mapped[str | None] = mapped_column(CHAR(36), nullable=True)
    intent: Mapped[QuestionIntent] = mapped_column(
        make_enum(QuestionIntent, "question_intent"),
        nullable=False,
    )
    buyer_role: Mapped[BuyerRole] = mapped_column(
        make_enum(BuyerRole, "buyer_role"),
        nullable=False,
        default=BuyerRole.UNKNOWN,
    )
    region: Mapped[str | None] = mapped_column(String(64), nullable=True)
    condition: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_branded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    quadrant: Mapped[QuestionQuadrant] = mapped_column(
        make_enum(QuestionQuadrant, "question_quadrant"),
        nullable=False,
        default=QuestionQuadrant.UNCLASSIFIED,
    )
    source_type: Mapped[QuestionSourceType] = mapped_column(
        make_enum(QuestionSourceType, "question_source_type"),
        nullable=False,
    )
    source_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    opportunity_card_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("opportunity_cards.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )


class QuestionSet(TimestampUUIDMixin, TenantMixin, Base):
    """12. 考核题库快照表（冻结后严禁 UPDATE / DELETE）。"""

    __tablename__ = "question_sets"

    version_tag: Mapped[str] = mapped_column(String(32), nullable=False)
    frozen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_frozen: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    items_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)



from app.db.models_execution import (  # noqa: E402
    GLOBAL_SHARED_TABLE_NAMES,
    TENANT_TABLE_NAMES,
    ActionLog,
    AnswerMention,
    AnswerRecord,
    Citation,
    DirectoryPage,
    GeneratedAsset,
    MonitoringRun,
)
