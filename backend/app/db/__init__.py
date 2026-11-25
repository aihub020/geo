"""数据库基类、21 张核心表模型、不可变事件钩子与会话管理统一导出。"""

from app.db import models
from app.db.base import Base, TenantMixin, TimestampUUIDMixin
from app.db.events import register_db_events
from app.db.models import GLOBAL_SHARED_TABLE_NAMES, TENANT_TABLE_NAMES
from app.db.session import create_db_engine, get_db, get_engine, get_session_factory, normalize_database_url

register_db_events()

__all__ = [
    "Base",
    "GLOBAL_SHARED_TABLE_NAMES",
    "TENANT_TABLE_NAMES",
    "TenantMixin",
    "TimestampUUIDMixin",
    "create_db_engine",
    "get_db",
    "get_engine",
    "get_session_factory",
    "models",
    "normalize_database_url",
    "register_db_events",
]
