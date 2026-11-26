"""T-13 核心测试：能力匹配、机会评分、仅用已核验事实卡、一键转入问题库、多租户隔离与行业月报零私数据防泄露。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
import hashlib
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT
from app.db import create_db_engine, get_db
from app.db.models import (
    FactCard,
    FactCardStatus,
    Inquiry,
    MarketSignal,
    ParseStatus,
    Question,
    SourceDocument,
)
from app.main import create_app
from app.metrics.opportunities import compute_capability_match, score_opportunity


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
    db_path = tmp_path / "t13_geo.db"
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
# 1. 纯函数边界测试（能力匹配度 M + 5 维评分 + 独立证据置信度）
# ==============================================================================


def test_capability_match_and_opportunity_scoring_pure_logic() -> None:
    """验证能力匹配公式、加权总分与双类独立证据置信度规则。"""
    empty_match = compute_capability_match(["隔膜", "锂电池"], [])
    assert empty_match["match_score"] == 0.0
    assert empty_match["matched_fact_count"] == 0

    good_match = compute_capability_match(
        ["啤酒", "助滤剂", "酸溶铁"],
        ["产品参数 助滤剂 啤酒过滤 酸溶铁 <= 25 mg/kg", "应用案例 精酿啤酒过滤车间"],
    )
    assert good_match["matched_fact_count"] == 2
    assert set(good_match["matched_keywords"]) == {"啤酒", "助滤剂", "酸溶铁"}
    # 0.70 * 1.0 + 0.30 * (2/3) = 0.90
    assert good_match["match_score"] == pytest.approx(0.90)

    weights = {"demand": 0.25, "growth": 0.25, "low_comp": 0.15, "v_gap": 0.20, "match": 0.15}

    # 单类证据 -> hypothesis
    single_ev = score_opportunity(
        demand=0.80,
        growth=0.60,
        competition=0.40,
        v_gap=0.70,
        match=0.90,
        weights=weights,
        independent_evidence_types=["signal:paper"],
        min_evidence_types=2,
        trend_status="accelerating",
    )
    # 0.25*0.8 + 0.25*0.6 + 0.15*0.6 + 0.20*0.7 + 0.15*0.9 = 0.20 + 0.15 + 0.09 + 0.14 + 0.135 = 0.715
    assert single_ev["total_score"] == pytest.approx(0.715)
    assert single_ev["confidence"] == "hypothesis"
    assert "短期抢占窗口" in single_ev["time_window"]

    # 双类及以上独立证据 -> credible
    multi_ev = score_opportunity(
        demand=0.80,
        growth=0.60,
        competition=0.40,
        v_gap=0.70,
        match=0.90,
        weights=weights,
        independent_evidence_types=["signal:paper", "signal:policy_or_announcement", "inquiry"],
        min_evidence_types=2,
        trend_status="accelerating",
    )
    assert multi_ev["confidence"] == "credible"
    assert multi_ev["evidence_type_count"] == 3


# ==============================================================================
# 2. 事实卡口径过滤 + 机会卡生成 + 一键转入问题库幂等测试
# ==============================================================================


def test_opportunity_cards_generation_verified_facts_only_and_promote_questions(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证仅采纳已核验事实卡、生成含多类证据的机会卡、支持状态修改与幂等转入问题库。"""
    client, SessionLocal = isolated_env

    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    # 写入 1 条已核验事实卡（覆盖啤酒/助滤剂/酸溶铁）与 1 条草稿事实卡（不应计入）
    with SessionLocal() as db:
        doc = SourceDocument(
            workspace_id=ws_id,
            filename="senda_catalog.pdf",
            storage_path="/tmp/senda_catalog.pdf",
            sha256=hashlib.sha256(b"senda_catalog").hexdigest(),
            parse_status=ParseStatus.PARSED,
        )
        db.add(doc)
        db.flush()

        db.add(
            FactCard(
                workspace_id=ws_id,
                category="product_spec",
                subject="助熔煅烧硅藻土助滤剂",
                attribute="酸溶铁",
                raw_value="22",
                unit="mg/kg",
                source_doc_id=doc.id,
                source_excerpt="适用于精酿啤酒过滤与食品级澄清，酸溶铁离子低",
                status=FactCardStatus.VERIFIED,
            )
        )
        db.add(
            FactCard(
                workspace_id=ws_id,
                category="product_spec",
                subject="未核验草稿产品",
                attribute="锂电池隔膜涂覆",
                raw_value="99",
                unit="%",
                source_doc_id=doc.id,
                source_excerpt="DRAFT_ONLY_SHOULD_BE_IGNORED",
                status=FactCardStatus.DRAFT,
            )
        )
        db.commit()

    # 拉取 mock 信号 -> 分析公开主题 -> 生成蓝海机会卡
    assert client.post("/api/v1/signals/fetch", json={"workspace_id": ws_id, "mode": "mock"}).status_code == 200
    assert client.post("/api/v1/signals/topics/analyze", json={"workspace_id": ws_id}).status_code == 200

    analyze_resp = client.post(f"/api/v1/workspaces/{ws_id}/blue-ocean/analyze")
    assert analyze_resp.status_code == 200
    opp_data = analyze_resp.json()["data"]

    # 草稿事实卡绝不可计入 verified_fact_count
    assert opp_data["verified_fact_count"] == 1
    assert opp_data["card_count"] >= 2
    assert opp_data["credible_count"] >= 1

    # 检查证据链均带真实出处，且摘要符合审慎研判措辞
    target_card = next(
        c for c in opp_data["cards"] if c["confidence"] == "credible"
    )
    assert "信号显示" in target_card["summary"]
    assert "建议" in target_card["summary"]
    assert len(target_card["evidence_items"]) >= 2

    # 筛选接口验证
    credible_only = client.get(
        f"/api/v1/workspaces/{ws_id}/opportunities?confidence=credible"
    ).json()["data"]
    assert all(c["confidence"] == "credible" for c in credible_only["cards"])

    # 一键转入问题库（非品牌题 + 绑定 opportunity_card_id）
    promote_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/opportunities/{target_card['id']}/promote-questions"
    )
    assert promote_resp.status_code == 200
    promote_data = promote_resp.json()["data"]
    assert promote_data["created_count"] == 4
    assert promote_data["card_status"] == "accepted"
    assert all(q["opportunity_card_id"] == target_card["id"] for q in promote_data["questions"])
    assert all(q["is_branded"] is False for q in promote_data["questions"])

    # 重复转入幂等去重
    promote_again = client.post(
        f"/api/v1/workspaces/{ws_id}/opportunities/{target_card['id']}/promote-questions"
    ).json()["data"]
    assert promote_again["created_count"] == 0
    assert promote_again["skipped_duplicate_count"] == 4

    # 再次刷新机会卡：验证外键 RESTRICT 无报错且已采纳状态保留
    reanalyze = client.post(f"/api/v1/workspaces/{ws_id}/blue-ocean/analyze").json()["data"]
    refreshed_card = next(c for c in reanalyze["cards"] if c["id"] == target_card["id"])
    assert refreshed_card["status"] == "accepted"
    assert refreshed_card["linked_question_count"] == 4


# ==============================================================================
# 3. 多租户硬隔离与《行业机会月报》零私数据防泄露测试
# ==============================================================================


def test_multitenant_isolation_and_industry_report_zero_private_data(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证机会卡跨客户隔离，且《行业机会月报》绝不泄露任何客户私有询盘/名称/竞品异动。"""
    client, SessionLocal = isolated_env

    secret_ws_name = "绝密客户甲企业名称_SECRET_A"
    secret_inquiry = "绝密客户询盘报价_SECRET_INQ_888"
    secret_spike = "绝密竞品异动_SECRET_SPIKE_777"

    ws_a_id = client.post(
        "/api/v1/workspaces",
        json={"name": secret_ws_name, "industry_pack": "diatomite", "tier": "exclusive"},
    ).json()["data"]["id"]
    ws_b_id = client.post(
        "/api/v1/workspaces",
        json={"name": "另一家硅藻土B公司", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    with SessionLocal() as db:
        db.add(
            Inquiry(
                workspace_id=ws_a_id,
                channel="email",
                occurred_at=datetime.now(timezone.utc),
                masked_text=f"{secret_inquiry} 需要助滤剂啤酒过滤参数",
                extracted_questions=["啤酒过滤助滤剂多少钱？"],
            )
        )
        db.add(
            MarketSignal(
                workspace_id=ws_a_id,
                provider="competitor_sov_spike",
                signal_type="competitor_spike",
                title=f"{secret_spike} 助滤剂提及率飙升",
                url=None,
                fetched_at=datetime.now(timezone.utc),
                raw_json={"summary": f"{secret_spike} 内部私有竞品监测"},
                industry_pack="diatomite",
            )
        )
        db.commit()

    client.post("/api/v1/signals/fetch", json={"workspace_id": ws_a_id, "mode": "mock"})
    client.post("/api/v1/signals/topics/analyze", json={"workspace_id": ws_a_id})
    ws_a_cards = client.post(f"/api/v1/workspaces/{ws_a_id}/blue-ocean/analyze").json()["data"]
    assert ws_a_cards["card_count"] >= 2

    # 1. 工作区 B 查不到工作区 A 的任何机会卡，且跨工作区修改状态返回 404
    ws_b_cards = client.get(f"/api/v1/workspaces/{ws_b_id}/opportunities").json()["data"]
    assert ws_b_cards["card_count"] == 0
    card_a_id = ws_a_cards["cards"][0]["id"]
    cross_patch = client.patch(
        f"/api/v1/workspaces/{ws_b_id}/opportunities/{card_a_id}",
        json={"status": "dismissed"},
    )
    assert cross_patch.status_code == 404

    # 2. 导出《行业机会月报》：必须零占位符残留、含 AIGC 标识，且 0 泄露任何客户私有密文
    report_resp = client.post(
        "/api/v1/blue-ocean/industry-report",
        json={"industry_pack": "diatomite", "export_pdf": False},
    )
    assert report_resp.status_code == 200
    report_data = report_resp.json()["data"]
    html = report_data["html_content"]

    assert "{{" not in html and "}}" not in html
    assert "人工智能生成合成内容标识办法" in html
    assert "信号显示" in html
    assert report_data["public_signal_count"] == 11
    assert secret_ws_name not in html
    assert secret_inquiry not in html
    assert secret_spike not in html
