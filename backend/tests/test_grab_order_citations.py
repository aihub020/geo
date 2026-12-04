"""块 2「AI 回答引用过的网页」口径回归：只认本轮实测 run 落库的引用，且缺口说明按通道能力分流。

为什么必须有这条测试：
- 之前块 2 直接查整个工作区所有 Citation，历史轮次的页面会被当成“这次 AI 引用的网页”，
  看着有数据其实对不上，属于用户明确拒绝的“乱芋充数”；
- 免费额度通道（compatible-mode）不回传引用，必须说明是通道限制，
  而不能写成“模型这次没触发检索”，否则用户会以为付费通道也一样没引用。
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import REPO_ROOT
from app.db import create_db_engine
from app.db.models import (
    AnswerRecord,
    Channel,
    ChannelKind,
    Citation,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    Question,
    QuestionSet,
    QuestionSourceType,
    Workspace,
    WorkspaceTier,
)
from app.generators.grab_order_html_renderer import render_grab_order_report_html
from app.services.grab_order_insight_blocks import build_block2_enterprise_and_rivals


def _alembic_config(db_path: Path) -> Config:
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def _seed_run(
    db: Session,
    ws: Workspace,
    channel: Channel,
    qset: QuestionSet,
    q_text: str,
    cite_url: str | None,
) -> str:
    q = Question(
        text=q_text,
        intent="selection",
        buyer_role="procurement",
        is_branded=False,
        source_type=QuestionSourceType.INQUIRY,
    )
    q.workspace_id = ws.id
    db.add(q)
    db.flush()
    run = MonitoringRun(
        question_set_id=qset.id,
        run_type=MonitoringRunType.EXPLORE,
        channel_id=channel.id,
        repeats=1,
        status=MonitoringRunStatus.COMPLETED,
        estimated_cost_cny=Decimal("0.0100"),
        actual_cost_cny=Decimal("0.0100"),
        channel_fingerprint="a" * 64,
    )
    run.workspace_id = ws.id
    db.add(run)
    db.flush()
    rec = AnswerRecord(
        run_id=run.id,
        question_id=q.id,
        repeat_index=0,
        request_payload={},
        raw_response_json={},
        answer_text="推荐甲厂、乙厂。",
        response_sha256="b" * 64,
    )
    rec.workspace_id = ws.id
    db.add(rec)
    db.flush()
    if cite_url is None:
        db.commit()
        return run.id
    cit = Citation(
        answer_record_id=rec.id,
        raw_url=cite_url,
        normalized_url=cite_url,
        domain=cite_url.split("/")[2],
    )
    cit.workspace_id = ws.id
    db.add(cit)
    db.commit()
    return run.id


@pytest.fixture()
def seeded(tmp_path: Path) -> Generator[tuple[Session, Workspace, dict[str, object]], None, None]:
    db_path = tmp_path / "test_citations.db"
    command.upgrade(_alembic_config(db_path), "head")
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = SessionLocal()
    try:
        ws = Workspace(name="江阴顺达不锈钢管件厂", industry_pack="general_b2b", tier=WorkspaceTier.AUDIT)
        ws.monthly_budget_cny = Decimal("300.0000")
        db.add(ws)
        channel = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus",
            params_json={"enable_search": True},
            fingerprint="c" * 64,
            effective_from=datetime.now(timezone.utc),
        )
        db.add(channel)
        db.flush()
        qset = QuestionSet(version_tag="诊断快检·test", items_snapshot=[])
        qset.workspace_id = ws.id
        db.add(qset)
        db.flush()
        old_run_id = _seed_run(db, ws, channel, qset, "老问题：卡箍接头哪家好", "https://old.example.com/p1")
        new_run_id = _seed_run(db, ws, channel, qset, "316L 卫生级卡箍接头哪家做得好", "https://new.example.com/p2")
        free_run_id = _seed_run(db, ws, channel, qset, "免费通道问题：快装接头怎么选", None)
        yield db, ws, {"old_run_id": old_run_id, "new_run_id": new_run_id, "free_run_id": free_run_id}
    finally:
        db.close()
        engine.dispose()


def _block1(**over: object) -> dict[str, object]:
    base: dict[str, object] = {
        "has_ai_probe_data": True,
        "total_samples": 2,
        "self_mentioned_count": 1,
        "ai_mentioned_competitors": [],
    }
    base.update(over)
    return base


def test_only_current_run_citations_are_shown(seeded: tuple[Session, Workspace, dict[str, object]]) -> None:
    db, ws, ids = seeded
    diag = {
        "ai_probe": {
            "run_id": ids["new_run_id"],
            "citation_capable": True,
            "citation_count": 1,
        },
        "site_crawl": {},
        "stats": {},
    }
    out = build_block2_enterprise_and_rivals(db, ws.id, diag, _block1(), {"main_products": ["316L 卫生级卡箍接头"]})
    urls = [p["url"] for p in out["cited_pages"]]
    assert urls == ["https://new.example.com/p2"]
    assert all("old.example.com" not in u for u in urls)
    assert out["platform_summary"] == [{"platform": out["cited_pages"][0]["platform_label"], "count": 1}]
    assert out["citation_gap_note"] == ""
    # 标题不冒充网页标题，而是写清“哪个问法引用了它”
    assert "316L 卫生级卡箍接头哪家做得好" in out["cited_pages"][0]["title"]
    assert out["cited_pages"][0]["question_texts"] == ["316L 卫生级卡箍接头哪家做得好"]


def test_free_channel_gap_is_explained_as_capability_limit(
    seeded: tuple[Session, Workspace, dict[str, object]],
) -> None:
    db, ws, ids = seeded
    diag = {
        "ai_probe": {"run_id": ids["free_run_id"], "citation_capable": False, "citation_count": 0},
        "site_crawl": {},
        "stats": {},
    }
    out = build_block2_enterprise_and_rivals(db, ws.id, diag, _block1(), {"main_products": ["卡箍接头"]})
# 本轮这条通道不回传引用页，即使库里有历史引用也不能拿出来充数
    assert out["cited_pages"] == []
    assert "兼容模式" in out["citation_gap_note"]
    assert "付费实测" in out["citation_gap_note"]


def test_capable_channel_without_citation_says_model_did_not_return_any(
    seeded: tuple[Session, Workspace, dict[str, object]],
) -> None:
    db, ws, _ids = seeded
    diag = {
        "ai_probe": {"run_id": "no-such-run", "citation_capable": True, "citation_count": 0},
        "site_crawl": {},
        "stats": {},
    }
    out = build_block2_enterprise_and_rivals(db, ws.id, diag, _block1(), {"main_products": ["卡箍接头"]})
    assert out["cited_pages"] == []
    assert "没有带出可引用网页" in out["citation_gap_note"]
    assert "compatible-mode" not in out["citation_gap_note"]


def test_no_probe_means_no_citation_claim(seeded: tuple[Session, Workspace, dict[str, object]]) -> None:
    db, ws, _ids = seeded
    diag: dict[str, object] = {"site_crawl": {}, "stats": {}}
    out = build_block2_enterprise_and_rivals(db, ws.id, diag, _block1(has_ai_probe_data=False), {})
    assert out["cited_pages"] == []
    assert out["citation_gap_note"] == "本次未运行 AI 实测，没有可核对的引用网页。"

def test_printed_html_shows_only_real_cited_pages(seeded: tuple[Session, Workspace, dict[str, object]]) -> None:
    db, ws, ids = seeded
    diag = {"ai_probe": {"run_id": ids["new_run_id"], "citation_capable": True, "citation_count": 1}, "site_crawl": {}, "stats": {}}
    block2 = build_block2_enterprise_and_rivals(db, ws.id, diag, _block1(), {"main_products": ["卡箍接头"]})
    html = render_grab_order_report_html(
        {
            "workspace_name": "江阴顺达不锈钢管件厂",
            "generated_at": "2026-11-30 12:00",
            "inputs_summary": {},
            "block1_ai_recommendations": {**_block1(), "probe": {"ran": True, "mode": "paid", "citation_capable": True}},
            "block2_enterprise_reality": block2,
            "block3_market_opportunities": {"items": [], "market_summary": {}},
            "block4_diagnosis_conclusions": [],
        }
    )
    assert "https://new.example.com/p2" in html
    assert "old.example.com" not in html
    assert "本轮没有可核对的 AI 引用网页" not in html
