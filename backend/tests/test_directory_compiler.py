"""T-16 核心测试：L1 档案库静态编译、低事实量 noindex 防降权、JSON-LD/catalog.json 校验、停费降级剥离与 410 下线。"""

from __future__ import annotations

from collections.abc import Generator
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT
from app.db import create_db_engine, get_db
from app.db.models import FactCard, FactCardStatus, ParseStatus, SourceDocument
from app.main import create_app


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def isolated_env(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[tuple[TestClient, sessionmaker, Path], None, None]:
    db_path = tmp_path / "t16_geo.db"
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
    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    def _override_get_db() -> Generator:
        session = TestingSessionLocal()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, TestingSessionLocal, dist_dir
    engine.dispose()


def _seed_verified_facts(SessionLocal: sessionmaker, workspace_id: str, count: int) -> None:
    with SessionLocal() as db:
        doc = SourceDocument(
            workspace_id=workspace_id,
            filename="senda_profile.pdf",
            storage_path="/tmp/senda_profile.pdf",
            sha256=hashlib.sha256(f"doc-{workspace_id}-{count}".encode()).hexdigest(),
            parse_status=ParseStatus.PARSED,
        )
        db.add(doc)
        db.flush()

        # 第 1 条为企业基础概况（degraded 时应保留）
        db.add(
            FactCard(
                workspace_id=workspace_id,
                category="company_profile",
                subject="森大硅藻土",
                attribute="注册地",
                raw_value="广东省东莞市 / 吉林省临江市",
                source_doc_id=doc.id,
                source_page=1,
                status=FactCardStatus.VERIFIED,
            )
        )
        for idx in range(1, count):
            db.add(
                FactCard(
                    workspace_id=workspace_id,
                    category="certification" if idx == count - 1 else "product_spec",
                    subject=f"SD-{300 + idx}",
                    attribute="酸溶铁指标" if idx != count - 1 else "ISO 22000 认证",
                    raw_value=f"{18 + idx}",
                    unit="mg/kg" if idx != count - 1 else "",
                    source_doc_id=doc.id,
                    source_page=idx + 1,
                    status=FactCardStatus.CLIENT_SIGNED if idx % 2 == 0 else FactCardStatus.VERIFIED,
                )
            )
        db.commit()


# ==============================================================================
# 1. 低事实量强制 noindex 防降权 + sitemap 排除
# ==============================================================================


def test_low_fact_count_forces_noindex_and_excludes_from_sitemap(
    isolated_env: tuple[TestClient, sessionmaker, Path],
) -> None:
    """已核验事实数 < 10 时，强制 is_indexable=False、HTML 写入 noindex 且不进入 sitemap.xml。"""
    client, SessionLocal, _ = isolated_env
    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    _seed_verified_facts(SessionLocal, ws_id, count=3)

    resp = client.post(
        f"/api/v1/workspaces/{ws_id}/directory/compile",
        json={"slug": "senda-low", "status": "online"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "online"
    assert data["fact_count"] == 3
    assert data["is_indexable"] is False
    assert '<meta name="robots" content="noindex, nofollow" />' in data["previews"]["html"]
    assert "senda-low" not in data["previews"]["sitemap_xml"]


# ==============================================================================
# 2. 达标上线：JSON-LD / catalog.json / profile.md / robots.txt / sitemap.xml 校验
# ==============================================================================


def test_full_online_compile_jsonld_catalog_profile_and_robots(
    isolated_env: tuple[TestClient, sessionmaker, Path],
) -> None:
    """facts >= 10 上线时允许收录，JSON-LD、catalog.json、sitemap.xml、profile.md、robots.txt 全合法。"""
    client, SessionLocal, dist_dir = isolated_env
    ws_id = client.post(
        "/api/v1/workspaces",
        json={
            "name": "森大硅藻土",
            "industry_pack": "diatomite",
            "tier": "managed",
            "contact_hook": {
                "contact_name": "陈经理",
                "phone": "13900008888",
                "wechat": "senda_wx",
            },
        },
    ).json()["data"]["id"]
    _seed_verified_facts(SessionLocal, ws_id, count=10)

    resp = client.post(
        f"/api/v1/workspaces/{ws_id}/directory/compile",
        json={"slug": "senda", "status": "online"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["is_indexable"] is True
    assert data["page_files_exist"] is True

    html = data["previews"]["html"]
    assert "{{" not in html and "}}" not in html
    assert '<meta name="robots" content="index, follow" />' in html
    assert "13900008888" in html
    assert "senda_wx" in html
    assert "SD-301" in html
    assert "人工智能生成合成内容标识办法" in html

    # 校验内嵌 JSON-LD 合法
    ld_match = re.search(
        r'<script type="application/ld\+json">\s*(.*?)\s*</script>',
        html,
        flags=re.DOTALL,
    )
    assert ld_match is not None
    ld_obj = json.loads(ld_match.group(1))
    assert ld_obj["@context"] == "https://schema.org"

    # 校验 catalog.json 为纯机器 JSON，无自然语言声明污染
    catalog_raw = data["previews"]["catalog_json"]
    catalog_obj = json.loads(catalog_raw)
    assert catalog_obj["enterprise_count"] == 1
    assert catalog_obj["enterprises"][0]["slug"] == "senda"
    assert len(catalog_obj["enterprises"][0]["products_and_specs"]) >= 8
    assert "人工智能生成合成内容标识办法" not in catalog_raw

    # 校验 sitemap.xml / robots.txt / profile.md / llms.txt 落盘及语法
    sitemap_root = ET.fromstring(data["previews"]["sitemap_xml"])
    assert "senda" in ET.tostring(sitemap_root, encoding="unicode")
    assert "Bytespider" in data["previews"]["robots_txt"]
    assert "Baiduspider" in data["previews"]["robots_txt"]
    assert "SD-301" in data["previews"]["markdown"]
    assert (dist_dir / "diatomite" / "senda" / "index.html").exists()
    assert (dist_dir / "diatomite" / "senda" / "profile.md").exists()


# ==============================================================================
# 3. 停费降级（剥离联系钩子与参数表）与停费下线（物理删除 + 410 Gone）
# ==============================================================================


def test_degraded_strips_contact_hook_and_specs_and_offline_writes_410(
    isolated_env: tuple[TestClient, sessionmaker, Path],
) -> None:
    """停费降级必须剥离 contact_hook 与参数并移出 catalog.json；下线必须删目录并写 410。"""
    client, SessionLocal, dist_dir = isolated_env
    ws_id = client.post(
        "/api/v1/workspaces",
        json={
            "name": "森大硅藻土",
            "industry_pack": "diatomite",
            "tier": "managed",
            "contact_hook": {"phone": "13900008888", "wechat": "senda_wx"},
        },
    ).json()["data"]["id"]
    _seed_verified_facts(SessionLocal, ws_id, count=10)

    # 先上线
    assert client.post(
        f"/api/v1/workspaces/{ws_id}/directory/compile",
        json={"slug": "senda", "status": "online"},
    ).status_code == 200

    # 1. 停费降级 degraded
    deg_data = client.post(
        f"/api/v1/workspaces/{ws_id}/directory/compile",
        json={"status": "degraded"},
    ).json()["data"]
    assert deg_data["status"] == "degraded"
    assert deg_data["is_indexable"] is False

    deg_html = deg_data["previews"]["html"]
    deg_md = deg_data["previews"]["markdown"]
    assert "森大硅藻土" in deg_html
    assert "广东省东莞市" in deg_html  # 保留基础公开概况
    assert "13900008888" not in deg_html
    assert "senda_wx" not in deg_html
    assert "SD-301" not in deg_html
    assert "13900008888" not in deg_md
    assert "SD-301" not in deg_md
    assert "senda" not in deg_data["previews"]["sitemap_xml"]
    catalog_deg = json.loads(deg_data["previews"]["catalog_json"])
    assert catalog_deg["enterprise_count"] == 0

    # 2. 停费下线 offline
    off_data = client.post(
        f"/api/v1/workspaces/{ws_id}/directory/compile",
        json={"status": "offline"},
    ).json()["data"]
    assert off_data["status"] == "offline"
    assert off_data["page_files_exist"] is False
    assert not (dist_dir / "diatomite" / "senda").exists()
    assert "location ^~ /diatomite/senda/ { return 410; }" in off_data["previews"]["nginx_gone_conf"]


# ==============================================================================
# 4. 索引提交清单持久化 & 多租户硬隔离
# ==============================================================================


def test_index_submissions_checklist_and_multitenant_isolation(
    isolated_env: tuple[TestClient, sessionmaker, Path],
) -> None:
    """验证站长索引提交勾选持久化和 slug 跨工作区防冲突保护。"""
    client, _, _ = isolated_env
    ws_a = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    ws_b = client.post(
        "/api/v1/workspaces",
        json={"name": "同业客户B", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    client.post(
        f"/api/v1/workspaces/{ws_a}/directory/compile",
        json={"slug": "senda-unique", "status": "online"},
    )
    # 相同行业相同 slug 必须拦截
    conflict_resp = client.post(
        f"/api/v1/workspaces/{ws_b}/directory/compile",
        json={"slug": "senda-unique", "status": "online"},
    )
    assert conflict_resp.status_code == 400

    # 勾选百度站长已提交
    sub_resp = client.patch(
        f"/api/v1/workspaces/{ws_a}/directory/index-submissions",
        json={"platform_key": "baidu", "submitted": True},
    )
    assert sub_resp.status_code == 200
    assert sub_resp.json()["data"]["index_submissions"]["baidu"]["submitted"] is True
    assert sub_resp.json()["data"]["index_submissions"]["baidu"]["submitted_at"] is not None
