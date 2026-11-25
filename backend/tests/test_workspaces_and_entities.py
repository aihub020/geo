"""T-03 核心测试：工作区 CRUD、行业包查询、实体多租户硬隔离、标杆一键导入与排他冲突检测。"""

from collections.abc import Generator
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import ErrorCode
from app.db import create_db_engine, get_db
from app.main import create_app


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def api_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """为每个测试创建独立临时 SQLite 库并注入 FastAPI get_db 依赖。"""
    db_path = tmp_path / "t03_api.db"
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
        yield client

    app.dependency_overrides.clear()
    engine.dispose()


def test_industry_packs_query(api_client: TestClient) -> None:
    """验证行业包列表与硅藻土详情接口正确读取 pack.yaml，不存在时返回 404。"""
    resp = api_client.get("/api/v1/industry-packs")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    packs = {item["pack_id"]: item for item in body["data"]}
    assert "diatomite" in packs
    assert packs["diatomite"]["benchmark_enterprise"]["brand_name"] == "森大硅藻土"

    detail_resp = api_client.get("/api/v1/industry-packs/diatomite")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["data"]["name"] == "硅藻土及非金属矿物材料"

    missing_resp = api_client.get("/api/v1/industry-packs/nonexistent_pack")
    assert missing_resp.status_code == 404
    assert missing_resp.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND


def test_workspace_crud_and_validation(api_client: TestClient) -> None:
    """验证工作区 CRUD、默认预算读配置、联系钩子保存及非法行业包拦截。"""
    default_budget = get_config_bundle().settings.budget.monthly_default_cny

    # 1. 非法行业包必须拦截
    bad_resp = api_client.post(
        "/api/v1/workspaces",
        json={"name": "无效行业客户", "industry_pack": "unknown_pack"},
    )
    assert bad_resp.status_code == 400
    assert bad_resp.json()["code"] == ErrorCode.VALIDATION_ERROR

    # 2. 创建工作区（不传月预算时自动采用配置默认值）
    create_resp = api_client.post(
        "/api/v1/workspaces",
        json={
            "name": "森大硅藻土内测区",
            "industry_pack": "diatomite",
            "tier": "managed",
            "is_exclusive": False,
            "exclusive_scope": {
                "products": ["硅藻土助滤剂", " 食品级硅藻土 ", "硅藻土助滤剂"],
                "regions": ["华南", "吉林"],
            },
            "contact_hook": {
                "contact_name": "张工",
                "phone": "400-111-2222",
                "wechat": "senda_geo",
            },
        },
    )
    assert create_resp.status_code == 201
    ws = create_resp.json()["data"]
    assert float(ws["monthly_budget_cny"]) == pytest.approx(default_budget)
    assert ws["exclusive_scope"]["products"] == ["硅藻土助滤剂", "食品级硅藻土"]
    assert ws["contact_hook"]["wechat"] == "senda_geo"

    ws_id = ws["id"]

    # 3. 列表与详情查询
    list_resp = api_client.get("/api/v1/workspaces")
    assert list_resp.status_code == 200
    assert len(list_resp.json()["data"]) == 1

    get_resp = api_client.get(f"/api/v1/workspaces/{ws_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["data"]["name"] == "森大硅藻土内测区"

    # 4. 更新工作区（开启排他与调整预算）
    patch_resp = api_client.patch(
        f"/api/v1/workspaces/{ws_id}",
        json={"tier": "exclusive", "is_exclusive": True, "monthly_budget_cny": 880.5},
    )
    assert patch_resp.status_code == 200
    patched = patch_resp.json()["data"]
    assert patched["is_exclusive"] is True
    assert patched["tier"] == "exclusive"
    assert float(patched["monthly_budget_cny"]) == pytest.approx(880.5)

    # 5. 删除工作区
    del_resp = api_client.delete(f"/api/v1/workspaces/{ws_id}")
    assert del_resp.status_code == 200
    assert api_client.get(f"/api/v1/workspaces/{ws_id}").status_code == 404


def test_exclusive_conflict_detection_boundaries(api_client: TestClient) -> None:
    """验证排他冲突检测全部边界：品类交集、地域交集、未勾选排他与全国兜底。"""
    ws_a = api_client.post(
        "/api/v1/workspaces",
        json={
            "name": "客户A-森大硅藻土",
            "industry_pack": "diatomite",
            "tier": "audit",
            "is_exclusive": False,
            "exclusive_scope": {"products": ["硅藻土助滤剂"], "regions": ["华南"]},
        },
    ).json()["data"]

    ws_b = api_client.post(
        "/api/v1/workspaces",
        json={
            "name": "客户B-同业助滤剂厂",
            "industry_pack": "diatomite",
            "tier": "audit",
            "is_exclusive": False,
            "exclusive_scope": {"products": ["硅藻土助滤剂", "煅烧硅藻土"], "regions": ["华南"]},
        },
    ).json()["data"]

    # 1. 双方均未勾选排他 -> 无冲突
    r1 = api_client.get(f"/api/v1/workspaces/{ws_a['id']}/conflict-check").json()["data"]
    assert r1["has_conflict"] is False
    assert r1["conflicts"] == []

    # 2. 客户 B 勾选排他 + 品类与地域重叠 -> 双方检测均触发冲突告警
    api_client.patch(
        f"/api/v1/workspaces/{ws_b['id']}",
        json={"tier": "exclusive", "is_exclusive": True},
    )
    r2_a = api_client.get(f"/api/v1/workspaces/{ws_a['id']}/conflict-check").json()["data"]
    assert r2_a["has_conflict"] is True
    assert len(r2_a["conflicts"]) == 1
    assert r2_a["conflicts"][0]["other_workspace_id"] == ws_b["id"]
    assert r2_a["conflicts"][0]["overlapping_products"] == ["硅藻土助滤剂"]
    assert r2_a["conflicts"][0]["overlapping_regions"] == ["华南"]

    r2_b = api_client.get(f"/api/v1/workspaces/{ws_b['id']}/conflict-check").json()["data"]
    assert r2_b["has_conflict"] is True

    # 3. 客户 A 地域改为东北（与华南互斥） -> 无冲突
    api_client.patch(
        f"/api/v1/workspaces/{ws_a['id']}",
        json={"exclusive_scope": {"products": ["硅藻土助滤剂"], "regions": ["东北"]}},
    )
    r3 = api_client.get(f"/api/v1/workspaces/{ws_a['id']}/conflict-check").json()["data"]
    assert r3["has_conflict"] is False

    # 4. 客户 A 地域清空（代表全国）但品类改为完全不同的「环保宠物猫砂」 -> 无冲突
    api_client.patch(
        f"/api/v1/workspaces/{ws_a['id']}",
        json={"exclusive_scope": {"products": ["环保宠物猫砂"], "regions": []}},
    )
    r4 = api_client.get(f"/api/v1/workspaces/{ws_a['id']}/conflict-check").json()["data"]
    assert r4["has_conflict"] is False

    # 5. 客户 A 地域为空（全国）且品类改为重叠的「硅藻土助滤剂」 -> 冲突且重叠地域包含「华南」
    api_client.patch(
        f"/api/v1/workspaces/{ws_a['id']}",
        json={"exclusive_scope": {"products": ["硅藻土助滤剂"], "regions": []}},
    )
    r5 = api_client.get(f"/api/v1/workspaces/{ws_a['id']}/conflict-check").json()["data"]
    assert r5["has_conflict"] is True
    assert r5["conflicts"][0]["overlapping_regions"] == ["华南"]


def test_entities_crud_and_multi_tenant_isolation(api_client: TestClient) -> None:
    """验证实体管理及跨工作区硬隔离（A 客户实体绝对不可被 B 客户读取或修改）。"""
    ws_a = api_client.post(
        "/api/v1/workspaces",
        json={"name": "工作区A-森大", "industry_pack": "diatomite"},
    ).json()["data"]
    ws_b = api_client.post(
        "/api/v1/workspaces",
        json={"name": "工作区B-其他客户", "industry_pack": "diatomite"},
    ).json()["data"]

    # 在工作区 A 创建我方实体「森大硅藻土」
    create_ent = api_client.post(
        f"/api/v1/workspaces/{ws_a['id']}/entities",
        json={
            "name": "森大硅藻土",
            "role": "self",
            "aliases": ["森大", "东莞市森大硅藻土材料有限公司"],
            "negative_aliases": ["同名贸易商"],
            "domains": ["senda.example.com"],
        },
    )
    assert create_ent.status_code == 201
    ent_a = create_ent.json()["data"]

    # 1. 工作区 B 列表为空，严禁串出工作区 A 的实体
    list_b = api_client.get(f"/api/v1/workspaces/{ws_b['id']}/entities").json()["data"]
    assert list_b == []

    # 2. 通过工作区 B 路由尝试修改或删除工作区 A 的实体，必须返回 404 拦截
    cross_patch = api_client.patch(
        f"/api/v1/workspaces/{ws_b['id']}/entities/{ent_a['id']}",
        json={"name": "越权篡改"},
    )
    assert cross_patch.status_code == 404
    assert cross_patch.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND

    cross_delete = api_client.delete(
        f"/api/v1/workspaces/{ws_b['id']}/entities/{ent_a['id']}"
    )
    assert cross_delete.status_code == 404
    assert cross_delete.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND

    # 3. 仍存在实体时删除工作区 A 应被保护拦截（409），删除实体后方可删除工作区
    blocked_ws_del = api_client.delete(f"/api/v1/workspaces/{ws_a['id']}")
    assert blocked_ws_del.status_code == 409

    ok_patch = api_client.patch(
        f"/api/v1/workspaces/{ws_a['id']}/entities/{ent_a['id']}",
        json={"domains": ["senda-diatomite.example.com"]},
    )
    assert ok_patch.status_code == 200
    assert ok_patch.json()["data"]["domains"] == ["senda-diatomite.example.com"]

    assert (
        api_client.delete(
            f"/api/v1/workspaces/{ws_a['id']}/entities/{ent_a['id']}"
        ).status_code
        == 200
    )
    assert api_client.delete(f"/api/v1/workspaces/{ws_a['id']}").status_code == 200


def test_bootstrap_benchmark_entities_idempotent(api_client: TestClient) -> None:
    """验证一键导入硅藻土标杆企业（森大硅藻土 + 5 家样本竞品）的正确性与幂等性。"""
    ws = api_client.post(
        "/api/v1/workspaces",
        json={"name": "森大标杆测试区", "industry_pack": "diatomite"},
    ).json()["data"]

    first = api_client.post(
        f"/api/v1/workspaces/{ws['id']}/entities/bootstrap-benchmark"
    )
    assert first.status_code == 200
    d1 = first.json()["data"]
    assert d1["benchmark_brand"] == "森大硅藻土"
    assert d1["created_count"] == 6
    assert d1["skipped_count"] == 0
    assert len(d1["entities"]) == 6

    self_entities = [e for e in d1["entities"] if e["role"] == "self"]
    assert len(self_entities) == 1
    assert self_entities[0]["name"] == "森大硅藻土"
    assert "东莞市森大硅藻土材料有限公司" in self_entities[0]["aliases"]
    assert "61790-53-2" in self_entities[0]["anchors"]["cas_numbers"]

    # 重复点击一键导入必须幂等跳过，不得产生重复实体
    second = api_client.post(
        f"/api/v1/workspaces/{ws['id']}/entities/bootstrap-benchmark"
    )
    assert second.status_code == 200
    d2 = second.json()["data"]
    assert d2["created_count"] == 0
    assert d2["skipped_count"] == 6
    assert len(d2["entities"]) == 6
