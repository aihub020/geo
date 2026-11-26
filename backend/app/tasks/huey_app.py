"""Huey 异步任务队列配置（严格执行业务库 geo.db 与队列库 huey.db 物理分离）。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from huey import SqliteHuey

from app.core.config import REPO_ROOT, get_config_bundle


def resolve_huey_db_path() -> Path:
    """解析并校验 Huey SQLite 队列文件路径，严禁与业务库 geo.db 共用同一文件（PITFALLS #3）。"""
    bundle = get_config_bundle()
    raw_huey = Path(bundle.env.huey_db_path)
    huey_path = raw_huey if raw_huey.is_absolute() else (REPO_ROOT / raw_huey).resolve()

    if bundle.env.database_url.startswith("sqlite:///"):
        biz_raw = bundle.env.database_url.replace("sqlite:///", "", 1)
        if biz_raw not in ("", ":memory:") and not biz_raw.startswith("file:"):
            biz_path = (
                Path(biz_raw) if Path(biz_raw).is_absolute() else (REPO_ROOT / biz_raw).resolve()
            )
            if biz_path == huey_path:
                raise RuntimeError(
                    f"禁止 SQLite 业务库 ({biz_path}) 与 Huey 队列库 ({huey_path}) 共用同一文件"
                )

    huey_path.parent.mkdir(parents=True, exist_ok=True)
    return huey_path


def _ensure_huey_wal(huey_path: Path) -> None:
    """在独立队列库文件上预先开启 WAL 模式与 30s 忙等待。"""
    conn = sqlite3.connect(str(huey_path), timeout=30.0)
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=30000")
    finally:
        conn.close()


def create_huey_instance(db_path: Path | None = None) -> SqliteHuey:
    """构建 SqliteHuey 实例（支持测试时传入隔离临时 huey.db 路径）。"""
    target_path = db_path or resolve_huey_db_path()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    _ensure_huey_wal(target_path)
    return SqliteHuey(
        name="geo_workbench",
        filename=str(target_path),
        fsync=False,
    )


huey = create_huey_instance()
