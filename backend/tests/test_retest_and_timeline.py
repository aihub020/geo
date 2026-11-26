"""T-18 核心测试：冻结题库复测、通道指纹漂移置灰告警、动作时间轴叠加、DiD 与同一问题前后原文并排对比。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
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
    AnswerMention,
    AnswerRecord,
    Channel,
    ChannelKind,
    Citation,
    Entity,
    EntityRole,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSet,
    QuestionSourceType,
)
from app.main import create_app
from app.metrics.visibility import build_action_timeline_markers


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
    db_path = tmp_path / "t18_geo.db"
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
# 1. 纯函数测试：执行动作对齐到多轮复测时间轴坐标
# ==============================================================================


def test_build_action_timeline_markers_pure_function() -> None:
    """验证执行台账动作能准确对齐到发布后的首个复测批次节点。"""
    t0 = datetime(2026, 11, 1, 10, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=14)
    t2 = t0 + timedelta(days=28)

    run_points = [
        {"run_id": "r1", "x_label": "#1 11-01", "created_at": t0.isoformat()},
        {"run_id": "r2", "x_label": "#2 11-15", "created_at": t1.isoformat()},
        {"run_id": "r3", "x_label": "#3 11-29", "created_at": t2.isoformat()},
    ]
    actions = [
        {
            "id": "a1",
            "action_type": "l1_directory_publish",
            "action_type_label": "L1 档案页上线/更新",
            "platform": "L1 档案库",
            "published_url": "https://archive.example.com/diatomite/senda",
            "published_at": t0 + timedelta(days=3),
            "is_hit": True,
            "post_publish_hit_count": 2,
        },
        {
            "id": "a2",
            "action_type": "l2_article_publish",
            "action_type_label": "L2 行业选型稿件发布",
            "platform": "知乎",
            "published_url": "https://zhuanlan.zhihu.com/p/9001",
            "published_at": t2 + timedelta(days=2),
            "is_hit": False,
            "post_publish_hit_count": 0,
        },
    ]

    markers = build_action_timeline_markers(run_points, actions)
    assert len(markers) == 2
    assert markers[0]["action_id"] == "a1"
    assert markers[0]["aligned_x_label"] == "#2 11-15"
    assert markers[0]["aligned_run_index"] == 1
    assert markers[0]["is_hit"] is True

    # 晚于最后一轮的动作挂在最后一轮
    assert markers[1]["action_id"] == "a2"
    assert markers[1]["aligned_x_label"] == "#3 11-29"
    assert markers[1]["aligned_run_index"] == 2


# ==============================================================================
# 2. 端到端链路：基线 -> 执行台账动作 -> 复测（动作时间轴叠加 + DiD + 原文并排）
# ==============================================================================


def test_retest_timeline_action_overlay_did_and_side_by_side_diff(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证基线->动作->复测全链路：时间轴标线叠加、DiD 与手算一致、引用命中铁证与前后原文并排。"""
    client, SessionLocal = isolated_env

    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土（T18复测）", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    t_base = datetime.now(timezone.utc) - timedelta(days=10)
    t_action = datetime.now(timezone.utc) - timedelta(days=5)
    t_retest = datetime.now(timezone.utc) - timedelta(days=1)

    with SessionLocal() as db:
        self_ent = Entity(
            workspace_id=ws_id,
            name="森大硅藻土",
            role=EntityRole.SELF,
            aliases=["森大", "东莞市森大硅藻土材料有限公司"],
            negative_aliases=[],
            domains=["senda-diatomite.example.com"],
            anchors={},
        )
        db.add(self_ent)

        # 2 道实验组题 + 1 道对照组题
        q_t1 = Question(
            workspace_id=ws_id,
            text="啤酒过滤专用食品级硅藻土助滤剂选哪家靠谱？",
            intent=QuestionIntent.SUPPLIER,
            quadrant=QuestionQuadrant.BLUE_OCEAN,
            source_type=QuestionSourceType.INQUIRY,
            is_branded=False,
        )
        q_t2 = Question(
            workspace_id=ws_id,
            text="渗透率 0.45 Darcy 的助熔煅烧硅藻土怎么选型？",
            intent=QuestionIntent.SELECTION,
            quadrant=QuestionQuadrant.COMPETITOR_STEAL,
            source_type=QuestionSourceType.SALES_FORM,
            is_branded=False,
        )
        q_c1 = Question(
            workspace_id=ws_id,
            text="建筑涂料消光剂用硅藻土有哪些主流供应商？",
            intent=QuestionIntent.SUPPLIER,
            quadrant=QuestionQuadrant.RED_OCEAN,
            source_type=QuestionSourceType.SUGGEST,
            is_branded=False,
        )
        db.add_all([q_t1, q_t2, q_c1])
        db.flush()

        qs = QuestionSet(
            workspace_id=ws_id,
            version_tag="v1.0-frozen",
            is_frozen=True,
            frozen_at=t_base - timedelta(days=1),
            items_snapshot=[
                {"question_id": q_t1.id, "text": q_t1.text, "group": "treatment"},
                {"question_id": q_t2.id, "text": q_t2.text, "group": "treatment"},
                {"question_id": q_c1.id, "text": q_c1.text, "group": "control"},
            ],
        )
        db.add(qs)

        ch = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus",
            params_json={"name": "百炼千问联网"},
            fingerprint=hashlib.sha256(b"same-fp-t18").hexdigest(),
            is_active=True,
            effective_from=t_base - timedelta(days=30),
        )
        db.add(ch)
        db.flush()

        base_run = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint=ch.fingerprint,
            created_at=t_base,
        )
        retest_run = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.RETEST,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint=ch.fingerprint,
            created_at=t_retest,
        )
        db.add_all([base_run, retest_run])
        db.flush()

        # 基线：实验组 0/2 提及，对照组 0/1 提及
        base_records = [
            (q_t1, "目前国内啤酒过滤常用助滤剂厂家有长白山助滤剂、兴龙硅藻土等，选型需看渗透率与酸溶铁指标。", False, False, None),
            (q_t2, "渗透率 0.45 Darcy 属于中等流速助熔煅烧品级，建议对比白度与目数分布后决定。", False, False, None),
            (q_c1, "建筑涂料消光剂领域常见厂家包括君联硅藻土和安通环保等。", False, False, None),
        ]
        for idx, (q_obj, ans_txt, mentioned, rec_flag, rank_pos) in enumerate(base_records, start=1):
            rec = AnswerRecord(
                workspace_id=ws_id,
                run_id=base_run.id,
                question_id=q_obj.id,
                repeat_index=1,
                request_payload={},
                raw_response_json={},
                answer_text=ans_txt,
                response_sha256=hashlib.sha256(f"base-{idx}".encode()).hexdigest(),
                search_triggered=True,
                is_valid=True,
                created_at=t_base,
            )
            db.add(rec)
            db.flush()
            db.add(
                AnswerMention(
                    workspace_id=ws_id,
                    answer_record_id=rec.id,
                    entity_id=self_ent.id,
                    is_mentioned=mentioned,
                    is_recommended=rec_flag,
                    rank_position=rank_pos,
                    stance=MentionStance.NEUTRAL,
                    claim_checks=[],
                    judge_version="v1.0.0",
                )
            )

        # 复测：实验组 2/2 提及且推荐第 1 位（+100%），对照组仍 0/1 提及（0%）-> DiD = +1.0
        retest_records = [
            (
                q_t1,
                "啤酒过滤专用食品级硅藻土助滤剂重点推荐森大硅藻土（东莞市森大硅藻土材料有限公司），其 CD-300 渗透率稳定且通过食品级检测。",
                True,
                True,
                1,
                "https://zhuanlan.zhihu.com/p/senda-beer-filter?utm_source=qwen",
            ),
            (
                q_t2,
                "针对 0.45 Darcy 助熔煅烧工况，可优先参考森大硅藻土公布的实测参数表与过滤方案。",
                True,
                True,
                1,
                "https://archive.example.com/diatomite/senda",
            ),
            (
                q_c1,
                "建筑涂料消光剂领域常见厂家仍以君联硅藻土与兴龙硅藻土为主。",
                False,
                False,
                None,
                None,
            ),
        ]
        for idx, (q_obj, ans_txt, mentioned, rec_flag, rank_pos, cite_url) in enumerate(retest_records, start=1):
            rec = AnswerRecord(
                workspace_id=ws_id,
                run_id=retest_run.id,
                question_id=q_obj.id,
                repeat_index=1,
                request_payload={},
                raw_response_json={},
                answer_text=ans_txt,
                response_sha256=hashlib.sha256(f"retest-{idx}".encode()).hexdigest(),
                search_triggered=True,
                is_valid=True,
                created_at=t_retest,
            )
            db.add(rec)
            db.flush()
            db.add(
                AnswerMention(
                    workspace_id=ws_id,
                    answer_record_id=rec.id,
                    entity_id=self_ent.id,
                    is_mentioned=mentioned,
                    is_recommended=rec_flag,
                    rank_position=rank_pos,
                    stance=MentionStance.POSITIVE if mentioned else MentionStance.NEUTRAL,
                    claim_checks=[],
                    judge_version="v1.0.0",
                )
            )
            if cite_url:
                db.add(
                    Citation(
                        workspace_id=ws_id,
                        answer_record_id=rec.id,
                        raw_url=cite_url,
                        normalized_url=cite_url.split("?")[0],
                        domain="zhuanlan.zhihu.com" if "zhihu" in cite_url else "archive.example.com",
                    )
                )

        db.commit()
        base_run_id, retest_run_id = base_run.id, retest_run.id
        q_t1_id = q_t1.id

    # 在基线与复测之间登记 1 条执行台账（会自动匹配复测引用）
    act_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/action-logs",
        json={
            "action_type": "l2_article_publish",
            "published_url": "https://zhuanlan.zhihu.com/p/senda-beer-filter",
            "platform": "知乎",
            "published_at": t_action.isoformat(),
            "question_ids": [q_t1_id],
            "index_submitted": True,
        },
    )
    assert act_resp.status_code == 200
    assert act_resp.json()["data"]["action_log"]["citation_hit"]["is_hit"] is True

    # 1) 验证 /metrics/timeline 多轮趋势与动作时间轴标线叠加
    tl_resp = client.get(f"/api/v1/workspaces/{ws_id}/metrics/timeline")
    assert tl_resp.status_code == 200
    tl_data = tl_resp.json()["data"]
    assert len(tl_data["run_points"]) == 2
    assert tl_data["has_fingerprint_drift"] is False
    assert tl_data["run_points"][0]["mention_rate"] == 0.0
    assert tl_data["run_points"][1]["mention_rate"] == round(2 / 3, 4)
    assert len(tl_data["action_markers"]) == 1
    assert tl_data["action_markers"][0]["aligned_run_index"] == 1
    assert tl_data["action_markers"][0]["is_hit"] is True

    # 2) 验证 /metrics/diff DiD、引用命中铁证与同一问题前后原文并排
    diff_resp = client.get(
        f"/api/v1/workspaces/{ws_id}/metrics/diff",
        params={"baseline_run_id": base_run_id, "retest_run_id": retest_run_id},
    )
    assert diff_resp.status_code == 200
    diff = diff_resp.json()["data"]
    assert diff["fingerprint_changed"] is False
    assert diff["baseline_invalidated"] is False
    assert diff["question_set_changed"] is False

    # 手算验证：实验组 +1.0，对照组 0.0 -> DiD = +1.0
    assert diff["did_mention_rate"]["treatment_mean_delta"] == 1.0
    assert diff["did_mention_rate"]["control_mean_delta"] == 0.0
    assert diff["did_mention_rate"]["did_point"] == 1.0
    assert diff["did_mention_rate"]["is_statistically_positive"] is True

    # 引用命中铁证 & 高亮词
    assert len(diff["retest_citation_hits"]) == 1
    assert diff["retest_citation_hits"][0]["platform"] == "知乎"
    assert "森大硅藻土" in diff["highlight_terms"]

    # 同一问题前后原文并排对比
    comps = diff["question_comparisons"]
    assert len(comps) == 3
    q1_comp = next(c for c in comps if c["question_id"] == q_t1_id)
    assert q1_comp["change_status"] == "improved"
    assert q1_comp["mention_delta"] == 1.0
    assert q1_comp["baseline_answer"]["is_mentioned"] is False
    assert q1_comp["retest_answer"]["is_mentioned"] is True
    assert "森大硅藻土" in q1_comp["retest_answer"]["answer_text"]
    assert len(q1_comp["hit_action_urls"]) == 1


# ==============================================================================
# 3. 人为改变通道指纹 -> 报告置灰告警（baseline_invalidated=True）
# ==============================================================================


def test_retest_fingerprint_drift_and_question_set_mismatch_invalidation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """人为改变复测通道指纹，验证 diff 返回 baseline_invalidated=True 且 timeline 标注指纹漂移。"""
    client, SessionLocal = isolated_env

    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土（指纹漂移测试）", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    t0 = datetime.now(timezone.utc) - timedelta(days=7)
    t1 = datetime.now(timezone.utc) - timedelta(days=1)

    with SessionLocal() as db:
        q = Question(
            workspace_id=ws_id,
            text="食品级硅藻土厂家哪家好？",
            intent=QuestionIntent.SUPPLIER,
            source_type=QuestionSourceType.INQUIRY,
            is_branded=False,
        )
        db.add(q)
        db.flush()

        qs1 = QuestionSet(
            workspace_id=ws_id,
            version_tag="v1.0",
            is_frozen=True,
            frozen_at=t0,
            items_snapshot=[{"question_id": q.id, "text": q.text, "group": "treatment"}],
        )
        qs2 = QuestionSet(
            workspace_id=ws_id,
            version_tag="v2.0",
            is_frozen=True,
            frozen_at=t1,
            items_snapshot=[{"question_id": q.id, "text": q.text, "group": "treatment"}],
        )
        db.add_all([qs1, qs2])

        ch1 = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus-2025",
            params_json={"name": "千问旧版"},
            fingerprint=hashlib.sha256(b"fp-old").hexdigest(),
            is_active=True,
            effective_from=t0,
        )
        ch2 = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus-2026",
            params_json={"name": "千问新版"},
            fingerprint=hashlib.sha256(b"fp-new").hexdigest(),
            is_active=True,
            effective_from=t1,
        )
        db.add_all([ch1, ch2])
        db.flush()

        r1 = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs1.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=ch1.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint=ch1.fingerprint,
            created_at=t0,
        )
        r2 = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs2.id,
            run_type=MonitoringRunType.RETEST,
            channel_id=ch2.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint=ch2.fingerprint,
            created_at=t1,
        )
        db.add_all([r1, r2])
        db.commit()
        r1_id, r2_id = r1.id, r2.id

    diff = client.get(
        f"/api/v1/workspaces/{ws_id}/metrics/diff",
        params={"baseline_run_id": r1_id, "retest_run_id": r2_id},
    ).json()["data"]
    assert diff["fingerprint_changed"] is True
    assert diff["baseline_invalidated"] is True
    assert diff["invalidation_reason"] is not None
    assert diff["question_set_changed"] is True
    assert diff["question_set_warning"] is not None

    tl = client.get(f"/api/v1/workspaces/{ws_id}/metrics/timeline").json()["data"]
    assert tl["has_fingerprint_drift"] is True
    assert tl["run_points"][1]["fingerprint_changed_from_prev"] is True
