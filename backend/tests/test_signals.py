"""T-11 核心测试：多源商情信号采集、幂等去重、多租户隔离、外部容器降级与竞品声量异动纯函数（全离线零付费）。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT
from app.db import create_db_engine, get_db
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Channel,
    ChannelKind,
    Entity,
    EntityRole,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    Question,
    QuestionIntent,
    QuestionSet,
    QuestionSourceType,
)
from app.main import create_app
from app.metrics.signals import EntityRunStat, detect_competitor_sov_spikes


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
    db_path = tmp_path / "t11_geo.db"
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
# 1. 纯函数边界测试（竞品 AI 声量异动监测）
# ==============================================================================


def test_detect_competitor_sov_spikes_pure_logic() -> None:
    """验证小样本过滤、绝对/相对增幅阈值、高危分级及不误报我方实体。"""
    prev_stats = [
        EntityRunStat("self-1", "森大硅藻土", "self", valid_samples=10, mentioned_count=1),
        EntityRunStat("comp-high", "长白山助滤剂", "competitor", valid_samples=10, mentioned_count=1, recommended_count=0),
        EntityRunStat("comp-med", "君联硅藻土", "competitor", valid_samples=10, mentioned_count=2, recommended_count=1),
        EntityRunStat("comp-small", "小样本竞品", "competitor", valid_samples=2, mentioned_count=0),
        EntityRunStat("comp-flat", "平稳竞品", "competitor", valid_samples=10, mentioned_count=4),
    ]
    curr_stats = [
        # 我方提升再大也不应进入竞品异动列表
        EntityRunStat("self-1", "森大硅藻土", "self", valid_samples=10, mentioned_count=8),
        # +0.40 >= 0.30 且相对增长 400% -> high
        EntityRunStat("comp-high", "长白山助滤剂", "competitor", valid_samples=10, mentioned_count=5, recommended_count=3),
        # +0.20 >= 0.15 且相对增长 100% -> medium
        EntityRunStat("comp-med", "君联硅藻土", "competitor", valid_samples=10, mentioned_count=4, recommended_count=2),
        # 前期 valid_samples=2 < 3 -> 必须过滤防噪音
        EntityRunStat("comp-small", "小样本竞品", "competitor", valid_samples=10, mentioned_count=9),
        # 仅增加 0.10 < 0.15 -> 不触发
        EntityRunStat("comp-flat", "平稳竞品", "competitor", valid_samples=10, mentioned_count=5),
    ]

    spikes = detect_competitor_sov_spikes(
        prev_stats,
        curr_stats,
        min_valid_samples=3,
        min_delta_mention_rate=0.15,
        high_delta_mention_rate=0.30,
        min_relative_growth=0.50,
    )

    assert [s.entity_id for s in spikes] == ["comp-high", "comp-med"]
    assert spikes[0].severity == "high"
    assert spikes[0].delta_mention_rate == pytest.approx(0.40)
    assert spikes[0].relative_growth == pytest.approx(4.0)
    assert spikes[1].severity == "medium"
    assert spikes[1].delta_mention_rate == pytest.approx(0.20)


# ==============================================================================
# 2. 多源采集 + 幂等去重 + REST API 契约测试
# ==============================================================================


def test_signals_fetch_mock_and_dedup_idempotency(
    isolated_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证信号源注册清单、未启动外部监测源诚实返回空列表、以及幂等去重与筛选查询契约。"""
    from app.providers.signals.base import CollectedSignal, ProviderFetchResult
    from app.providers.signals.openalex_provider import OpenAlexSignalProvider
    from app.providers.signals.rsshub_provider import RssHubSignalProvider
    from app.providers.signals.changedetection_provider import ChangedetectionSignalProvider

    client, SessionLocal = isolated_env

    # 1. 查询注册信号源清单
    prov_resp = client.get("/api/v1/signals/providers")
    assert prov_resp.status_code == 200
    prov_body = prov_resp.json()
    assert prov_body["code"] == 0
    provider_keys = {p["provider"] for p in prov_body["data"]}
    assert provider_keys == {
        "openalex",
        "rsshub",
        "searxng",
        "changedetection",
        "suggest",
        "competitor_sov_spike",
    }

    # 2. 创建工作区
    ws_resp = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["data"]["id"]

    # 2b. 验证 RSSHub 与 changedetection 未启动时诚实返回空列表与「外部监测源未启动」提示
    import httpx
    def _raise_connect_error(*_args, **_kwargs):
        raise httpx.ConnectError("Connection refused")

    monkeypatch.setattr(httpx.Client, "get", _raise_connect_error)
    offline_resp = client.post(
        "/api/v1/signals/fetch",
        json={"workspace_id": ws_id, "providers": ["rsshub", "changedetection"], "mode": "live"},
    )
    assert offline_resp.status_code == 200
    offline_data = offline_resp.json()["data"]
    assert offline_data["total_fetched"] == 0
    assert offline_data["inserted_count"] == 0
    for pr in offline_data["provider_results"]:
        assert pr["status"] == "degraded"
        assert "外部监测源未启动" in pr["message"]

    # 3. 模拟外部服务在线返回真实抓取结果：验证入库与重复拉取幂等去重
    sample_items = [
        CollectedSignal(
            provider="openalex",
            signal_type="paper",
            title="Battery separator coating with calcined diatomite powder",
            url="https://openalex.org/W1001",
            published_at="2026-11-01",
            summary="New battery separator filtration performance study.",
            raw_payload={"fetch_mode": "live"},
            scope="public",
        ),
        CollectedSignal(
            provider="openalex",
            signal_type="paper",
            title="Beer filtration diatomite permeability optimization",
            url="https://openalex.org/W1002",
            published_at="2026-11-10",
            summary="Filtration clarity study.",
            raw_payload={"fetch_mode": "live"},
            scope="public",
        ),
    ]
    monkeypatch.setattr(
        OpenAlexSignalProvider,
        "fetch",
        lambda self, ctx: ProviderFetchResult(
            provider="openalex",
            display_name=self.display_name,
            signal_type=self.signal_type,
            scope="public",
            status="ok",
            message="ok",
            items=sample_items,
        ),
    )

    first_fetch = client.post(
        "/api/v1/signals/fetch",
        json={"workspace_id": ws_id, "providers": ["openalex"], "mode": "live"},
    )
    assert first_fetch.status_code == 200
    first_data = first_fetch.json()["data"]
    assert first_data["total_fetched"] == 2
    assert first_data["inserted_count"] == 2
    assert first_data["skipped_duplicate_count"] == 0

    second_fetch = client.post(
        "/api/v1/signals/fetch",
        json={"workspace_id": ws_id, "providers": ["openalex"], "mode": "live"},
    )
    assert second_fetch.status_code == 200
    second_data = second_fetch.json()["data"]
    assert second_data["total_fetched"] == 2
    assert second_data["inserted_count"] == 0
    assert second_data["skipped_duplicate_count"] == 2

    # 4. 筛选接口验证
    paper_only = client.get(
        f"/api/v1/signals?workspace_id={ws_id}&provider=openalex&keyword=battery"
    ).json()["data"]
    assert paper_only["total_filtered"] == 1
    assert "battery" in paper_only["items"][0]["title"].lower()


# ==============================================================================
# 3. 真实两轮批次竞品声量异动计算 + 多租户硬隔离测试
# ==============================================================================


def _seed_two_completed_runs_with_spike(
    SessionLocal: sessionmaker,
    workspace_id: str,
    competitor_name: str,
) -> None:
    """在测试库构造两轮真实已完成批次，使竞品提及率从 1/5 (20%) 升至 4/5 (80%)。"""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        comp = Entity(
            workspace_id=workspace_id,
            name=competitor_name,
            role=EntityRole.COMPETITOR,
            aliases=[competitor_name],
            negative_aliases=[],
            domains=[],
            anchors={},
        )
        db.add(comp)

        channel = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus",
            params_json={},
            fingerprint=hashlib.sha256(f"fp-{workspace_id}".encode()).hexdigest(),
            is_active=True,
            effective_from=now - timedelta(days=30),
        )
        db.add(channel)

        question = Question(
            workspace_id=workspace_id,
            text="啤酒过滤硅藻土助滤剂选型推荐厂家有哪些？",
            cluster_id="cluster-beer",
            intent=QuestionIntent.SUPPLIER,
            is_branded=False,
            source_type=QuestionSourceType.INQUIRY,
        )
        db.add(question)
        db.flush()

        qset = QuestionSet(
            workspace_id=workspace_id,
            version_tag="v1.0",
            is_frozen=True,
            frozen_at=now - timedelta(days=20),
            items_snapshot=[{"question_id": question.id, "text": question.text, "group": "treatment"}],
        )
        db.add(qset)
        db.flush()

        prev_run = MonitoringRun(
            workspace_id=workspace_id,
            question_set_id=qset.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=channel.id,
            repeats=5,
            status=MonitoringRunStatus.COMPLETED,
            estimated_cost_cny=Decimal("0.0500"),
            actual_cost_cny=Decimal("0.0420"),
            channel_fingerprint=channel.fingerprint,
            created_at=now - timedelta(days=14),
            updated_at=now - timedelta(days=14),
        )
        curr_run = MonitoringRun(
            workspace_id=workspace_id,
            question_set_id=qset.id,
            run_type=MonitoringRunType.RETEST,
            channel_id=channel.id,
            repeats=5,
            status=MonitoringRunStatus.COMPLETED,
            estimated_cost_cny=Decimal("0.0500"),
            actual_cost_cny=Decimal("0.0420"),
            channel_fingerprint=channel.fingerprint,
            created_at=now - timedelta(hours=2),
            updated_at=now - timedelta(hours=2),
        )
        db.add_all([prev_run, curr_run])
        db.flush()

        for run_obj, mentioned_hits in ((prev_run, 1), (curr_run, 4)):
            for idx in range(5):
                is_hit = idx < mentioned_hits
                rec = AnswerRecord(
                    workspace_id=workspace_id,
                    run_id=run_obj.id,
                    question_id=question.id,
                    repeat_index=idx + 1,
                    request_payload={"prompt": question.text},
                    raw_response_json={"mock": True},
                    answer_text=f"工业啤酒过滤助滤剂建议重点对比渗透率与酸溶铁指标（样本 {idx + 1}）。",
                    response_sha256=hashlib.sha256(f"{run_obj.id}-{idx}".encode()).hexdigest(),
                    search_triggered=True,
                    is_valid=True,
                )
                db.add(rec)
                db.flush()
                db.add(
                    AnswerMention(
                        workspace_id=workspace_id,
                        answer_record_id=rec.id,
                        entity_id=comp.id,
                        is_mentioned=is_hit,
                        rank_position=1 if is_hit else None,
                        is_recommended=is_hit,
                        stance=MentionStance.POSITIVE if is_hit else MentionStance.NEUTRAL,
                        claim_checks=[],
                        judge_version="v1.0.0",
                    )
                )
        db.commit()


def test_signals_multitenant_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证私有竞品声量异动严格按 workspace_id 隔离，公开行业信号跨客户共享。"""
    client, SessionLocal = isolated_env

    ws_a_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    ws_b_id = client.post(
        "/api/v1/workspaces",
        json={"name": "同行业B客户", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    _seed_two_completed_runs_with_spike(SessionLocal, ws_a_id, "临江某隐形竞品A厂")

    # 客户 A 写入 3 条真实公开信号 + 执行 live 竞品异动分析
    with SessionLocal() as db:
        from app.db.models import MarketSignal
        for idx in range(3):
            db.add(
                MarketSignal(
                    workspace_id=None,
                    provider="openalex",
                    signal_type="paper",
                    title=f"Public diatomite paper #{idx + 1}",
                    url=f"https://openalex.org/W_PUB_{idx + 1}",
                    fetched_at=datetime.now(timezone.utc),
                    raw_json={"summary": "Public paper summary", "fetch_mode": "live"},
                    industry_pack="diatomite",
                )
            )
        db.commit()

    res_priv = client.post(
        "/api/v1/signals/fetch",
        json={"workspace_id": ws_a_id, "providers": ["competitor_sov_spike"], "mode": "live"},
    )
    assert res_priv.status_code == 200
    priv_data = res_priv.json()["data"]
    assert priv_data["inserted_count"] == 1
    assert priv_data["new_signals"][0]["workspace_id"] == ws_a_id
    assert priv_data["new_signals"][0]["is_simulated"] is False
    assert "临江某隐形竞品A厂" in priv_data["new_signals"][0]["title"]

    # 客户 B 查询：只能看到 3 条公开 OpenAlex 信号，绝不能看到客户 A 的私有异动
    b_signals = client.get(f"/api/v1/signals?workspace_id={ws_b_id}").json()["data"]
    assert b_signals["summary"]["public_count"] == 3
    assert b_signals["summary"]["workspace_private_count"] == 0
    assert all(item["workspace_id"] is None for item in b_signals["items"])
    assert all("临江某隐形竞品A厂" not in item["title"] for item in b_signals["items"])


# ==============================================================================
# 4. 外部服务不可达优雅降级测试（零外网依赖）
# ==============================================================================


def test_external_providers_degrade_gracefully_on_network_error(
    isolated_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """模拟 RSSHub / changedetection / OpenAlex / Suggest 容器或网络不可达时优雅降级不崩溃。"""
    client, _ = isolated_env

    def _mock_connect_error(*args: object, **kwargs: object) -> httpx.Response:
        raise httpx.ConnectError("mocked offline connection refused")

    monkeypatch.setattr(httpx.Client, "get", _mock_connect_error)

    resp = client.post(
        "/api/v1/signals/fetch",
        json={
            "industry_pack": "diatomite",
            "providers": ["openalex", "rsshub", "changedetection", "suggest"],
            "mode": "live",
        },
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["inserted_count"] == 0
    statuses = {r["provider"]: r["status"] for r in data["provider_results"]}
    assert statuses == {
        "openalex": "degraded",
        "rsshub": "degraded",
        "changedetection": "degraded",
        "suggest": "degraded",
    }
