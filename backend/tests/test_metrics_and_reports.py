"""T-10 核心测试：可见度指标/Wilson/Bootstrap/一致性/DiD 纯函数 + 指纹漂移 + 体检报告导出。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.db import create_db_engine, get_db
from app.db.models import GeneratedAsset, MonitoringRun
from app.main import create_app
from app.metrics.visibility import (
    aggregate_source_battlemap,
    compute_api_app_consistency,
    compute_did_with_bootstrap,
    compute_visibility_metrics,
    question_bootstrap_ci,
    wilson_confidence_interval,
)


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def isolated_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    bundle = get_config_bundle()
    monkeypatch.setattr(bundle.settings.paths, "exports_dir", str(tmp_path / "exports"))

    db_path = tmp_path / "t10_geo.db"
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
# 1. 纯函数数学公式与边界验证
# ==============================================================================


def test_metrics_pure_functions_accuracy_and_bounds() -> None:
    """验证 Wilson 区间、Bootstrap 区间、加权可见度、一致性与 DiD 纯函数精度。"""
    # 1. Wilson 95% 区间（与标准公式 20/100 -> [0.1334, 0.2888] 对拍）
    lo, hi = wilson_confidence_interval(20, 100, alpha=0.05)
    assert 0.13 <= lo <= 0.14
    assert 0.28 <= hi <= 0.30
    assert wilson_confidence_interval(0, 0) == (0.0, 0.0)

    # 2. 问题级 Bootstrap 95% 区间（确定性可复现）
    b1 = question_bootstrap_ci([0.2, 0.4, 0.6, 0.8, 1.0], iters=1000, seed=42)
    b2 = question_bootstrap_ci([0.2, 0.4, 0.6, 0.8, 1.0], iters=1000, seed=42)
    assert b1 == b2
    assert 0.2 <= b1[0] <= 0.6 <= b1[1] <= 1.0

    # 3. 完整可见度指标（含位置加权、SoV、引用份额与事实准确率不含未覆盖）
    samples = [
        {
            "question_id": "q1",
            "is_mentioned": True,
            "has_self_citation": True,
            "is_recommended": True,
            "rank_position": 1,
            "stance": "positive",
            "total_entity_mentions_in_answer": 2,
            "self_citation_count": 1,
            "total_citation_count": 3,
            "consistent_claims": 2,
            "conflict_claims": 0,
        },
        {
            "question_id": "q2",
            "is_mentioned": True,
            "has_self_citation": False,
            "is_recommended": False,
            "rank_position": 2,
            "stance": "neutral",
            "total_entity_mentions_in_answer": 2,
            "self_citation_count": 0,
            "total_citation_count": 2,
            "consistent_claims": 1,
            "conflict_claims": 1,
        },
        {
            "question_id": "q3",
            "is_mentioned": False,
            "has_self_citation": True,
            "is_recommended": False,
            "rank_position": None,
            "stance": "neutral",
            "total_entity_mentions_in_answer": 1,
            "self_citation_count": 1,
            "total_citation_count": 5,
            "consistent_claims": 0,
            "conflict_claims": 0,
        },
    ]
    res = compute_visibility_metrics(samples, position_decay=0.90, bootstrap_iters=500)
    assert res["exposure_rate"] == 1.0  # E: 3/3
    assert res["mention_rate"] == round(2 / 3, 4)  # M: 2/3
    assert res["recommendation_rate"] == round(1 / 3, 4)  # R: 1/3
    assert res["exposure_rate"] >= res["mention_rate"] >= res["recommendation_rate"]
    # 加权可见度 = (1.0 + 0.9 + 0.0) / 3 = 0.6333
    assert res["weighted_visibility"] == round((1.0 + 0.9) / 3, 4)
    # 事实准确率 = 3 / (3 + 1) = 0.75
    assert res["fact_accuracy"] == 0.75
    assert res["share_of_voice"] == round(2 / 5, 4)
    assert res["citation_share"] == round(2 / 10, 4)

    # 4. API-C端一致性（threshold=0.50）
    cons = compute_api_app_consistency(
        {"q1": 0.60, "q2": 0.40, "q3": 0.80},
        {"q1": True, "q2": False, "q3": False},
        api_mention_threshold=0.50,
    )
    assert cons["compared_questions"] == 3
    assert cons["matched_questions"] == 2
    assert cons["consistency_rate"] == round(2 / 3, 4)

    # 5. 对照组 DiD 与独立 Bootstrap 95% 区间
    did = compute_did_with_bootstrap(
        treatment_deltas=[0.40, 0.50, 0.45, 0.55],
        control_deltas=[0.05, 0.0, 0.05],
        iters=500,
    )
    assert did["did_point"] > 0.40
    assert did["ci_95"][0] > 0.0
    assert did["is_statistically_positive"] is True

    # 6. 信源作战图汇总
    bm = aggregate_source_battlemap(
        [
            {"domain": "sohu.com", "platform_type": "media_and_associations", "is_self_owned": False},
            {"domain": "sohu.com", "platform_type": "media_and_associations", "is_self_owned": False},
            {"domain": "senda.com", "platform_type": "official", "is_self_owned": True},
        ]
    )
    assert bm["total_citations"] == 3
    assert bm["top_domains"][0]["domain"] == "sohu.com"


# ==============================================================================
# 2. 端到端链路测试（总览指标 + 指纹漂移 DiD 告警 + 快速/深度报告导出 + 隔离）
# ==============================================================================


def test_metrics_overview_diff_fingerprint_and_report_export(
    isolated_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, SessionLocal = isolated_env

    # 1. 建「森大硅藻土」与隔离工作区 B，初始化森大标杆实体
    ws1_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    client.post(f"/api/v1/workspaces/{ws1_id}/entities/bootstrap-benchmark")

    ws2_id = client.post(
        "/api/v1/workspaces",
        json={"name": "隔离客户B", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    # 2. 准备 4 题冻结考卷（3 实验 + 1 对照）
    q_items = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions/mine",
        json={
            "include_inquiries": False,
            "sales_form_texts": [
                "啤酒过滤用什么渗透率的硅藻土助滤剂？",
                "食品级硅藻土选型有什么国标要求？",
                "食用油脱色用助熔煅烧硅藻土怎么选？",
                "硅藻土功能填料在涂料中怎么用？",
            ],
            "expand_from_pack": False,
        },
    ).json()["data"]["items"]

    qs_id = client.post(
        f"/api/v1/workspaces/{ws1_id}/question-sets/freeze",
        json={
            "version_tag": "v1.0-t10",
            "items": [
                {"question_id": q_items[0]["id"], "group": "treatment"},
                {"question_id": q_items[1]["id"], "group": "treatment"},
                {"question_id": q_items[2]["id"], "group": "treatment"},
                {"question_id": q_items[3]["id"], "group": "control"},
            ],
        },
    ).json()["data"]["id"]

    # 3. 通过 pytest 内存注入 MockAIProvider 跑基线与复测两轮并全部执行判定
    from app.providers.ai.registry import MockAIProvider
    from app.services import citation_content_service, run_service

    monkeypatch.setattr(run_service, "get_provider", lambda ch_cfg: MockAIProvider(ch_cfg))
    monkeypatch.setattr(
        citation_content_service,
        "fetch_and_archive_citation",
        lambda db, wid, url, **kw: {
            "fetch_status": "unfetched",
            "reason": "test_offline",
            "final_url": url,
            "title": "",
            "text": "",
            "source_doc_id": None,
        },
    )
    run1_id = client.post(
        f"/api/v1/workspaces/{ws1_id}/runs",
        json={
            "question_set_id": qs_id,
            "channel_key": "dashscope_qwen_search",
            "run_type": "baseline",
            "repeats": 2,
            "confirm_live_cost": True,
        },
    ).json()["data"]["id"]
    run2_id = client.post(
        f"/api/v1/workspaces/{ws1_id}/runs",
        json={
            "question_set_id": qs_id,
            "channel_key": "dashscope_qwen_search",
            "run_type": "retest",
            "repeats": 2,
            "confirm_live_cost": True,
        },
    ).json()["data"]["id"]
    assert client.post(f"/api/v1/runs/{run1_id}/judge").status_code == 200
    assert client.post(f"/api/v1/runs/{run2_id}/judge").status_code == 200

    # 4. 补一轮 C 端校准并判定（验证 API-App 一致性计算）
    cal_id = client.post(
        f"/api/v1/workspaces/{ws1_id}/calibration/runs",
        json={"question_set_id": qs_id, "platform": "doubao_web", "questions_count": 4},
    ).json()["data"]["id"]
    for item in q_items:
        client.post(
            "/api/v1/calibration/capture",
            json={
                "workspace_id": ws1_id,
                "run_id": cal_id,
                "question_id": item["id"],
                "platform": "doubao_web",
                "answer_text": "实测回复建议考察森大硅藻土助滤剂产品与检测报告。",
            },
        )
    assert client.post(f"/api/v1/runs/{cal_id}/judge").status_code == 200

    # 5. 查询核心指标总览
    ov_resp = client.get(f"/api/v1/workspaces/{ws1_id}/metrics/overview?run_id={run2_id}")
    assert ov_resp.status_code == 200
    ov = ov_resp.json()["data"]
    assert ov["self_metrics"]["sample_count"] == 8
    assert ov["self_metrics"]["exposure_rate"] >= ov["self_metrics"]["mention_rate"]
    assert len(ov["entity_comparison"]) >= 1
    assert ov["source_battlemap"]["total_citations"] > 0
    assert ov["api_app_consistency"]["compared_questions"] == 4

    # 6. 人为篡改 run2 通道指纹，验证 DiD 对比自动触发 baseline_invalidated=True
    with SessionLocal() as db:
        db.execute(
            update(MonitoringRun)
            .where(MonitoringRun.id == run2_id)
            .values(channel_fingerprint="f" * 64)
        )
        db.commit()

    diff_resp = client.get(
        f"/api/v1/workspaces/{ws1_id}/metrics/diff?baseline_run_id={run1_id}&retest_run_id={run2_id}"
    )
    assert diff_resp.status_code == 200
    diff_data = diff_resp.json()["data"]
    assert diff_data["fingerprint_changed"] is True
    assert diff_data["baseline_invalidated"] is True
    assert "失效" in (diff_data["invalidation_reason"] or "")

    # 7. 导出快速版与深度版《AI 可见度体检报告》，校验无未替换占位符与资产登记
    for tier in ("fast", "deep"):
        rep_resp = client.post(
            f"/api/v1/workspaces/{ws1_id}/reports/visibility-audit",
            json={"report_tier": tier, "run_id": run2_id, "export_pdf": False},
        )
        assert rep_resp.status_code == 200
        rep = rep_resp.json()["data"]
        html = rep["html_content"]
        assert "森大硅藻土" in html
        assert "{{" not in html and "}}" not in html
        assert "人工智能生成合成内容标识办法" in html
        assert Path(rep["output_path"]).exists()

    with SessionLocal() as db:
        assets = db.query(GeneratedAsset).filter(GeneratedAsset.workspace_id == ws1_id).all()
        assert len(assets) == 2

    # 8. 跨工作区隔离验证
    cross_diff = client.get(
        f"/api/v1/workspaces/{ws2_id}/metrics/diff?baseline_run_id={run1_id}&retest_run_id={run2_id}"
    )
    assert cross_diff.status_code == 404
