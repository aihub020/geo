"""T-07 核心测试：MDE 提示、OQ-01 有效样本过滤、通道健康监控、预算闸门与不可变存证（全离线零付费）。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db import create_db_engine, get_db
from app.db.models import AnswerRecord, MonitoringRun
from app.main import create_app
from app.metrics.sampling import (
    calculate_mde,
    evaluate_answer_validity,
    evaluate_channel_health,
)


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def isolated_env(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    db_path = tmp_path / "t07_geo.db"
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
        yield client, TestingSessionLocal
    engine.dispose()


# ==============================================================================
# 1. 纯函数边界测试（MDE / OQ-01 有效样本过滤 / 通道健康监控）
# ==============================================================================


def test_mde_validity_and_channel_health_pure_functions() -> None:
    """验证 MDE 样本评估、OQ-01 6+1 有效样本过滤及通道骤降 >30% 告警。"""
    # 1. MDE：小样本 trend_only，大样本检出更精细变化
    small_mde = calculate_mde(n_questions=12, baseline_rate=0.20, alpha=0.05, power=0.80)
    large_mde = calculate_mde(n_questions=200, baseline_rate=0.20, alpha=0.05, power=0.80)
    assert small_mde["adequacy"] == "trend_only"
    assert small_mde["mde_abs"] is not None and small_mde["mde_abs"] > 0.25
    assert large_mde["mde_abs"] is not None and large_mde["mde_abs"] < small_mde["mde_abs"]
    assert large_mde["adequacy"] in {"moderate", "strong"}

    # 2. OQ-01 有效样本过滤（6 条件 + min_answer_chars=20）
    cfg = get_config_bundle().settings.sampling
    valid_text = "硅藻土助滤剂选型应优先关注渗透率（Darcy）、中位径微米值及食品级酸溶铁指标。"
    ok, reason = evaluate_answer_validity(
        success=True,
        answer_text=valid_text,
        require_search=True,
        search_triggered=True,
        is_question_in_frozen_set=True,
        fingerprint_matches=True,
        run_suspected_outage=False,
        min_answer_chars=cfg.min_answer_chars,
        refusal_keywords=cfg.refusal_keywords,
    )
    assert ok is True and reason is None

    # 低于 20 字视为废样本
    ok_short, reason_short = evaluate_answer_validity(
        success=True,
        answer_text="硅藻土还行",
        require_search=False,
        search_triggered=False,
        is_question_in_frozen_set=True,
        fingerprint_matches=True,
        run_suspected_outage=False,
        min_answer_chars=cfg.min_answer_chars,
        refusal_keywords=cfg.refusal_keywords,
    )
    assert ok_short is False and reason_short == "empty_or_too_short"

    # 拒答词与要求联网却未联网均拦截
    ok_refusal, reason_refusal = evaluate_answer_validity(
        success=True,
        answer_text="抱歉，我无法回答涉及该企业商业机密的具体产品参数对比问题。",
        require_search=True,
        search_triggered=True,
        is_question_in_frozen_set=True,
        fingerprint_matches=True,
        run_suspected_outage=False,
        min_answer_chars=cfg.min_answer_chars,
        refusal_keywords=cfg.refusal_keywords,
    )
    assert ok_refusal is False and reason_refusal == "refusal_detected"

    ok_no_search, reason_no_search = evaluate_answer_validity(
        success=True,
        answer_text=valid_text,
        require_search=True,
        search_triggered=False,
        is_question_in_frozen_set=True,
        fingerprint_matches=True,
        run_suspected_outage=False,
        min_answer_chars=cfg.min_answer_chars,
        refusal_keywords=cfg.refusal_keywords,
    )
    assert ok_no_search is False and reason_no_search == "search_not_triggered"

    # 3. 通道健康度骤降 > 30% 触发 suspected_outage
    health_res = evaluate_channel_health(
        current_metrics={"success_rate": 0.90, "search_trigger_rate": 0.40, "avg_citations": 1.0},
        previous_metrics={"success_rate": 1.00, "search_trigger_rate": 1.00, "avg_citations": 5.0},
        drop_threshold=0.30,
    )
    assert health_res["is_suspected_outage"] is True
    assert len(health_res["drop_reasons"]) >= 1


# ==============================================================================
# 2. 端到端链路测试（Mock 采样 -> 存证 -> 健康骤降 -> 预算闸门 -> 租户隔离）
# ==============================================================================


def _prepare_frozen_question_set(client: TestClient, workspace_id: str) -> str:
    mine = client.post(
        f"/api/v1/workspaces/{workspace_id}/questions/mine",
        json={
            "include_inquiries": False,
            "sales_form_texts": [
                "啤酒澄清过滤应该选多大渗透率的硅藻土助滤剂？",
                "食用油脱色用硅藻土的粒度与白度标准怎么要求？",
                "食品级硅藻土酸溶铁指标超标怎么解决？",
                "国内生产医药过滤级硅藻土的靠谱厂家有哪些？",
            ],
            "expand_from_pack": False,
        },
    )
    assert mine.status_code == 200
    items = mine.json()["data"]["items"]
    assert len(items) == 4

    freeze = client.post(
        f"/api/v1/workspaces/{workspace_id}/question-sets/freeze",
        json={
            "version_tag": "v1.0-t07",
            "items": [
                {"question_id": items[0]["id"], "group": "treatment"},
                {"question_id": items[1]["id"], "group": "treatment"},
                {"question_id": items[2]["id"], "group": "treatment"},
                {"question_id": items[3]["id"], "group": "control"},
            ],
        },
    )
    assert freeze.status_code == 201
    return freeze.json()["data"]["id"]


def test_runs_budget_gate_outage_detection_and_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.providers.ai.registry import MockAIProvider
    from app.services import run_service

    client, SessionLocal = isolated_env
    outage_flag = {"on": False}
    monkeypatch.setattr(
        run_service,
        "get_provider",
        lambda ch_cfg: MockAIProvider(ch_cfg, simulate_outage=outage_flag["on"]),
    )

    # 1. 建「森大硅藻土」与隔离工作区
    ws1 = client.post(
        "/api/v1/workspaces",
        json={
            "name": "森大硅藻土",
            "industry_pack": "diatomite",
            "tier": "managed",
            "monthly_budget_cny": 1.00,
        },
    ).json()["data"]
    ws1_id = ws1["id"]

    ws2 = client.post(
        "/api/v1/workspaces",
        json={"name": "隔离客户B", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]
    ws2_id = ws2["id"]

    qs_id = _prepare_frozen_question_set(client, ws1_id)

    # 2. 通道同步查询
    ch_resp = client.get("/api/v1/channels")
    assert ch_resp.status_code == 200
    channels = ch_resp.json()["data"]
    assert any(c["channel_key"] == "dashscope_qwen_search" for c in channels)

    # 3. 发起前预估费用与 MDE
    est_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/runs/estimate",
        json={
            "question_set_id": qs_id,
            "channel_key": "dashscope_qwen_search",
            "repeats": 2,
        },
    )
    assert est_resp.status_code == 200
    est = est_resp.json()["data"]
    assert est["total_calls"] == 8
    assert est["would_exceed_budget"] is False
    assert est["mde_snapshot"]["n_questions"] == 4

    # 4. 未二次确认发起实测必须被拦截（绝不误扣费）
    live_guard = client.post(
        f"/api/v1/workspaces/{ws1_id}/runs",
        json={
            "question_set_id": qs_id,
            "channel_key": "dashscope_qwen_search",
            "run_type": "baseline",
            "repeats": 1,
            "confirm_live_cost": False,
        },
    )
    assert live_guard.status_code == 400

    # 5. 通过 pytest 内存注入 MockAIProvider 正常执行一轮（4 题 × 2 次 = 8 条不可变存证 + 引用入库 + 实际费用回写）
    run_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/runs",
        json={
            "question_set_id": qs_id,
            "channel_key": "dashscope_deepseek_v3_search",
            "run_type": "baseline",
            "repeats": 2,
            "confirm_live_cost": True,
        },
    )
    assert run_resp.status_code == 201
    run_data = run_resp.json()["data"]
    assert run_data["status"] == "completed"
    assert run_data["actual_cost_cny"] > 0

    detail_resp = client.get(f"/api/v1/workspaces/{ws1_id}/runs/{run_data['id']}")
    assert detail_resp.status_code == 200
    records = detail_resp.json()["data"]["answer_records"]
    assert len(records) == 8
    assert all(r["is_valid"] is True and len(r["citations"]) >= 1 for r in records)

    # 验证 answer_records 不可变保护未被破坏
    with SessionLocal() as db:
        first_rec = db.query(AnswerRecord).filter(AnswerRecord.run_id == run_data["id"]).first()
        assert first_rec is not None
        first_rec.answer_text = "tampered"
        with pytest.raises(AppError) as exc_info:
            db.commit()
        assert exc_info.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
        db.rollback()

    # 6. 模拟同通道第二次采样发生故障 -> 自动标记 suspected_outage
    outage_flag["on"] = True
    outage_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/runs",
        json={
            "question_set_id": qs_id,
            "channel_key": "dashscope_qwen_search",
            "run_type": "retest",
            "repeats": 1,
            "confirm_live_cost": True,
        },
    )
    outage_flag["on"] = False
    assert outage_resp.status_code == 201
    assert outage_resp.json()["data"]["status"] == "suspected_outage"

    # 7. 将月预算调低触发预算闸门 -> 拦截并写 budget_rejected 留痕
    client.patch(
        f"/api/v1/workspaces/{ws1_id}",
        json={"monthly_budget_cny": 0.02},
    )
    rejected_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/runs",
        json={
            "question_set_id": qs_id,
            "channel_key": "dashscope_deepseek_v3_search",
            "run_type": "retest",
            "repeats": 5,
            "confirm_live_cost": True,
        },
    )
    assert rejected_resp.status_code == 400
    assert rejected_resp.json()["code"] == int(ErrorCode.BUDGET_EXCEEDED)

    with SessionLocal() as db:
        rejected_rows = (
            db.query(MonitoringRun)
            .filter(
                MonitoringRun.workspace_id == ws1_id,
                MonitoringRun.status == "budget_rejected",
            )
            .all()
        )
        assert len(rejected_rows) == 1

    # 8. 验证多租户硬隔离：ws2 无法看到或读取 ws1 的批次和预算消耗
    ws2_runs = client.get(f"/api/v1/workspaces/{ws2_id}/runs").json()["data"]
    assert ws2_runs == []
    cross_detail = client.get(f"/api/v1/workspaces/{ws2_id}/runs/{run_data['id']}")
    assert cross_detail.status_code == 404
