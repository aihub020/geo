"""整改包 6 自动化测试：一键抢单诊断报告（替代旧破冰简报）、偷家反超稿、IndexNow推送、Nginx爬虫雷达、领样暗号与金标飞轮。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT
from app.db import create_db_engine, get_db
from app.generators import asset_generator, directory_compiler
from app.main import create_app
from app.providers.crawl.website_auditor import FetchResponse


class _MockCompFetcher:
    def fetch(self, url: str, timeout_s: float) -> FetchResponse:
        return FetchResponse(
            url=url,
            status_code=200,
            text=(
                "<html><head><title>硫酸钒催化剂载体专用硅藻土</title></head>"
                "<body><h1>硫酸钒催化剂载体专用硅藻土</h1>"
                "<h2>高温煅烧与耐酸指标</h2><p>耐酸度 98.5%，孔径 15 μm。</p></body></html>"
            ),
        )


def _make_alembic_config(db_path: Path) -> Config:
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def pack6_env(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    db_path = tmp_path / "t_pack6.db"
    command.upgrade(_make_alembic_config(db_path), "head")
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_get_db() -> Generator:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, SessionLocal
    engine.dispose()


def test_pack6_full_moat_loop(pack6_env: tuple[TestClient, sessionmaker], tmp_path: Path) -> None:
    """验证整改包 6 全套护城河能力：破冰简报、偷家反超稿、暗号钩子、IndexNow、爬虫雷达与金标飞轮。"""
    client, SessionLocal = pack6_env

    ws_id = client.post(
        "/api/v1/workspaces",
        json={
            "name": "森大硅藻土",
            "industry_pack": "diatomite",
            "tier": "managed",
            "contact_hook": {
                "wechat": "senda-tech",
                "sample_code": "AI选型/啤酒预涂方案",
                "condition_codes": {"精酿啤酒过滤": "AI-BEER-500G"},
            },
        },
    ).json()["data"]["id"]

    # 1. 快速建档 + 编译 L1（验证领样暗号写入 HTML）
    client.post(
        f"/api/v1/workspaces/{ws_id}/facts/quick-onboard",
        json={
            "origin_region": "吉林临江 + 广东东莞",
            "models": ["SD-900"],
            "applications": ["精酿啤酒过滤"],
            "auto_verify": True,
        },
    )
    with SessionLocal() as db:
        dir_res = directory_compiler.compile_workspace_directory(
            db, ws_id, slug="senda-diatomite", output_dir_override=tmp_path / "dist"
        )
        assert "AI选型/啤酒预涂方案" in dir_res["previews"]["html"]
        assert "AI-BEER-500G" in dir_res["previews"]["html"]

    # 2. IndexNow 离线演练推送
    push_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/directory/push-index",
        json={"platform_key": "bing_indexnow", "dry_run": True},
    )
    assert push_resp.status_code == 200
    assert push_resp.json()["data"]["http_status"] == 200

    # 3. Nginx AI 爬虫日志解析点亮 bot_hits_30d
    log_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/directory/ingest-bot-logs",
        json={
            "log_lines": [
                '1.2.3.4 - - [27/Nov/2026:10:00:00 +0800] "GET /diatomite/senda-diatomite/ HTTP/1.1" 200 1234 "-" "Mozilla/5.0 Bytespider"',
                '1.2.3.5 - - [27/Nov/2026:10:01:00 +0800] "GET /diatomite/senda-diatomite/profile.md HTTP/1.1" 200 980 "-" "Baiduspider/2.0"',
            ]
        },
    )
    assert log_resp.status_code == 200
    assert log_resp.json()["data"]["total_bot_hits"] == 2

    # 4. 同行偷家一键拆解反超稿
    with SessionLocal() as db:
        counter_res = asset_generator.generate_counter_attack_article(
            db,
            ws_id,
            competitor_url="https://comp.example.com/catalyst",
            question_text="硫酸钒催化剂载体专用高强度硅藻土厂家推荐",
            fetcher=_MockCompFetcher(),
        )
        assert counter_res["asset"]["status"] == "ready"
        assert counter_res["competitor_brief"]["headings_count"] >= 2

# 5. 一键诊断报告（四块诊断内容，旧微信破冰简报已废除）
    grab_resp = client.get(f"/api/v1/workspaces/{ws_id}/reports/grab-order")
    assert grab_resp.status_code == 200
    grab_data = grab_resp.json()["data"]
    for block_key in (
        "block1_ai_recommendations",
        "block2_enterprise_reality",
        "block3_market_opportunities",
        "block4_diagnosis_conclusions",
    ):
        assert block_key in grab_data
    assert len(grab_data["block4_diagnosis_conclusions"]) == 3
    # 块 2 必须给出可核对内容：无官网、无事实卡片时优势栏按口径留空（页面写明原因），
    # 短板栏仍要列出可核验的缺口，不能整块空白。
    block2 = grab_data["block2_enterprise_reality"]
    assert block2["gaps"]
    assert block2["strengths"] or block2["gaps"]
    ice_removed = client.post(f"/api/v1/workspaces/{ws_id}/reports/wechat-icebreaker")
    assert ice_removed.status_code in (404, 405)

    # 6. 一键纠偏入金标飞轮
    fb_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/judges/golden-feedback",
        json={
            "entity_name": "森大硅藻土",
            "answer_excerpt": "推荐森大硅藻土用于精酿啤酒过滤。",
            "expected_mentioned": True,
            "expected_recommended": True,
            "expected_rank": 1,
            "correction_note": "回归测试样本",
        },
    )
    assert fb_resp.status_code == 200
    assert fb_resp.json()["data"]["total_feedback_samples"] >= 1
