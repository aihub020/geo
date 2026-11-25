"""数据库引擎与会话工厂（支持 SQLite WAL 防锁与 PostgreSQL 双库切换）。"""

from collections.abc import Generator
from functools import lru_cache
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.db.events import register_db_events

SQLITE_BUSY_TIMEOUT_MS = 30000
SQLITE_PREFIX = "sqlite:///"


def normalize_database_url(database_url: str) -> str:
    """规范化数据库连接串；对 SQLite 文件路径解析至项目根目录并自动创建父目录。"""
    if not database_url.startswith(SQLITE_PREFIX):
        return database_url

    raw_path = database_url[len(SQLITE_PREFIX) :]
    if raw_path in ("", ":memory:") or raw_path.startswith("file:"):
        return database_url

    path_obj = Path(raw_path)
    resolved = path_obj if path_obj.is_absolute() else (REPO_ROOT / path_obj).resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return f"{SQLITE_PREFIX}{resolved.as_posix()}"


def _is_in_memory_sqlite(database_url: str) -> bool:
    return database_url in ("sqlite://", "sqlite:///:memory:") or ":memory:" in database_url


def _attach_sqlite_pragmas(engine: Engine, is_memory: bool) -> None:
    """为 SQLite 连接强制开启外键、WAL 日志模式与 30s 忙等待（PITFALLS #3）。"""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_MS}")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
        finally:
            cursor.close()


def create_db_engine(database_url: str | None = None) -> Engine:
    """创建 SQLAlchemy 2.0 Engine 并确保不可变事件钩子已挂载。"""
    register_db_events()
    raw_url = database_url or get_config_bundle().env.database_url
    normalized_url = normalize_database_url(raw_url)

    connect_args: dict[str, Any] = {}
    if normalized_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    engine = create_engine(
        normalized_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        future=True,
    )
    if normalized_url.startswith("sqlite"):
        _attach_sqlite_pragmas(engine, is_memory=_is_in_memory_sqlite(normalized_url))
    return engine


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """获取进程内复用的全局数据库引擎。"""
    return create_db_engine()


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """获取进程内复用的会话工厂。"""
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db() -> Generator[Session, None, None]:
    """FastAPI 路由层按请求提供数据库会话，并在异常时安全回滚。"""
    session = get_session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
