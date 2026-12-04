"""T-12 核心测试：OLS 趋势加速度纯函数、跨源主题聚类、公开/私有信号硬隔离与 API 契约。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date, datetime, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.db import create_db_engine, get_db
from app.db.models import MarketSignal, SignalTopic
from app.main import create_app
from app.metrics.trends import build_weekly_series, compute_trend_acceleration
from app.providers.signals.topic_engine import SignalDocument, cluster_signals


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
    db_path = tmp_path / "t12_geo.db"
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
# 1. 纯函数边界测试（OLS 斜率趋势加速度 + 样本门槛）
# ==============================================================================


def test_compute_trend_acceleration_pure_logic() -> None:
    """验证加速上升、平稳、降温回落与低样本门槛标记。"""
    # 前 4 周平缓 (1,1,1,1 -> slope=0)，近 4 周加速攀升 (1,2,3,5 -> slope=1.3)
    accel_series = [{"week": f"2026-W{i:02d}", "count": c} for i, c in enumerate([1, 1, 1, 1, 1, 2, 3, 5], start=1)]
    res_accel = compute_trend_acceleration(accel_series, window_weeks=4, min_docs=5)
    assert res_accel["is_qualified"] is True
    assert res_accel["prev_slope"] == pytest.approx(0.0)
    assert res_accel["recent_slope"] > 1.0
    assert res_accel["growth_acceleration"] > 1.0
    assert res_accel["trend_status"] == "accelerating"
    assert res_accel["growth_score"] > 0.8

    # 前 4 周攀升 (0,1,2,4)，近 4 周降温回落 (4,2,1,0) -> acceleration < 0
    cooling_series = [{"week": f"2026-W{i:02d}", "count": c} for i, c in enumerate([0, 1, 2, 4, 4, 2, 1, 0], start=1)]
    res_cool = compute_trend_acceleration(cooling_series, window_weeks=4, min_docs=5)
    assert res_cool["is_qualified"] is True
    assert res_cool["growth_acceleration"] < -1.0
    assert res_cool["trend_status"] == "cooling"
    assert res_cool["growth_score"] < 0.2

    # 前后稳定不变 (1,1,1,1, 1,1,1,1) -> steady
    steady_series = [{"week": f"2026-W{i:02d}", "count": 1} for i in range(1, 9)]
    res_steady = compute_trend_acceleration(steady_series, window_weeks=4, min_docs=5)
    assert res_steady["is_qualified"] is True
    assert res_steady["growth_acceleration"] == pytest.approx(0.0)
    assert res_steady["trend_status"] == "steady"

    # 总文档数 < min_docs (仅 3 篇) -> insufficient_docs，growth_score 封顶 <= 0.45
    low_series = [{"week": f"2026-W{i:02d}", "count": c} for i, c in enumerate([0, 0, 0, 0, 0, 0, 1, 2], start=1)]
    res_low = compute_trend_acceleration(low_series, window_weeks=4, min_docs=5)
    assert res_low["total_docs"] == 3
    assert res_low["is_qualified"] is False
    assert res_low["trend_status"] == "insufficient_docs"
    assert res_low["growth_score"] <= 0.45


def test_build_weekly_series_continuity() -> None:
    """验证周度序列补齐连续 2 * W 周且跨年顺序正确。"""
    series = build_weekly_series(
        [date(2026, 1, 2), date(2026, 1, 15), date(2026, 1, 16)],
        window_weeks=4,
        reference_date=date(2026, 1, 18),
    )
    assert len(series) == 8
    assert sum(pt["count"] for pt in series) == 3
    assert series[-1]["count"] == 2


# ==============================================================================
# 2. 跨源聚类准确性测试
# ==============================================================================


def test_topic_clustering_groups_related_signals_and_separates_unrelated() -> None:
    """验证同方向跨源信号（论文+政策+联想词）能聚成同簇，不同方向主题清晰分离。"""
    bundle = get_config_bundle()
    pack = bundle.industry_packs["diatomite"]
    trend_cfg = bundle.settings.trend

    docs = [
        SignalDocument(
            signal_id="s1",
            title="Diatomite ceramic separator for lithium battery thermal safety",
            summary="酸洗硅藻土用于锂电池隔膜涂覆，显著降低高温热收缩率。",
            signal_type="paper",
            provider="openalex",
            doc_date=date(2026, 10, 18),
        ),
        SignalDocument(
            signal_id="s2",
            title="新能源电池隔膜涂覆用硅藻土填料纳入重点支持目录",
            summary="政策支持高纯硅藻土用于锂电池隔膜涂覆及固态电解质复合材料。",
            signal_type="policy_or_announcement",
            provider="rsshub",
            doc_date=date(2026, 11, 5),
        ),
        SignalDocument(
            signal_id="s3",
            title="搜索联想词发现：硅藻土 锂电池 隔膜涂覆材料",
            summary="锂电池隔膜涂覆与固态电解质填料检索热度上升。",
            signal_type="search_suggest",
            provider="suggest",
            doc_date=date(2026, 11, 18),
        ),
        SignalDocument(
            signal_id="s4",
            title="Flux-calcined filter aid for craft beer clarification",
            summary="啤酒过滤用助熔煅烧硅藻土助滤剂需严格控制酸溶铁指标。",
            signal_type="paper",
            provider="openalex",
            doc_date=date(2026, 10, 22),
        ),
        SignalDocument(
            signal_id="s5",
            title="大型啤酒厂精酿过滤产线新增硅藻土助滤剂采购需求",
            summary="啤酒过滤工段提升助熔煅烧硅藻土助滤剂渗透率与酸溶铁标准。",
            signal_type="policy_or_announcement",
            provider="rsshub",
            doc_date=date(2026, 11, 10),
        ),
    ]

    result = cluster_signals(
        docs,
        pack,
        similarity_threshold=trend_cfg.cluster_similarity_threshold,
        top_keywords=trend_cfg.top_keywords_per_topic,
        engine="auto",
    )
    assert result.engine_used == "tfidf_cosine"

    id_groups = [set(c.signal_ids) for c in result.clusters]
    assert {"s1", "s2", "s3"} in id_groups
    assert {"s4", "s5"} in id_groups


# ==============================================================================
# 3. 公开/私有硬隔离红线 + API 端到端契约测试
# ==============================================================================


def test_topic_analysis_strictly_excludes_workspace_private_signals(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证客户私有竞品异动信号绝对不会被混入行业级公开 signal_topics 表。"""
    client, SessionLocal = isolated_env

    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    # 注入真实公开信号（绝不依赖 mock 假数据）
    with SessionLocal() as db:
        now = datetime.now(timezone.utc)
        public_samples = [
            ("精酿啤酒过滤用助熔煅烧硅藻土渗透率研究", "啤酒过滤 助滤剂 渗透率 澄清工艺"),
            ("精酿啤酒板框压滤机硅藻土预涂工艺优化", "啤酒过滤 助滤剂 压差 浑浊度控制"),
            ("啤酒酿造澄清过滤助滤剂酸溶铁指标分析", "啤酒过滤 酸溶铁 食品级 助滤剂"),
            ("锂电池隔膜涂覆用高纯超细硅藻土研究进展", "锂电池隔膜 涂覆 超细硅藻土 耐高温"),
            ("固态电池隔膜多孔硅藻土涂覆层吸液率提升", "锂电池隔膜 涂覆 吸液率 硅藻土"),
            ("新能源电池隔膜无机陶瓷与硅藻土复合涂覆", "锂电池隔膜 涂覆 新能源 硅藻土"),
        ]
        for idx, (title, summary) in enumerate(public_samples):
            db.add(
                MarketSignal(
                    workspace_id=None,
                    provider="openalex",
                    signal_type="paper",
                    title=title,
                    url=f"https://openalex.org/W_TOPIC_{idx}",
                    fetched_at=now,
                    raw_json={"summary": summary, "published_at": now.isoformat(), "fetch_mode": "live"},
                    industry_pack="diatomite",
                )
            )
        db.commit()

    # 额外在库中注入一条带独特密文的私有竞品信号，确保绝对不泄露进公开主题
    with SessionLocal() as db:
        db.add(
            MarketSignal(
                workspace_id=ws_id,
                provider="competitor_sov_spike",
                signal_type="competitor_spike",
                title="绝密客户私有竞品异动信号_PRIVATE_XYZ_999",
                url=None,
                fetched_at=datetime.now(timezone.utc),
                raw_json={"summary": "PRIVATE_XYZ_999 绝密内部竞争情报"},
                industry_pack="diatomite",
            )
        )
        db.commit()

    analyze_resp = client.post(
        "/api/v1/signals/topics/analyze",
        json={"workspace_id": ws_id, "engine": "auto"},
    )
    assert analyze_resp.status_code == 200
    analyze_data = analyze_resp.json()["data"]
    assert analyze_data["industry_pack"] == "diatomite"
    # 仅统计 6 条公开信号，不含私有信号
    assert analyze_data["public_signal_count"] == 6
    assert analyze_data["topic_count"] >= 2

    # 断言返回与落库均不包含私有密文
    with SessionLocal() as db:
        stored_topics = db.query(SignalTopic).filter(SignalTopic.industry_pack == "diatomite").all()
        assert len(stored_topics) == analyze_data["topic_count"]
        for row in stored_topics:
            assert "PRIVATE_XYZ_999" not in row.topic_label
            assert "PRIVATE_XYZ_999" not in " ".join(row.keywords)

    list_resp = client.get("/api/v1/signals/topics?industry_pack=diatomite")
    assert list_resp.status_code == 200
    list_data = list_resp.json()["data"]
    assert list_data["topic_count"] == analyze_data["topic_count"]
    for topic in list_data["topics"]:
        assert len(topic["weekly_counts"]) == list_data["window_weeks"] * 2
        assert "trend_metrics" in topic
        assert "PRIVATE_XYZ_999" not in topic["topic_label"]
