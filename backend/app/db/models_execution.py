"""GEO 工作台执行与监测域 ORM 模型（MonitoringRun / AnswerRecord / Citation / Asset / Action / Directory）。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CHAR,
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
from app.db.enums import (
    AssetStatus,
    AssetType,
    DirectoryPageStatus,
    MentionStance,
    MonitoringRunStatus,
    MonitoringRunType,
)

class MonitoringRun(TimestampUUIDMixin, TenantMixin, Base):
    """14. 采集批次表（含预算闸门、MDE 快照与通道健康度）。"""

    __tablename__ = "monitoring_runs"

    question_set_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("question_sets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    run_type: Mapped[MonitoringRunType] = mapped_column(
        make_enum(MonitoringRunType, "monitoring_run_type"),
        nullable=False,
    )
    channel_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("channels.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    repeats: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    status: Mapped[MonitoringRunStatus] = mapped_column(
        make_enum(MonitoringRunStatus, "monitoring_run_status"),
        nullable=False,
        default=MonitoringRunStatus.CREATED,
    )
    estimated_cost_cny: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    actual_cost_cny: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    mde_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    health_metrics: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    channel_fingerprint: Mapped[str] = mapped_column(CHAR(64), nullable=False)


class AnswerRecord(TimestampUUIDMixin, TenantMixin, Base):
    """15. 原始回答可复现存证表（Append-only 不可变表，严禁 UPDATE / DELETE）。"""

    __tablename__ = "answer_records"

    run_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("monitoring_runs.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    question_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("questions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    repeat_index: Mapped[int] = mapped_column(Integer, nullable=False)
    request_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    raw_response_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    response_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    search_triggered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    returned_model_version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    is_valid: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    invalid_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    screenshot_path: Mapped[str | None] = mapped_column(String(512), nullable=True)


class AnswerMention(TimestampUUIDMixin, TenantMixin, Base):
    """16. 实体提及、立场与幻觉排雷判定结果表（按 judge_version 升版本追加）。"""

    __tablename__ = "answer_mentions"
    __table_args__ = (
        UniqueConstraint(
            "answer_record_id",
            "entity_id",
            "judge_version",
            name="uq_answer_mentions_rec_ent_ver",
        ),
    )

    answer_record_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("answer_records.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    entity_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("entities.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    is_mentioned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rank_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_recommended: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stance: Mapped[MentionStance] = mapped_column(
        make_enum(MentionStance, "mention_stance"),
        nullable=False,
        default=MentionStance.NEUTRAL,
    )
    claim_checks: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    judge_version: Mapped[str] = mapped_column(String(32), nullable=False)


class GeneratedAsset(TimestampUUIDMixin, TenantMixin, Base):
    """18. 编译生成的交付物资产表（含合规闸门状态）。"""

    __tablename__ = "generated_assets"

    asset_type: Mapped[AssetType] = mapped_column(
        make_enum(AssetType, "asset_type"),
        nullable=False,
    )
    template_version: Mapped[str] = mapped_column(String(32), nullable=False)
    fact_card_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    has_unconfirmed_placeholder: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    compliance_report: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    status: Mapped[AssetStatus] = mapped_column(
        make_enum(AssetStatus, "asset_status"),
        nullable=False,
        default=AssetStatus.DRAFT,
    )
    output_path: Mapped[str | None] = mapped_column(String(512), nullable=True)


class ActionLog(TimestampUUIDMixin, TenantMixin, Base):
    """19. 执行动作台账表（用于时间轴叠加与发布 URL 引用命中追踪）。"""

    __tablename__ = "action_logs"

    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    published_url: Mapped[str] = mapped_column(Text, nullable=False)
    platform: Mapped[str] = mapped_column(String(64), nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    question_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    asset_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("generated_assets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    index_submitted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Citation(TimestampUUIDMixin, TenantMixin, Base):
    """17. AI 原始引用信源表（仅存 AI 真实返回的 URL，含发布台账命中匹配）。"""

    __tablename__ = "citations"
    __table_args__ = (
        Index("idx_cit_domain", "domain"),
        Index("idx_cit_action", "matched_action_log_id"),
    )

    answer_record_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("answer_records.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    raw_url: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_url: Mapped[str] = mapped_column(Text, nullable=False)
    final_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    platform_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    matched_entity_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("entities.id", ondelete="SET NULL"),
        nullable=True,
    )
    matched_action_log_id: Mapped[str | None] = mapped_column(
        CHAR(36),
        ForeignKey("action_logs.id", ondelete="SET NULL"),
        nullable=True,
    )
    wechat_fingerprint: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)


class DirectoryPage(TimestampUUIDMixin, TenantMixin, Base):
    """20. L1 自有工业企业 AI 档案库页面表（含降级与 noindex 保护）。"""

    __tablename__ = "directory_pages"
    __table_args__ = (UniqueConstraint("industry_slug", "slug", name="uq_dir_pages_ind_slug"),)

    slug: Mapped[str] = mapped_column(String(255), nullable=False)
    industry_slug: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[DirectoryPageStatus] = mapped_column(
        make_enum(DirectoryPageStatus, "directory_page_status"),
        nullable=False,
        default=DirectoryPageStatus.DRAFT,
    )
    fact_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_indexable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    index_submissions: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    bot_hits_30d: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


# ==============================================================================
# 21 表多租户分类常量导出（供 Service 层断言与回归测试直接引用）
# ==============================================================================

GLOBAL_SHARED_TABLE_NAMES: frozenset[str] = frozenset(
    {
        "workspaces",
        "users",
        "channels",
        "signal_topics",
        "market_signals",
    }
)

TENANT_TABLE_NAMES: frozenset[str] = frozenset(
    {
        "entities",
        "source_documents",
        "fact_cards",
        "presence_audits",
        "inquiries",
        "opportunity_cards",
        "evidence_items",
        "questions",
        "question_sets",
        "monitoring_runs",
        "answer_records",
        "answer_mentions",
        "citations",
        "generated_assets",
        "action_logs",
        "directory_pages",
    }
)
