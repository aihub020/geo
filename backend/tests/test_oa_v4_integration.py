"""OA V4 前后台打通接口与纯函数单元测试（零在线付费调用）。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import get_config_bundle, resolve_project_path
from app.main import app
from app.metrics.oa_dashboard import (
    DEFAULT_ENABLED_CHANNELS,
    build_channel_health_cards,
    build_oa_weekly_todos,
    compute_bayesian_feedback_weights,
    normalize_enabled_channels,
)


def test_oa_dashboard_pure_functions() -> None:
    """验证弹性渠道归一化、智能待办推导与贝叶斯权重进化纯函数。"""
    assert normalize_enabled_channels(None) == list(DEFAULT_ENABLED_CHANNELS)
    assert normalize_enabled_channels(["website", "invalid_ch", "website", "zhihu"]) == [
        "website",
        "zhihu",
    ]

    cards = build_channel_health_cards(
        enabled_channels=["website", "subsite"],
        audit_scores={"website": {"score": 78.4, "issue_count": 1}},
        ai_recommend_pct=0.42,
        directory_status="online",
    )
    assert [c["channel_id"] for c in cards] == ["website", "subsite"]
    assert cards[0]["score"] == 78
    assert cards[1]["score"] == 88

    todos = build_oa_weekly_todos(
        verified_fact_count=0,
        audit_count=0,
        completed_run_count=0,
        hallucination_count=2,
        expiring_cert_count=1,
        directory_online=False,
        action_log_count=0,
        sla_breach_count=3,
        question_count=4,
    )
    assert todos[0]["id"] == "todo-hallucination"
    assert any(t["id"] == "todo-cert-expiry" for t in todos)
    assert any(t["id"] == "todo-inquiry-sla" for t in todos)

    weights = compute_bayesian_feedback_weights(
        [
            {"channel": "AI领样暗号", "inquiries": 10, "converted": 5, "ai_inquiries": 10},
            {"channel": "1688店铺", "inquiries": 20, "converted": 1, "ai_inquiries": 2},
        ]
    )
    assert len(weights) == 2
    assert weights[0]["channel"] == "AI领样暗号"
    assert weights[0]["weight_multiplier"] > weights[1]["weight_multiplier"]


def test_oa_endpoints_and_channel_linkage(tmp_path: Path) -> None:
    """验证工作区弹性渠道配置、OA 首页聚合接口及全局禁用词更新接口。"""
    client = TestClient(app)
    ws_resp = client.post(
        "/api/v1/workspaces",
        json={
            "name": "OA联调测试企业-森大",
            "industry_pack": "diatomite",
            "tier": "audit",
            "is_exclusive": False,
        },
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["data"]["id"]

    try:
        # 1. 更新弹性渠道开关为仅 3 项
        ch_resp = client.patch(
            f"/api/v1/workspaces/{ws_id}/channels",
            json={"enabled_channels": ["website", "ai_platforms", "subsite"]},
        )
        assert ch_resp.status_code == 200
        assert ch_resp.json()["data"]["whitelabel_config"]["enabled_channels"] == [
            "website",
            "ai_platforms",
            "subsite",
        ]

        # 2. OA 首页接口应仅返回启用的 3 项渠道健康卡
        home_resp = client.get(f"/api/v1/workspaces/{ws_id}/oa-home")
        assert home_resp.status_code == 200
        home_data = home_resp.json()["data"]
        assert home_data["enabled_channels"] == ["website", "ai_platforms", "subsite"]
        assert [c["channel_id"] for c in home_data["channel_health"]] == [
            "website",
            "ai_platforms",
            "subsite",
        ]
        assert len(home_data["weekly_todos"]) >= 5

        # 3. 超管控制塔概览与禁用词更新（测试后自动还原，不污染仓库配置）
        adm_resp = client.get("/api/v1/system/admin-overview")
        assert adm_resp.status_code == 200
        orig_words = list(adm_resp.json()["data"]["banned_words"])

        try:
            put_resp = client.put(
                "/api/v1/system/banned-words",
                json={"words": [*orig_words, "测试临时绝对词"]},
            )
            assert put_resp.status_code == 200
            assert "测试临时绝对词" in put_resp.json()["data"]["banned_words"]
        finally:
            client.put("/api/v1/system/banned-words", json={"words": orig_words})
            bundle = get_config_bundle()
            assert resolve_project_path(bundle.settings.paths.banned_words_file).exists()
    finally:
        client.delete(f"/api/v1/workspaces/{ws_id}")
