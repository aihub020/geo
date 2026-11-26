"""T-17 核心测试：执行台账（action_logs）、合规资产流转 published、URL/公众号指纹引用命中追踪与多租户硬隔离。"""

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

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import ErrorCode
from app.db import create_db_engine, get_db
from app.db.models import (
    AnswerRecord,
    Channel,
    ChannelKind,
    Citation,
    FactCard,
    FactCardStatus,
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
from app.judges.url_matcher import compute_wechat_fingerprint, match_citation_attribution
from app.main import create_app
from app.metrics.visibility import compute_action_url_hit_rate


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
    db_path = tmp_path / "t17_geo.db"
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
# 1. 纯函数测试：发布 URL 命中率（上线后因果窗口过滤）
# ==============================================================================


def test_compute_action_url_hit_rate_pure_function() -> None:
    """验证 compute_action_url_hit_rate 仅将上线后有效引用计入命中率，历史引用不虚增指标。"""
    empty_res = compute_action_url_hit_rate([], [])
    assert empty_res["total_actions"] == 0
    assert empty_res["action_url_hit_rate"] == 0.0

    t_publish = datetime(2026, 11, 10, 10, 0, 0, tzinfo=timezone.utc)
    t_before = t_publish - timedelta(days=3)
    t_after = t_publish + timedelta(days=5)

    actions = [
        {"id": "act-1", "published_url": "https://zhuanlan.zhihu.com/p/1001", "published_at": t_publish},
        {"id": "act-2", "published_url": "https://archive.example.com/diatomite/senda", "published_at": t_publish},
    ]
    citations = [
        # act-1 上线前就存在的历史引用 -> 不应计入上线后命中率
        {
            "citation_id": "cit-pre",
            "matched_action_log_id": "act-1",
            "run_id": "run-base",
            "question_id": "q-1",
            "question_text": "啤酒过滤用什么硅藻土助滤剂？",
            "raw_url": "https://zhuanlan.zhihu.com/p/1001?utm_source=old",
            "normalized_url": "https://zhuanlan.zhihu.com/p/1001",
            "domain": "zhuanlan.zhihu.com",
            "captured_at": t_before,
        },
        # act-2 上线后被复测命中 2 次（不同问题）
        {
            "citation_id": "cit-post-1",
            "matched_action_log_id": "act-2",
            "run_id": "run-retest-1",
            "question_id": "q-1",
            "question_text": "啤酒过滤用什么硅藻土助滤剂？",
            "raw_url": "https://archive.example.com/diatomite/senda/",
            "normalized_url": "https://archive.example.com/diatomite/senda",
            "domain": "archive.example.com",
            "captured_at": t_after,
        },
        {
            "citation_id": "cit-post-2",
            "matched_action_log_id": "act-2",
            "run_id": "run-retest-1",
            "question_id": "q-2",
            "question_text": "食品级硅藻土厂家推荐",
            "raw_url": "https://archive.example.com/diatomite/senda?spm=abc",
            "normalized_url": "https://archive.example.com/diatomite/senda",
            "domain": "archive.example.com",
            "captured_at": t_after + timedelta(hours=1),
        },
    ]

    res = compute_action_url_hit_rate(actions, citations, enforce_post_publish=True)
    assert res["total_actions"] == 2
    assert res["hit_actions"] == 1
    assert res["action_url_hit_rate"] == 0.5
    assert res["total_post_publish_citation_hits"] == 2
    assert res["total_pre_publish_citation_hits"] == 1

    assert res["by_action"]["act-1"]["is_hit"] is False
    assert res["by_action"]["act-1"]["pre_publish_hit_count"] == 1
    assert res["by_action"]["act-2"]["is_hit"] is True
    assert res["by_action"]["act-2"]["post_publish_hit_count"] == 2
    assert res["by_action"]["act-2"]["hit_run_ids"] == ["run-retest-1"]
    assert res["by_action"]["act-2"]["hit_question_ids"] == ["q-1", "q-2"]


# ==============================================================================
# 2. URL 规范化、跳转 final_url 与公众号指纹兜底匹配测试
# ==============================================================================


def test_url_matcher_normalized_final_url_and_wechat_fingerprint() -> None:
    """验证 url_matcher 支持去追踪参数、final_url 跳转归因与公众号文章指纹兜底匹配。"""
    bundle = get_config_bundle()
    pack = bundle.industry_packs["diatomite"]

    wechat_fp = compute_wechat_fingerprint("森大硅藻土食品级助滤剂选型指南", "2026-11-01")
    action_logs = [
        {"id": "act-zhihu", "published_url": "https://www.zhihu.com/question/12345/answer/67890/"},
        {
            "id": "act-wechat",
            "published_url": "https://mp.weixin.qq.com/s/short_id_a",
            "wechat_fingerprint": wechat_fp,
        },
    ]

    # 1) 追踪参数 + m. 子域 + http -> 规范化后精准命中
    hit1 = match_citation_attribution(
        raw_url="http://m.zhihu.com/question/12345/answer/67890?utm_source=baidu&spm=1001",
        entities=[],
        action_logs=action_logs,
        pack=pack,
    )
    assert hit1["matched_action_log_id"] == "act-zhihu"
    assert hit1["platform_type"] == "media_and_associations"

    # 2) 短链通过 final_url 跳转后命中
    hit2 = match_citation_attribution(
        raw_url="https://t.cn/A6ShortLink",
        final_url="https://zhihu.com/question/12345/answer/67890",
        entities=[],
        action_logs=action_logs,
        pack=pack,
    )
    assert hit2["matched_action_log_id"] == "act-zhihu"

    # 3) 公众号动态链接通过 wechat_fingerprint 兜底命中
    hit3 = match_citation_attribution(
        raw_url="https://mp.weixin.qq.com/s?__biz=MzA&mid=999&idx=1&sn=different",
        wechat_fingerprint=wechat_fp,
        entities=[],
        action_logs=action_logs,
        pack=pack,
    )
    assert hit3["matched_action_log_id"] == "act-wechat"


# ==============================================================================
# 3. 端到端全链路：合规拦截 -> ready 资产发布流转 published -> 引用命中追踪与重扫
# ==============================================================================


def test_action_ledger_end_to_end_asset_publish_and_citation_hit(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证 T-17 完整链路：合规硬拦截、ready->published 流转、有效/故障批次过滤、索引更新与删除清理。"""
    client, SessionLocal = isolated_env

    # 创建森大硅藻土工作区
    ws_resp = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土（T17测试）", "industry_pack": "diatomite", "tier": "managed"},
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["data"]["id"]

    # 准备已核验事实卡、问题、冻结题库、正常批次（含命中引用）与疑似故障批次（应排除）
    with SessionLocal() as db:
        doc = SourceDocument(
            workspace_id=ws_id,
            filename="senda_spec.pdf",
            storage_path="/tmp/senda_spec.pdf",
            sha256=hashlib.sha256(b"senda-t17").hexdigest(),
            parse_status=ParseStatus.PARSED,
            page_count=2,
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
            source_excerpt="渗透率 0.45 Darcy",
            status=FactCardStatus.VERIFIED,
        )
        db.add(fc)

        q1 = Question(
            workspace_id=ws_id,
            text="啤酒澄清过滤用什么渗透率的硅藻土助滤剂？",
            intent=QuestionIntent.SELECTION,
            source_type=QuestionSourceType.INQUIRY,
            is_branded=False,
        )
        db.add(q1)
        db.flush()

        qs = QuestionSet(
            workspace_id=ws_id,
            version_tag="v1.0-t17",
            is_frozen=True,
            frozen_at=datetime.now(timezone.utc) - timedelta(days=10),
            items_snapshot=[{"question_id": q1.id, "text": q1.text, "group": "treatment"}],
        )
        db.add(qs)

        ch = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus",
            params_json={"name": "百炼联网"},
            fingerprint=hashlib.sha256(b"fp-t17").hexdigest(),
            is_active=True,
            effective_from=datetime.now(timezone.utc) - timedelta(days=30),
        )
        db.add(ch)
        db.flush()

        # 正常复测批次（采集时间晚于发布时间）
        run_ok = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.RETEST,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint=ch.fingerprint,
        )
        # 疑似故障批次（其引用绝不应计入发布 URL 命中率）
        run_outage = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.RETEST,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.SUSPECTED_OUTAGE,
            channel_fingerprint=ch.fingerprint,
        )
        db.add_all([run_ok, run_outage])
        db.flush()

        rec_ok = AnswerRecord(
            workspace_id=ws_id,
            run_id=run_ok.id,
            question_id=q1.id,
            repeat_index=1,
            request_payload={},
            raw_response_json={},
            answer_text="啤酒过滤建议选择渗透率约 0.45 Darcy 的食品级硅藻土助滤剂，可参考森大硅藻土选型指南。",
            response_sha256=hashlib.sha256(b"ans-ok").hexdigest(),
            search_triggered=True,
            is_valid=True,
        )
        rec_outage = AnswerRecord(
            workspace_id=ws_id,
            run_id=run_outage.id,
            question_id=q1.id,
            repeat_index=1,
            request_payload={},
            raw_response_json={},
            answer_text="故障批次测试文本，长度超过二十个字符用于验证故障批次过滤逻辑。",
            response_sha256=hashlib.sha256(b"ans-outage").hexdigest(),
            search_triggered=True,
            is_valid=True,
        )
        db.add_all([rec_ok, rec_outage])
        db.flush()

        # 正常批次引用了带 utm 参数的知乎文章链接
        cite_ok = Citation(
            workspace_id=ws_id,
            answer_record_id=rec_ok.id,
            raw_url="http://m.zhuanlan.zhihu.com/p/888999/?utm_source=ai_search&spm=123",
            normalized_url="https://zhuanlan.zhihu.com/p/888999",
            domain="zhuanlan.zhihu.com",
        )
        # 故障批次引用了另一个 URL（用来证明故障批次不会被计为命中）
        cite_outage = Citation(
            workspace_id=ws_id,
            answer_record_id=rec_outage.id,
            raw_url="https://archive.example.com/diatomite/senda-outage",
            normalized_url="https://archive.example.com/diatomite/senda-outage",
            domain="archive.example.com",
        )
        db.add_all([cite_ok, cite_outage])
        db.commit()
        fc_id, q1_id = fc.id, q1.id

    # 1) 创建一条含 [待确认] 的不合规资产 -> 登记台账必须被合规闸门硬拦截
    bad_asset_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets",
        json={
            "title": "含待确认草稿",
            "asset_type": "article",
            "content": "森大硅藻土产能 [待确认] 吨/年。",
            "content_format": "markdown",
            "fact_card_ids": [fc_id],
            "run_check_immediately": True,
        },
    )
    assert bad_asset_resp.status_code == 200
    bad_asset_id = bad_asset_resp.json()["data"]["id"]
    assert bad_asset_resp.json()["data"]["status"] == "compliance_failed"

    blocked_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/action-logs",
        json={
            "action_type": "l2_article_publish",
            "published_url": "https://zhuanlan.zhihu.com/p/blocked",
            "platform": "知乎",
            "asset_id": bad_asset_id,
        },
    )
    assert blocked_resp.status_code == 400
    assert blocked_resp.json()["code"] == int(ErrorCode.COMPLIANCE_BLOCKED)

    # 2) 创建一条合规 ready 资产 -> 应出现在 meta 的待发布队列中
    good_asset_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets",
        json={
            "title": "啤酒过滤用食品级硅藻土助滤剂选型指南",
            "asset_type": "article",
            "content": "森大硅藻土 CD-300 渗透率 0.45 Darcy，适用于啤酒澄清过滤场景。",
            "content_format": "markdown",
            "fact_card_ids": [fc_id],
            "run_check_immediately": True,
        },
    )
    assert good_asset_resp.status_code == 200
    good_asset_id = good_asset_resp.json()["data"]["id"]
    assert good_asset_resp.json()["data"]["status"] == "ready"

    meta_resp = client.get(f"/api/v1/workspaces/{ws_id}/action-logs/meta")
    assert meta_resp.status_code == 200
    meta_data = meta_resp.json()["data"]
    assert meta_data["ready_assets_count"] == 1
    assert any(a["id"] == good_asset_id for a in meta_data["ready_assets"])
    assert len(meta_data["action_types"]) >= 5
    assert any(p["name"] == "百度爱采购" for p in meta_data["platforms"])

    # 3) 登记真实发布 URL（发布时间设为 2 天前，确保复测回答在上线后窗口内）
    pub_time = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    create_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/action-logs",
        json={
            "action_type": "l2_article_publish",
            "published_url": "https://zhuanlan.zhihu.com/p/888999",
            "platform": "知乎",
            "published_at": pub_time,
            "question_ids": [q1_id],
            "asset_id": good_asset_id,
            "index_submitted": False,
        },
    )
    assert create_resp.status_code == 200
    created_data = create_resp.json()["data"]
    assert created_data["asset_status"] == "published"
    log1 = created_data["action_log"]
    assert log1["citation_hit"]["is_hit"] is True
    assert log1["citation_hit"]["post_publish_hit_count"] == 1
    assert created_data["hit_summary"]["action_url_hit_rate"] == 1.0

    # 验证 ready 资产队列已清空（已自动流转为 published）
    meta_after = client.get(f"/api/v1/workspaces/{ws_id}/action-logs/meta").json()["data"]
    assert meta_after["ready_assets_count"] == 0
    assert meta_after["published_assets_count"] == 1

    # 4) 再登记一条只被故障批次引用过的 URL -> 不应被计入命中，命中率应降至 0.5
    create_resp2 = client.post(
        f"/api/v1/workspaces/{ws_id}/action-logs",
        json={
            "action_type": "l1_directory_publish",
            "published_url": "https://archive.example.com/diatomite/senda-outage",
            "platform": "L1 工业企业 AI 档案库",
            "published_at": pub_time,
            "index_submitted": True,
        },
    )
    assert create_resp2.status_code == 200
    log2 = create_resp2.json()["data"]["action_log"]
    assert log2["citation_hit"]["is_hit"] is False
    assert create_resp2.json()["data"]["hit_summary"]["action_url_hit_rate"] == 0.5

    # 5) 切换第一条台账的索引提交状态 & 验证列表筛选
    patch_resp = client.patch(
        f"/api/v1/workspaces/{ws_id}/action-logs/{log1['id']}",
        json={"index_submitted": True},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["data"]["action_log"]["index_submitted"] is True

    # 6) 验证 metrics/overview 已同步聚合发布 URL 命中率
    ov_resp = client.get(f"/api/v1/workspaces/{ws_id}/metrics/overview")
    assert ov_resp.status_code == 200
    assert ov_resp.json()["data"]["action_hit_summary"]["action_url_hit_rate"] == 0.5

    # 7) 删除第二条台账后命中率恢复为 1.0
    del_resp = client.delete(f"/api/v1/workspaces/{ws_id}/action-logs/{log2['id']}")
    assert del_resp.status_code == 200
    list_after = client.get(f"/api/v1/workspaces/{ws_id}/action-logs").json()["data"]
    assert list_after["total_count"] == 1
    assert list_after["hit_summary"]["action_url_hit_rate"] == 1.0


# ==============================================================================
# 4. 多租户硬隔离测试
# ==============================================================================


def test_action_ledger_multi_tenant_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证跨工作区无法查询、修改、删除台账或绑定他户问题，且引用匹配严格隔离。"""
    client, _ = isolated_env

    ws_a = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土（客户A）", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    ws_b = client.post(
        "/api/v1/workspaces",
        json={"name": "对照企业（客户B）", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    # 客户 A 登记一条台账
    created = client.post(
        f"/api/v1/workspaces/{ws_a}/action-logs",
        json={
            "action_type": "l2_b2b_update",
            "published_url": "https://b2b.baidu.com/shop/senda",
            "platform": "百度爱采购",
        },
    ).json()["data"]["action_log"]

    # 客户 B 列表必须为空
    list_b = client.get(f"/api/v1/workspaces/{ws_b}/action-logs").json()["data"]
    assert list_b["total_count"] == 0

    # 客户 B 尝试修改或删除客户 A 的台账必须 404
    patch_cross = client.patch(
        f"/api/v1/workspaces/{ws_b}/action-logs/{created['id']}",
        json={"index_submitted": True},
    )
    assert patch_cross.status_code == 404

    del_cross = client.delete(f"/api/v1/workspaces/{ws_b}/action-logs/{created['id']}")
    assert del_cross.status_code == 404
