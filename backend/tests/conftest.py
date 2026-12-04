"""全局 Pytest 防呆隔离夹具：严禁任何测试读写正式库 data/geo.db 或 data/huey.db。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_config_bundle
from app.db.models import Base
from app.db.session import get_engine, get_session_factory
from app.main import create_app


@pytest.fixture(autouse=True)
def isolate_test_database(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[Path, None, None]:
    """为每条测试用例强制切换到临时 SQLite 库，彻底杜绝污染正式 data/geo.db。"""
    test_db = tmp_path / "test_geo.db"
    test_huey_db = tmp_path / "test_huey.db"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{test_db.as_posix()}")
    monkeypatch.setenv("HUEY_DB_PATH", test_huey_db.as_posix())

    get_config_bundle.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()

    engine = get_engine()
    Base.metadata.create_all(bind=engine)

    try:
        yield test_db
    finally:
        engine.dispose()
        get_session_factory.cache_clear()
        get_engine.cache_clear()
        get_config_bundle.cache_clear()


@pytest.fixture
def isolated_client(isolate_test_database: Path) -> Generator[TestClient, None, None]:
    """提供已绑定临时测试库的 FastAPI TestClient。"""
    app = create_app()
    with TestClient(app) as client:
        yield client
