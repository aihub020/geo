"""SQLAlchemy 2.0 声明式基类、双库兼容约束命名与多租户通用 Mixin。

严格遵循 docs/SPEC.md 4.1 节全局数据库规范：
1. 所有表统一包含 id (CHAR(36) UUID PK)、created_at (UTC)、updated_at (UTC)；
2. 16 张租户专属业务表强制继承 TenantMixin（非空 workspace_id 外键 + 索引）；
3. 枚举统一采用非原生 string+CHECK 方式存储，保证 SQLite 与 PostgreSQL 双库零改动兼容。
"""

import enum
import uuid
from datetime import datetime, timezone

from sqlalchemy import CHAR, DateTime, Enum as SAEnum, ForeignKey, MetaData
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 显式约束命名规范，避免 Alembic 批处理迁移（SQLite batch mode）删除/修改约束时匿名失败
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def utc_now() -> datetime:
    """返回带 UTC 时区信息的当前时间。"""
    return datetime.now(timezone.utc)


def generate_uuid() -> str:
    """生成标准 36 位 UUID4 字符串主键。"""
    return str(uuid.uuid4())


def make_enum(enum_cls: type[enum.StrEnum], name: str) -> SAEnum:
    """构建兼容 SQLite 与 PostgreSQL 的枚举列类型（以小写枚举值存储并附带 CHECK 约束）。"""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=False,
        validate_strings=True,
        values_callable=lambda items: [item.value for item in items],
    )


class Base(DeclarativeBase):
    """所有 ORM 模型的唯一声明式基类（21 张表封顶）。"""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class TimestampUUIDMixin:
    """所有 21 张表通用的主键与 UTC 时间戳字段。"""

    id: Mapped[str] = mapped_column(
        CHAR(36),
        primary_key=True,
        default=generate_uuid,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class TenantMixin:
    """16 张租户专属业务表强制继承的多租户硬隔离字段（workspace_id NOT NULL + INDEX）。"""

    workspace_id: Mapped[str] = mapped_column(
        CHAR(36),
        ForeignKey("workspaces.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
