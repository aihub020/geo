"""整改包 5 自动化测试：无手册 3 分钟建档、一源四态同源编译、国产平替矩阵、采购意向三级漏斗与双主力通道。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.db import create_db_engine, get_db
from app.main import create_app
from app.metrics.quadrant import score_purchase_intent_funnel


def _make_alembic_config(db_path: Path) -> Config:
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def client_env(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "t_pack5.db"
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
        yield client
    engine.dispose()


def test_purchase_intent_three_tier_funnel() -> None:
    """验证采购意向三级漏斗准确区分黄金寻源词、白银总工选型词与科普废词。"""
    gold = score_purchase_intent_funnel("精酿啤酒过滤用食品级硅藻土源头厂家哪家靠谱，支持寄样吗？")
    silver = score_purchase_intent_funnel("压滤机预涂出现滤液浑浊、压差上升快怎么解决？")
    waste = score_purchase_intent_funnel("硅藻土是什么成分？它的形成历史是怎样的？")

    assert gold["tier"] == "tier1_gold" and gold["intent_score"] >= 0.85
    assert silver["tier"] == "tier2_silver" and 0.55 <= silver["intent_score"] <= 0.84
    assert waste["tier"] == "tier3_waste" and waste["intent_score"] <= 0.35


def test_quick_onboard_and_omni_pack_and_comparison_matrix(client_env: TestClient) -> None:
    """端到端验证：无 PDF 手册 3 分钟建档 → 一源四态同源编译 → 国产平替矩阵，全部自动通过合规闸门。"""
    ws_id = client_env.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    # 1. 无 PDF 3 分钟快速建档
    onboard_resp = client_env.post(
        f"/api/v1/workspaces/{ws_id}/facts/quick-onboard",
        json={
            "origin_region": "吉林临江矿区 + 广东东莞华南仓",
            "models": [
                {
                    "model_name": "SD-900",
                    "spec_summary": "精酿啤酒专用助熔煅烧硅藻土",
                    "params": [{"attribute": "白度", "value": "90", "unit": "%"}],
                }
            ],
            "applications": ["精酿啤酒过滤", "食用油脱色过滤"],
            "certifications": ["SC食品生产许可证", "ISO9001质量体系"],
            "highlights": ["自有精选矿源，批次稳定"],
            "auto_verify": True,
        },
    )
    assert onboard_resp.status_code == 201
    ob_data = onboard_resp.json()["data"]
    assert ob_data["created_count"] >= 6
    assert ob_data["status"] == "draft"
    # 人工核验签收后，状态流转为 verified 并记录操作人与签收时间
    for item in ob_data["items"]:
        verify_resp = client_env.patch(
            f"/api/v1/workspaces/{ws_id}/facts/{item['id']}",
            json={"status": "verified", "signed_by": "测试核验员"},
        )
        assert verify_resp.status_code == 200
        v_data = verify_resp.json()["data"]
        assert v_data["status"] == "verified"
        assert v_data["signed_by"] == "测试核验员"
        assert v_data["signed_at"] is not None

    # 2. 一源四态同源编译（爱采购 / 公众号 / 知乎 / 抖音口播）
    omni_resp = client_env.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate-omni-pack",
        json={"topic_focus": "精酿啤酒过滤"},
    )
    assert omni_resp.status_code == 200
    omni_data = omni_resp.json()["data"]
    assert omni_data["generated_count"] == 4
    keys = {it["channel_key"] for it in omni_data["items"]}
    assert keys == {
        "b2b_spec_table",
        "wechat_deep_article",
        "zhihu_troubleshooting_qa",
        "douyin_asr_script",
    }
    assert all(it["asset"]["status"] == "ready" for it in omni_data["items"])

    # 3. 国产平替进口牌号对标矩阵
    mat_resp = client_env.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate-comparison-matrix",
        json={
            "domestic_model": "SD-900",
            "import_benchmark": "Celite 545",
            "application": "精酿啤酒过滤",
        },
    )
    assert mat_resp.status_code == 200
    mat_asset = mat_resp.json()["data"]["asset"]
    assert mat_asset["status"] == "ready"
    assert "Celite 545" in mat_asset["content"]
    assert "SD-900" in mat_asset["content"]


def test_dashscope_deepseek_channels_loaded_in_config() -> None:
    """验证 channels.yaml 已正确加载百炼托管版 DeepSeek-V3 / DeepSeek-R1 联网通道配置。"""
    bundle = get_config_bundle()
    ch_keys = {c.channel_key for c in bundle.channels.channels}
    assert "dashscope_deepseek_v3_search" in ch_keys
    assert "dashscope_deepseek_r1_search" in ch_keys
