"""系统管理总后台配置原子读写与企业知识库升级单测。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import get_config_bundle, resolve_project_path
from app.db.models import AssetStatus, AssetType, GeneratedAsset
from app.db.session import get_session_factory


def _create_ws(client: TestClient, name: str = "测试流体装备有限公司") -> str:
    resp = client.post(
        "/api/v1/workspaces",
        json={
            "name": name,
            "industry_pack": "diatomite",
            "tier": "audit",
            "is_exclusive": False,
            "exclusive_scope": {"products": [], "regions": []},
            "contact_hook": {"website": "https://example.com"},
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]["id"]


def test_system_admin_ai_rules_and_paid_ai_roundtrip(isolated_client: TestClient) -> None:
    client = isolated_client
    settings_path = resolve_project_path("config/settings.yaml")
    orig_settings = settings_path.read_text(encoding="utf-8")
    try:
        r_get = client.get("/api/v1/system/ai-rules")
        assert r_get.status_code == 200
        rules = r_get.json()["data"]
        assert len(rules["platforms"]) >= 6
        assert "gold" in rules["intent_keywords"]

        # 持久化切换付费开关再恢复
        r_paid = client.put(
            "/api/v1/system/paid-ai",
            json={"allow_paid_ai": True, "monthly_budget_default_cny": 500.0},
        )
        assert r_paid.status_code == 200
        assert r_paid.json()["data"]["allow_paid_ai"] is True
        assert get_config_bundle().settings.budget.allow_paid_ai is True

        # 更新四象限阈值与无效词黑名单
        thresholds = dict(rules["quadrant_thresholds"])
        thresholds["visibility_mid"] = 0.35
        r_put = client.put(
            "/api/v1/system/ai-rules",
            json={"quadrant_thresholds": thresholds, "invalid_keywords": ["招聘", "股票代码"]},
        )
        assert r_put.status_code == 200
        assert r_put.json()["data"]["quadrant_thresholds"]["visibility_mid"] == 0.35
    finally:
        settings_path.write_text(orig_settings, encoding="utf-8")
        get_config_bundle.cache_clear()


def test_system_admin_channel_update_and_industry_packs(isolated_client: TestClient) -> None:
    client = isolated_client
    channels_path = resolve_project_path("config/channels.yaml")
    orig_channels = channels_path.read_text(encoding="utf-8")
    try:
        r_packs = client.get("/api/v1/system/industry-packs")
        assert r_packs.status_code == 200
        assert any(p["pack_id"] == "diatomite" for p in r_packs.json()["data"])

        r_ch = client.put(
            "/api/v1/system/channels/dashscope_deepseek_free",
            json={"estimated_unit_cost_cny": 0.002},
        )
        assert r_ch.status_code == 200
        assert r_ch.json()["data"]["estimated_unit_cost_cny"] == 0.002
    finally:
        channels_path.write_text(orig_channels, encoding="utf-8")
        get_config_bundle.cache_clear()


def test_knowledge_base_chunks_vague_block_stale_asset_and_client_confirm(isolated_client: TestClient) -> None:
    client = isolated_client
    ws_id = _create_ws(client, "华东精密泵阀有限公司")

    # 1. 上传并分段解析通用工业 TXT 文档（含价格、通用认证、案例）
    doc_bytes = (
        "产品手册\n"
        "泵体材质：316L不锈钢\n"
        "参考报价：12000-18000元/台\n"
        "认证标准：ISO 9001 有效期至 2027-12-31\n"
        "典型案例：某大型石化企业耐酸输送泵稳定运行3年零泄漏。\n"
    ).encode("utf-8")
    up = client.post(
        f"/api/v1/workspaces/{ws_id}/documents/upload",
        files={"file": ("pump_catalog.txt", doc_bytes, "text/plain")},
    )
    assert up.status_code == 201, up.text
    doc_id = up.json()["data"]["document"]["id"]

    parsed = client.post(f"/api/v1/documents/{doc_id}/parse", json={"workspace_id": ws_id, "run_async": False})
    assert parsed.status_code == 200, parsed.text
    assert parsed.json()["data"]["extracted_count"] >= 2

    chunks_resp = client.get(f"/api/v1/workspaces/{ws_id}/documents/{doc_id}/chunks")
    assert chunks_resp.status_code == 200
    assert len(chunks_resp.json()["data"]["chunks"]) >= 4

    # 2. 模糊词与违禁词拦截（含“高品质 / 第一 / 最好”组合）
    vague_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/facts",
        json={"category": "product_spec", "subject": "P-100", "attribute": "质量", "raw_value": "高品质", "status": "verified"},
    )
    assert vague_resp.status_code == 400

    vague_combo = client.post(
        f"/api/v1/workspaces/{ws_id}/facts",
        json={"category": "product_spec", "subject": "高品质", "attribute": "第一", "raw_value": "最好", "status": "verified"},
    )
    assert vague_combo.status_code == 400

    # 3. 录入不适用场景与正常参数，并验证关联文章自动标红
    unsuitable_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/facts",
        json={"category": "unsuitable_scene", "subject": "P-100", "attribute": "不适用工况", "raw_value": "不适用于强氢氟酸介质", "status": "verified"},
    )
    assert unsuitable_resp.status_code == 201

    spec_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/facts",
        json={"category": "product_spec", "subject": "P-100", "attribute": "额定流量", "raw_value": "50 m3/h", "status": "verified"},
    )
    assert spec_resp.status_code == 201
    fact_id = spec_resp.json()["data"]["id"]

    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        asset = GeneratedAsset(
            workspace_id=ws_id,
            asset_type=AssetType.ARTICLE,
            template_version="v1",
            fact_card_ids=[fact_id],
            status=AssetStatus.PUBLISHED,
            compliance_report={"passed": True},
        )
        db.add(asset)
        db.commit()
        asset_id = asset.id

    upd = client.patch(f"/api/v1/workspaces/{ws_id}/facts/{fact_id}", json={"raw_value": "55 m3/h"})
    assert upd.status_code == 200

    SessionFactory = get_session_factory()
    with SessionFactory() as db:
        refreshed_asset = db.get(GeneratedAsset, asset_id)
        assert refreshed_asset is not None
        assert (refreshed_asset.compliance_report or {}).get("stale_fact_warning") is True

    # 4. 冲突与缺口提醒表 + 客户免密勾对错确认
    audit_resp = client.get(f"/api/v1/workspaces/{ws_id}/facts/conflict-gap-audit")
    assert audit_resp.status_code == 200
    assert "conflicts" in audit_resp.json()["data"]
    assert "gaps" in audit_resp.json()["data"]

    confirm_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/facts/{fact_id}/client-confirm",
        json={"action": "confirm", "signed_by": "张总"},
    )
    assert confirm_resp.status_code == 200
    assert confirm_resp.json()["data"]["status"] == "client_signed"
