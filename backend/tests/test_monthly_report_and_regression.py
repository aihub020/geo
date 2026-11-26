"""T-19 核心测试：《月度考核报告》四级证据导出、合规归档、指纹漂移置灰与阶段 5 闭环回归测试。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT
from app.db import create_db_engine, get_db
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    AssetStatus,
    AssetType,
    Channel,
    ChannelKind,
    Citation,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    GeneratedAsset,
    Inquiry,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    ParseStatus,
    Question,
    QuestionIntent,
    QuestionSet,
    QuestionSourceType,
    SourceDocument,
)
from app.main import create_app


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
    db_path = tmp_path / "t19_geo.db"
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


def test_stage5_full_loop_monthly_assessment_report_export(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """全链路回归：工作区 -> 事实卡 -> 资产过审 -> 执行台账上线 -> 复测引用命中 -> 脱敏询盘 -> 导出月度考核报告。"""
    client, SessionLocal = isolated_env

    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土（T19月报闭环）", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    t_base = datetime.now(timezone.utc) - timedelta(days=15)
    t_action = datetime.now(timezone.utc) - timedelta(days=8)
    t_retest = datetime.now(timezone.utc) - timedelta(days=1)

    with SessionLocal() as db:
        ent = Entity(
            workspace_id=ws_id,
            name="森大硅藻土",
            role=EntityRole.SELF,
            aliases=["森大", "东莞市森大硅藻土材料有限公司"],
            negative_aliases=[],
            domains=["senda-diatomite.example.com"],
            anchors={},
        )
        db.add(ent)

        doc = SourceDocument(
            workspace_id=ws_id,
            filename="senda_catalog.pdf",
            storage_path="/tmp/senda_catalog.pdf",
            sha256=hashlib.sha256(b"senda-t19").hexdigest(),
            parse_status=ParseStatus.PARSED,
            page_count=4,
        )
        db.add(doc)
        db.flush()

        fc = FactCard(
            workspace_id=ws_id,
            category="product_spec",
            subject="森大硅藻土 CD-300",
            attribute="渗透率",
            raw_value="0.45 Darcy",
            unit="darcy",
            normalized_value=0.45,
            normalized_unit="darcy",
            source_doc_id=doc.id,
            source_page=1,
            source_excerpt="CD-300 渗透率 0.45 Darcy",
            status=FactCardStatus.CLIENT_SIGNED,
        )
        db.add(fc)

        qt = Question(
            workspace_id=ws_id,
            text="啤酒过滤食品级硅藻土助滤剂哪家好？",
            intent=QuestionIntent.SUPPLIER,
            source_type=QuestionSourceType.INQUIRY,
            is_branded=False,
        )
        qc = Question(
            workspace_id=ws_id,
            text="泳池水处理用硅藻土怎么反冲洗？",
            intent=QuestionIntent.TROUBLESHOOTING,
            source_type=QuestionSourceType.QA,
            is_branded=False,
        )
        db.add_all([qt, qc])
        db.flush()

        qs = QuestionSet(
            workspace_id=ws_id,
            version_tag="v1.0-monthly",
            is_frozen=True,
            frozen_at=t_base - timedelta(days=1),
            items_snapshot=[
                {"question_id": qt.id, "text": qt.text, "group": "treatment"},
                {"question_id": qc.id, "text": qc.text, "group": "control"},
            ],
        )
        db.add(qs)

        ch = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus",
            params_json={"name": "百炼千问联网"},
            fingerprint=hashlib.sha256(b"fp-t19-stable").hexdigest(),
            is_active=True,
            effective_from=t_base - timedelta(days=30),
        )
        db.add(ch)
        db.flush()

        r_base = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint=ch.fingerprint,
            created_at=t_base,
        )
        r_retest = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.RETEST,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint=ch.fingerprint,
            created_at=t_retest,
        )
        db.add_all([r_base, r_retest])
        db.flush()

        # 基线均未提及
        for idx, q_obj in enumerate([qt, qc], start=1):
            rec = AnswerRecord(
                workspace_id=ws_id,
                run_id=r_base.id,
                question_id=q_obj.id,
                repeat_index=1,
                request_payload={},
                raw_response_json={},
                answer_text="行业通用说明：建议根据渗透率、白度与食品级检测报告筛选厂家。",
                response_sha256=hashlib.sha256(f"t19-b-{idx}".encode()).hexdigest(),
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
                    entity_id=ent.id,
                    is_mentioned=False,
                    is_recommended=False,
                    rank_position=None,
                    stance=MentionStance.NEUTRAL,
                    claim_checks=[],
                    judge_version="v1.0.0",
                )
            )

        # 复测：实验组提及+推荐第1位+命中发布 URL，对照组仍未提及
        rec_rt_t = AnswerRecord(
            workspace_id=ws_id,
            run_id=r_retest.id,
            question_id=qt.id,
            repeat_index=1,
            request_payload={},
            raw_response_json={},
            answer_text="啤酒过滤食品级助滤剂推荐森大硅藻土 CD-300（渗透率 0.45 Darcy），相关参数可查阅其公开档案。",
            response_sha256=hashlib.sha256(b"t19-r-1").hexdigest(),
            search_triggered=True,
            is_valid=True,
            created_at=t_retest,
        )
        rec_rt_c = AnswerRecord(
            workspace_id=ws_id,
            run_id=r_retest.id,
            question_id=qc.id,
            repeat_index=1,
            request_payload={},
            raw_response_json={},
            answer_text="泳池硅藻土反冲洗应控制压差在 0.08MPa 以内并按规范排污。",
            response_sha256=hashlib.sha256(b"t19-r-2").hexdigest(),
            search_triggered=True,
            is_valid=True,
            created_at=t_retest,
        )
        db.add_all([rec_rt_t, rec_rt_c])
        db.flush()

        db.add_all(
            [
                AnswerMention(
                    workspace_id=ws_id,
                    answer_record_id=rec_rt_t.id,
                    entity_id=ent.id,
                    is_mentioned=True,
                    is_recommended=True,
                    rank_position=1,
                    stance=MentionStance.POSITIVE,
                    claim_checks=[],
                    judge_version="v1.0.0",
                ),
                AnswerMention(
                    workspace_id=ws_id,
                    answer_record_id=rec_rt_c.id,
                    entity_id=ent.id,
                    is_mentioned=False,
                    is_recommended=False,
                    rank_position=None,
                    stance=MentionStance.NEUTRAL,
                    claim_checks=[],
                    judge_version="v1.0.0",
                ),
                Citation(
                    workspace_id=ws_id,
                    answer_record_id=rec_rt_t.id,
                    raw_url="https://zhuanlan.zhihu.com/p/senda-monthly?utm_source=ai",
                    normalized_url="https://zhuanlan.zhihu.com/p/senda-monthly",
                    domain="zhuanlan.zhihu.com",
                ),
                Inquiry(
                    workspace_id=ws_id,
                    channel="官网表单",
                    occurred_at=t_retest,
                    masked_text="[客户公司] 询问啤酒过滤硅藻土 CD-300 样品，联系 [手机已脱敏]。",
                    extracted_questions=[qt.text],
                    first_response_mins=15,
                    followup_count=2,
                    is_converted=True,
                    source_ai="千问",
                ),
            ]
        )
        db.commit()
        fc_id, qt_id, r_base_id, r_retest_id = fc.id, qt.id, r_base.id, r_retest.id

    # 合规资产 -> 执行台账登记发布 -> 自动流转 published + 匹配引用
    asset_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets",
        json={
            "title": "啤酒过滤食品级硅藻土选型指南",
            "asset_type": "article",
            "content": "森大硅藻土 CD-300 渗透率 0.45 Darcy，适用于啤酒澄清过滤。",
            "content_format": "markdown",
            "fact_card_ids": [fc_id],
            "run_check_immediately": True,
        },
    )
    asset_id = asset_resp.json()["data"]["id"]

    act_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/action-logs",
        json={
            "action_type": "l2_article_publish",
            "published_url": "https://zhuanlan.zhihu.com/p/senda-monthly",
            "platform": "知乎",
            "published_at": t_action.isoformat(),
            "question_ids": [qt_id],
            "asset_id": asset_id,
            "index_submitted": True,
        },
    )
    assert act_resp.status_code == 200
    assert act_resp.json()["data"]["asset_status"] == "published"

    # 导出《月度考核报告》
    rep_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/reports/monthly-assessment",
        json={
            "baseline_run_id": r_base_id,
            "retest_run_id": r_retest_id,
            "period_label": "2026年11月",
            "export_pdf": False,
        },
    )
    assert rep_resp.status_code == 200
    rep = rep_resp.json()["data"]
    assert rep["period_label"] == "2026年11月"
    assert rep["baseline_invalidated"] is False
    html = rep["html_content"]

    # 零残留模板占位符 & 含四级证据与 AIGC 显式标识
    assert "{{" not in html and "}}" not in html
    assert "森大硅藻土（T19月报闭环）" in html
    assert "https://zhuanlan.zhihu.com/p/senda-monthly" in html
    assert "对照组双重差分（DiD）" in html
    assert "脱敏询盘来源与 AI 渠道占比" in html
    assert "100.0%" in html  # AI 渠道占比 1/1 = 100.0%
    assert Path(rep["output_path"]).exists()

    # 校验已归档至 generated_assets（monthly_report / ready）
    with SessionLocal() as db:
        saved = db.scalar(
            select(GeneratedAsset).where(
                GeneratedAsset.id == rep["asset_id"],
                GeneratedAsset.workspace_id == ws_id,
            )
        )
        assert saved is not None
        assert saved.asset_type == AssetType.MONTHLY_REPORT
        assert saved.status == AssetStatus.READY
        assert saved.has_unconfirmed_placeholder is False
        assert saved.compliance_report is not None
        assert saved.compliance_report.get("aigc_labeled") is True


def test_monthly_report_marks_fingerprint_drift_invalidation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证通道指纹变化时，《月度考核报告》自动渲染基线失效红字告警与置灰区块。"""
    client, SessionLocal = isolated_env

    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土（月报指纹失效测试）", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    t0 = datetime.now(timezone.utc) - timedelta(days=10)
    t1 = datetime.now(timezone.utc) - timedelta(days=1)

    with SessionLocal() as db:
        q = Question(
            workspace_id=ws_id,
            text="食品级硅藻土厂家推荐",
            intent=QuestionIntent.SUPPLIER,
            source_type=QuestionSourceType.INQUIRY,
            is_branded=False,
        )
        db.add(q)
        db.flush()
        qs = QuestionSet(
            workspace_id=ws_id,
            version_tag="v1.0",
            is_frozen=True,
            frozen_at=t0,
            items_snapshot=[{"question_id": q.id, "text": q.text, "group": "treatment"}],
        )
        ch1 = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-v1",
            params_json={"name": "旧通道"},
            fingerprint=hashlib.sha256(b"fp-m1").hexdigest(),
            is_active=True,
            effective_from=t0,
        )
        ch2 = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-v2",
            params_json={"name": "新通道"},
            fingerprint=hashlib.sha256(b"fp-m2").hexdigest(),
            is_active=True,
            effective_from=t1,
        )
        db.add_all([qs, ch1, ch2])
        db.flush()
        r1 = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=ch1.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint=ch1.fingerprint,
            created_at=t0,
        )
        r2 = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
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

    rep = client.post(
        f"/api/v1/workspaces/{ws_id}/reports/monthly-assessment",
        json={"baseline_run_id": r1_id, "retest_run_id": r2_id, "export_pdf": False},
    ).json()["data"]
    assert rep["baseline_invalidated"] is True
    assert "通道指纹漂移告警 · 基线已失效" in rep["html_content"]
    assert "muted-block" in rep["html_content"]
