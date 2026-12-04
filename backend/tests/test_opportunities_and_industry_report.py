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


def _mark_mock_signals_as_live(SessionLocal: sessionmaker, industry_pack: str) -> None:
    """把离线演练信号翻成"真实抓取"，仅供测试夹具使用。

    `POST /signals/fetch` 的 mode="mock" 便于稳定造数；但主题聚类与机会卡会剔除
    fetch_mode=="mock" / is_simulated 为真的演练行，所以造完数后在这里把标记翻成 live，
    表示"这些行来自真实采集"，让下游聚类逻辑按真实数据分支执行。
    """
    with SessionLocal() as db:
        rows = db.query(MarketSignal).filter(MarketSignal.industry_pack == industry_pack).all()
        for row in rows:
            raw = dict(row.raw_json or {})
            if str(raw.get("fetch_mode") or "").lower() != "mock" and not raw.get("is_simulated"):
                continue
            raw.pop("is_simulated", None)
            raw["fetch_mode"] = "live"
            row.raw_json = raw
        db.commit()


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

    # 无真实买家需求词与 AI 实测回答时，必须诚实返回 0 张蓝海卡（严禁拿词根硬拼假蓝海词）
    empty_resp = client.post(f"/api/v1/workspaces/{ws_id}/blue-ocean/analyze")
    assert empty_resp.status_code == 200
    assert empty_resp.json()["data"]["card_count"] == 0

    # 写入真实买家需求词 + AI 实测回答（尚无固定头部推荐企业）+ 公开信号
    with SessionLocal() as db:
        from app.db.models import (
            AnswerRecord,
            Channel,
            ChannelKind,
            MonitoringRun,
            MonitoringRunStatus,
            MonitoringRunType,
            Question,
            QuestionIntent,
            QuestionSet,
            QuestionSourceType,
        )
        now = datetime.now(timezone.utc)
        q1 = Question(
            workspace_id=ws_id,
            text="精酿啤酒过滤用助熔煅烧硅藻土助滤剂选什么渗透率？",
            intent=QuestionIntent.SELECTION,
            is_branded=False,
            source_type=QuestionSourceType.SUGGEST,
            source_evidence="baidu_suggest:https://suggestion.baidu.com/su?wd=beer",
        )
        q2 = Question(
            workspace_id=ws_id,
            text="食品级硅藻土助滤剂酸溶铁指标怎么检测才合格？",
            intent=QuestionIntent.COMPLIANCE,
            is_branded=False,
            source_type=QuestionSourceType.QA,
            source_evidence="qa_url:https://www.zhihu.com/question/10086",
        )
        db.add_all([q1, q2])
        db.flush()

        ch = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus",
            params_json={},
            fingerprint="f" * 64,
            is_active=True,
            effective_from=now,
        )
        db.add(ch)
        db.flush()

        qset = QuestionSet(
            workspace_id=ws_id,
            version_tag="v1-bo",
            is_frozen=True,
            frozen_at=now,
            items_snapshot=[{"question_id": q1.id, "text": q1.text, "group": "treatment"}],
        )
        db.add(qset)
        db.flush()

        run = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qset.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint="f" * 64,
        )
        db.add(run)
        db.flush()

        db.add_all(
            [
                AnswerRecord(
                    workspace_id=ws_id,
                    run_id=run.id,
                    question_id=q1.id,
                    repeat_index=1,
                    answer_text="精酿啤酒过滤建议按滤液浊度选择助熔煅烧硅藻土助滤剂，需关注酸溶铁和渗透率参数。",
                    response_sha256="1" * 64,
                    returned_model_version="qwen-plus",
                    is_valid=True,
                ),
                AnswerRecord(
                    workspace_id=ws_id,
                    run_id=run.id,
                    question_id=q2.id,
                    repeat_index=1,
                    answer_text="食品级硅藻土助滤剂应按国家标准检测酸溶铁和重金属含量，建议向厂家索要第三方检测报告。",
                    response_sha256="2" * 64,
                    returned_model_version="qwen-plus",
                    is_valid=True,
                ),
                MarketSignal(
                    workspace_id=None,
                    provider="openalex",
                    signal_type="paper",
                    title="精酿啤酒过滤助熔煅烧硅藻土助滤剂渗透率与酸溶铁研究",
                    url="https://openalex.org/W_BO_1",
                    fetched_at=now,
                    raw_json={"summary": "啤酒过滤 助滤剂 酸溶铁 渗透率", "fetch_mode": "live"},
                    industry_pack="diatomite",
                ),
            ]
        )
        db.commit()

    analyze_resp = client.post(f"/api/v1/workspaces/{ws_id}/blue-ocean/analyze")
    assert analyze_resp.status_code == 200
    opp_data = analyze_resp.json()["data"]

    # 草稿事实卡绝不可计入 verified_fact_count
    assert opp_data["verified_fact_count"] == 1
    assert opp_data["card_count"] == 2
    assert opp_data["credible_count"] >= 1

    target_card = next(
        c for c in opp_data["cards"] if c["confidence"] == "credible"
    )
    assert "真实买家需求词" in target_card["summary"]
    assert "尚无固定头部推荐企业" in target_card["summary"]
    assert len(target_card["evidence_items"]) >= 1

    # 筛选接口验证
    credible_only = client.get(
        f"/api/v1/workspaces/{ws_id}/opportunities?confidence=credible"
    ).json()["data"]
    assert all(c["confidence"] == "credible" for c in credible_only["cards"])

    # 一键采纳绑定已有真实买家需求词（严禁硬拼假模板问句）
    promote_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/opportunities/{target_card['id']}/promote-questions"
    )
    assert promote_resp.status_code == 200
    promote_data = promote_resp.json()["data"]
    assert promote_data["created_count"] == 1
    assert promote_data["card_status"] == "accepted"
    assert all(q["opportunity_card_id"] == target_card["id"] for q in promote_data["questions"])
    assert all(q["is_branded"] is False for q in promote_data["questions"])

    # 再次刷新机会卡：验证外键 RESTRICT 无报错且已采纳状态保留
    reanalyze = client.post(f"/api/v1/workspaces/{ws_id}/blue-ocean/analyze").json()["data"]
    refreshed_card = next(c for c in reanalyze["cards"] if c["id"] == target_card["id"])
    assert refreshed_card["status"] == "accepted"
    assert refreshed_card["linked_question_count"] == 1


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
        # 写入真实公开信号、工作区 A 真实需求词与 AI 实测回答
        from app.db.models import (
            AnswerRecord,
            Channel,
            ChannelKind,
            MonitoringRun,
            MonitoringRunStatus,
            MonitoringRunType,
            Question,
            QuestionIntent,
            QuestionSet,
            QuestionSourceType,
        )
        now = datetime.now(timezone.utc)
        for idx in range(4):
            db.add(
                MarketSignal(
                    workspace_id=None,
                    provider="openalex",
                    signal_type="paper",
                    title=f"精酿啤酒过滤硅藻土助滤剂应用研究 #{idx + 1}",
                    url=f"https://openalex.org/W_ISO_{idx}",
                    fetched_at=now,
                    raw_json={"summary": "啤酒过滤 助滤剂 渗透率", "published_at": now.isoformat(), "fetch_mode": "live"},
                    industry_pack="diatomite",
                )
            )
        qa = Question(
            workspace_id=ws_a_id,
            text="啤酒过滤用哪种硅藻土助滤剂性价比高？",
            intent=QuestionIntent.SELECTION,
            is_branded=False,
            source_type=QuestionSourceType.INQUIRY,
            source_evidence="inquiry:test-a",
        )
        db.add(qa)
        db.flush()
        ch = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus",
            params_json={},
            fingerprint="e" * 64,
            is_active=True,
            effective_from=now,
        )
        db.add(ch)
        db.flush()
        qs = QuestionSet(
            workspace_id=ws_a_id,
            version_tag="v1-iso",
            is_frozen=True,
            frozen_at=now,
            items_snapshot=[{"question_id": qa.id, "text": qa.text, "group": "treatment"}],
        )
        db.add(qs)
        db.flush()
        run = MonitoringRun(
            workspace_id=ws_a_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint="e" * 64,
        )
        db.add(run)
        db.flush()
        db.add(
            AnswerRecord(
                workspace_id=ws_a_id,
                run_id=run.id,
                question_id=qa.id,
                repeat_index=1,
                answer_text="选择啤酒过滤硅藻土助滤剂应关注粒度分布和渗透率，按工况对比选型。",
                response_sha256="e" * 64,
                returned_model_version="qwen-plus",
                is_valid=True,
            )
        )
        db.commit()

    client.post("/api/v1/signals/topics/analyze", json={"workspace_id": ws_a_id})
    ws_a_cards = client.post(f"/api/v1/workspaces/{ws_a_id}/blue-ocean/analyze").json()["data"]
    assert ws_a_cards["card_count"] >= 1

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
    assert report_data["public_signal_count"] == 4
    assert secret_ws_name not in html
    assert secret_inquiry not in html
    assert secret_spike not in html
