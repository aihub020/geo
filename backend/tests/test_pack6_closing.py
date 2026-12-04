"""第 6 单（收官单）回归测试：8 件套 ZIP 打包、单品 Product 改造包、待发布工单流转、双轨直发与 3/14/30 天收录进度。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import zipfile

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT
from app.db import create_db_engine, get_db
from app.db.models import AssetStatus, AssetType, FactCard, FactCardStatus, GeneratedAsset, ParseStatus, SourceDocument
from app.main import create_app


def _make_alembic_config(db_path: Path) -> Config:
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def isolated_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, sessionmaker, Path], None, None]:
    db_path = tmp_path / "pack6_closing.db"
    dist_dir = (tmp_path / "dist_directory").resolve()
    dist_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        "app.generators.directory_compiler._resolve_dist_root",
        lambda bundle, output_dir_override=None: Path(output_dir_override).resolve()
        if output_dir_override is not None
        else dist_dir,
    )
    command.upgrade(_make_alembic_config(db_path), "head")
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_get_db() -> Generator:
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal, dist_dir
    engine.dispose()


def _seed_non_diatomite_workspace(client: TestClient, SessionLocal: sessionmaker) -> tuple[str, str]:
    resp = client.post(
        "/api/v1/workspaces",
        json={
            "name": "苏州精工陶瓷泵业有限公司",
            "industry_pack": "general_b2b",
            "exclusive_scope": {"products": ["耐酸碱陶瓷离心泵", "高压柱塞泵"], "regions": ["华东", "华南"]},
            "contact_hook": {"website": "https://pump-demo.example.com", "phone": "13800138000"},
        },
    )
    assert resp.status_code in (200, 201)
    ws_id = resp.json()["data"]["id"]

    with SessionLocal() as db:
        doc = SourceDocument(
            workspace_id=ws_id,
            filename="pump_manual.pdf",
            storage_path="uploads/pump_manual.pdf",
            sha256="a" * 64,
            parse_status=ParseStatus.PARSED,
        )
        db.add(doc)
        db.flush()
        for idx, (attr, val) in enumerate(
            [
                ("扬程", "45 米"),
                ("耐温上限", "180 ℃"),
                ("过流材质", "99% 氧化铝工程陶瓷"),
                ("ISO9001 认证", "有效期至 2028 年"),
                ("企业简介", "苏州精工陶瓷泵业有限公司专注耐腐蚀工业泵研发生产"),
            ]
        ):
            db.add(
                FactCard(
                    workspace_id=ws_id,
                    source_doc_id=doc.id,
                    category="company_profile" if attr == "企业简介" else "product_spec",
                    subject="耐酸碱陶瓷离心泵",
                    attribute=attr,
                    raw_value=val,
                    status=FactCardStatus.VERIFIED,
                    source_page=idx + 1,
                )
            )
        asset = GeneratedAsset(
            workspace_id=ws_id,
            asset_type=AssetType.ARTICLE,
            template_version="v1.0",
            compliance_report={
                "passed": True,
                "title": "耐酸碱陶瓷离心泵选型指南",
                "content_html": "<h1>耐酸碱陶瓷离心泵选型指南</h1><p>实测扬程 45 米。</p>",
                "content_markdown": "# 耐酸碱陶瓷离心泵选型指南\n\n实测扬程 45 米。",
                "account_role": "official",
                "seo_meta": {"description": "耐酸碱陶瓷离心泵实测参数与选型指南"},
            },
            has_unconfirmed_placeholder=False,
            status=AssetStatus.READY,
        )
        db.add(asset)
        db.commit()
        return ws_id, asset.id


def test_pack6_directory_zip_and_fix_pack(isolated_env: tuple[TestClient, sessionmaker, Path]) -> None:
    client, SessionLocal, _ = isolated_env
    ws_id, _ = _seed_non_diatomite_workspace(client, SessionLocal)

    zip_resp = client.get(f"/api/v1/workspaces/{ws_id}/directory/download-zip")
    assert zip_resp.status_code == 200
    assert zip_resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        names = set(zf.namelist())
        assert {
            "llms.txt",
            "schema.jsonld",
            "catalog.json",
            "nlweb_mcp.json",
            "profile.md",
            "robots.txt",
            "sitemap.xml",
            "index.html",
        }.issubset(names)
        schema_data = json.loads(zf.read("schema.jsonld").decode("utf-8"))
        types = [n.get("@type") for n in schema_data.get("@graph", [])]
        assert "Organization" in types and "Product" in types

    pack_resp = client.post(f"/api/v1/workspaces/{ws_id}/assets/site-fix-pack", json={})
    assert pack_resp.status_code == 200
    pack_data = pack_resp.json()["data"]
    assert "Product" in pack_data["json_ld_snippet"]
    templates = pack_data["page_templates"]
    assert "耐酸碱陶瓷离心泵" in templates["homepage_html"]
    assert "Product" in templates["product_detail_html"]
    assert "<article>" in templates["tech_article_html"]

    # 无真实官网网址时严禁兜底虚构 example.com，必须明确拦截
    no_site_ws = client.post(
        "/api/v1/workspaces",
        json={"name": "无官网测试厂", "industry_pack": "general_b2b", "contact_hook": {}},
    )
    assert no_site_ws.status_code in (200, 201)
    no_site_id = no_site_ws.json()["data"]["id"]
    blocked_resp = client.post(f"/api/v1/workspaces/{no_site_id}/assets/site-fix-pack", json={})
    assert blocked_resp.status_code == 400


def test_pack6_pending_flow_dual_track_and_stages(isolated_env: tuple[TestClient, sessionmaker, Path]) -> None:
    client, SessionLocal, _ = isolated_env
    ws_id, asset_id = _seed_non_diatomite_workspace(client, SessionLocal)

    # 1. 创建待发布工单（published_url 允许为空）
    create_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/action-logs",
        json={
            "action_type": "l2_article_publish",
            "published_url": "",
            "platform": "wechat_mp",
            "asset_id": asset_id,
        },
    )
    assert create_resp.status_code == 200
    created_log = create_resp.json()["data"]["action_log"]
    assert created_log["status"] == "pending"
    assert created_log["indexing_stages"]["day3_web_index"]["status"] == "pending"

    # 2. Chrome 插件待发布任务接口可读取到该工单
    ext_resp = client.get(f"/api/v1/workspaces/{ws_id}/extension/pending-tasks")
    assert ext_resp.status_code == 200
    tasks = ext_resp.json()["data"]["tasks"]
    assert len(tasks) == 1
    assert tasks[0]["title"] == "耐酸碱陶瓷离心泵选型指南"
    assert "错峰" in tasks[0]["stagger_tip"]

    # 3. 轨道 A 保存直发通道配置并执行演练直发
    save_ch = client.put(
        f"/api/v1/workspaces/{ws_id}/publish-channels",
        json={
            "channels": [
                {
                    "channel_type": "wordpress",
                    "name": "企业官网 WP",
                    "endpoint_url": "https://pump-demo.example.com/wp-json/wp/v2/posts",
                    "auth_username": "admin",
                    "auth_token": "secret-app-password-1234",
                }
            ]
        },
    )
    assert save_ch.status_code == 200
    assert save_ch.json()["data"]["channels"][0]["auth_token_masked"] == "****1234"

    pub_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/action-logs/{created_log['id']}/direct-publish",
        json={"dry_run": True},
    )
    assert pub_resp.status_code == 200
    updated_log = pub_resp.json()["data"]["action_log"]
    assert updated_log["status"] == "published"
    assert updated_log["published_url"].startswith("https://pump-demo.example.com/articles/")
    assert updated_log["indexing_stages"]["day3_web_index"]["status"] == "done"

    # 4. 模拟 35 天前发布的链接触发 30 天未引用掉榜预警
    old_date = (datetime.now(timezone.utc) - timedelta(days=35)).isoformat()
    old_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/action-logs",
        json={
            "action_type": "l2_article_publish",
            "published_url": "https://zhuanlan.zhihu.com/p/999999",
            "platform": "zhihu",
            "published_at": old_date,
        },
    )
    assert old_resp.status_code == 200
    old_log = old_resp.json()["data"]["action_log"]
    assert old_log["indexing_stages"]["day30_citation_drop_check"]["status"] == "alert"
