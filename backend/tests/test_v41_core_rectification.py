"""v4.1 一次性核心整改全链路回归测试（100% 离线 Mock/fixtures，零在线付费 API 调用）。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
from pathlib import Path
import json

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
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
    FactCard,
    FactCardStatus,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    OpportunityCard,
    OpportunityConfidence,
    OpportunityStatus,
    Question,
    QuestionIntent,
    QuestionSet,
    QuestionSourceType,
    SourceDocument,
)
from app.main import create_app
from app.providers.crawl.website_auditor import FetchResponse, run_geo_whitebox_audit


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def v41_env(tmp_path: Path) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    db_path = tmp_path / "v41_geo.db"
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


def test_dual_industry_isolation_publish_gate_memories_and_watches(
    v41_env: tuple[TestClient, sessionmaker],
) -> None:
    """验收点 1 & 2：双行业隔离 + 发布闸门 + 纠偏记忆（含机会卡驳回自动写入）+ 同行监控 Diff。"""
    client, SessionLocal = v41_env

    # 新建 2 家不同行业企业：材料厂 vs 机械设备厂
    ws_mat = client.post(
        "/api/v1/workspaces",
        json={
            "name": "华东特种陶瓷材料厂",
            "industry_pack": "diatomite",
            "tier": "managed",
            "exclusive_scope": {"products": ["氧化铝陶瓷滤芯"], "regions": ["华东"]},
        },
    ).json()["data"]
    ws_mach = client.post(
        "/api/v1/workspaces",
        json={
            "name": "星辰精密包装机械有限公司",
            "industry_pack": "diatomite",
            "tier": "managed",
            "exclusive_scope": {"products": ["高速伺服给袋包装机"], "regions": ["华南"]},
        },
    ).json()["data"]

    # 1. 发布闸门切换
    gate_res = client.patch(
        f"/api/v1/workspaces/{ws_mat['id']}/publish-gate",
        json={"published_to_client": True, "published_by": "王顾问", "audit_note": "首轮实测已核验"},
    )
    assert gate_res.status_code == 200
    assert gate_res.json()["data"]["published_to_client"] is True

    # 2. 纠偏记忆 CRUD 与多租户隔离
    m_res = client.post(
        f"/api/v1/workspaces/{ws_mach['id']}/memories",
        json={"category": "boundary", "content": "不做半自动脚踏封口机，只做全自动伺服高速产线"},
    )
    assert m_res.status_code == 201
    mem_id = m_res.json()["data"]["id"]

    assert len(client.get(f"/api/v1/workspaces/{ws_mach['id']}/memories").json()["data"]) == 1
    assert len(client.get(f"/api/v1/workspaces/{ws_mat['id']}/memories").json()["data"]) == 0

    upd = client.patch(
        f"/api/v1/workspaces/{ws_mach['id']}/memories/{mem_id}",
        json={"content": "专注全自动伺服给袋包装机，不承接低端手动设备"},
    )
    assert upd.status_code == 200
    assert "全自动伺服给袋包装机" in upd.json()["data"]["content"]

    # 3. 蓝海机会卡驳回自动写入纠偏记忆
    with SessionLocal() as db:
        card = OpportunityCard(
            workspace_id=ws_mach["id"],
            title="小型家用真空封口机蓝海",
            summary="C端家用小设备需求上升",
            scores_json={"demand": 0.8},
            total_score=0.75,
            confidence=OpportunityConfidence.HYPOTHESIS,
            status=OpportunityStatus.NEW,
        )
        db.add(card)
        db.commit()
        card_id = card.id

    dismiss_res = client.patch(
        f"/api/v1/workspaces/{ws_mach['id']}/opportunities/{card_id}",
        json={"status": "dismissed", "dismiss_reason": "我司只做工业产线，不碰家用 C 端小家电"},
    )
    assert dismiss_res.status_code == 200
    assert "correction_memory_added" in dismiss_res.json()["data"]
    mems_after = client.get(f"/api/v1/workspaces/{ws_mach['id']}/memories").json()["data"]
    assert any("不碰家用 C 端小家电" in m["content"] for m in mems_after)

    # 4. 同行关键页监控 + changedetection.io 真实同步（无假 mock 变动）
    w_res = client.post(
        f"/api/v1/workspaces/{ws_mach['id']}/competitor-watches",
        json={"entity_name": "宏达智能包装", "url": "https://hongda-pack.example.com/products"},
    )
    assert w_res.status_code == 201
    sync_res = client.post(
        f"/api/v1/workspaces/{ws_mach['id']}/competitor-watches/sync",
        json={"mode": "live"},
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["data"]["mode"] == "live"
    assert len(sync_res.json()["data"]["items"]) == 1


def test_whitebox_geo_auditor_and_platform_true_formats(
    v41_env: tuple[TestClient, sessionmaker],
) -> None:
    """验收点 4：GEO 白盒 5 项体检仪 + 参数变更重编译 catalog.json + 分平台真格式与后台说明书。"""
    client, SessionLocal = v41_env

    # 1. 纯规则 GEO 白盒 5 项硬指标体检
    class _FakeFetcher:
        def fetch(self, url: str, timeout_s: float) -> FetchResponse:
            if url.endswith("/robots.txt"):
                return FetchResponse(url=url, status_code=200, text="User-agent: GPTBot\nDisallow: /\n")
            if url.endswith("/llms.txt"):
                return FetchResponse(url=url, status_code=404, text="")
            return FetchResponse(
                url=url,
                status_code=200,
                text=(
                    "<html><head><title>测试机械厂</title>"
                    "<script type='application/ld+json'>{\"@type\":\"Organization\"}</script></head>"
                    "<body><div id='root'></div><script>app()</script><script>init()</script>"
                    "<img src='a.jpg' alt='产品参数'><img src='b.jpg'><img src='c.jpg'></body></html>"
                ),
            )

    wb = run_geo_whitebox_audit("https://mech-demo.example.com", fetcher=_FakeFetcher())
    assert len(wb["metrics"]) == 5
    metric_map = {m["key"]: m for m in wb["metrics"]}
    assert metric_map["robots_ai_allow"]["status"] == "fail"
    assert metric_map["llms_txt"]["status"] == "info"
    assert metric_map["llms_txt"]["deduction"] == 0
    assert metric_map["js_render_loss"]["status"] == "fail"
    assert metric_map["html_table_params"]["status"] == "fail"
    assert wb["total_score"] < 40

    # 2. 创建机械设备工作区 -> 写事实卡 -> 编译协议包 -> 改参数重编译验证 catalog.json 实时更新
    ws = client.post(
        "/api/v1/workspaces",
        json={
            "name": "精工自动化包装设备厂",
            "industry_pack": "diatomite",
            "tier": "managed",
            "exclusive_scope": {"products": ["全自动立式包装机"], "regions": []},
        },
    ).json()["data"]

    with SessionLocal() as db:
        doc = SourceDocument(
            workspace_id=ws["id"],
            filename="产品手册.pdf",
            storage_path="test/mech.pdf",
            sha256="b" * 64,
        )
        db.add(doc)
        db.flush()
        fc = FactCard(
            workspace_id=ws["id"],
            category="product_spec",
            subject="JG-800 立式包装机",
            attribute="包装速度",
            raw_value="80",
            unit="袋/分钟",
            source_doc_id=doc.id,
            status=FactCardStatus.VERIFIED,
        )
        db.add(fc)
        db.commit()
        fc_id = fc.id

    comp1 = client.post(f"/api/v1/workspaces/{ws['id']}/directory/compile", json={}).json()["data"]
    assert "80" in comp1["previews"]["catalog_json"]
    assert comp1["validation"]["schema_jsonld"]["valid"] is True
    assert comp1["validation"]["catalog_json"]["valid"] is True
    assert comp1["validation"]["nlweb_mcp"]["valid"] is True

    # 修改参数值并重新编译，验证 catalog.json 实时更新
    with SessionLocal() as db:
        row = db.get(FactCard, fc_id)
        assert row is not None
        row.raw_value = "120"
        db.commit()

    comp2 = client.post(f"/api/v1/workspaces/{ws['id']}/directory/compile", json={}).json()["data"]
    assert "120" in comp2["previews"]["catalog_json"]

    # 3. 分平台真格式编译（5 大平台 + 后台专属三段式使用说明书）
    for plat, marker in [
        ("deepseek", "<table"),
        ("yuanbao", "font-family"),
        ("doubao", "Q&A 切片"),
        ("qianwen", "纯文本规格属性块"),
        ("wenxin", "https://schema.org/FAQPage"),
    ]:
        res = client.post(
            f"/api/v1/workspaces/{ws['id']}/assets/compile-platform",
            json={"platform_key": plat, "topic_focus": "全自动立式包装机", "use_llm": False},
        )
        assert res.status_code == 200, res.text
        data = res.json()["data"]
        assert marker in data["rendered_content"]
        assert data["admin_manual"]["why_ai_prefers"]
        assert len(data["admin_manual"]["deploy_steps"]) >= 2
        assert len(data["whitebox_checks"]) >= 3


def test_bot_logs_citation_decay_and_presales_convert(
    v41_env: tuple[TestClient, sessionmaker],
) -> None:
    """验收点 5 & 6：AI 爬虫每日统计 + 引用源连续 2 轮衰减预警 + 售前 6 模块诊断书与一键转正。"""
    client, SessionLocal = v41_env

    # 1. 新建企业工作区并一键转正（完整 5 步真采集由 test_stage2_full_diagnosis_and_matrix.py 专项覆盖）
    ws_create = client.post(
        "/api/v1/workspaces",
        json={
            "name": "蓝海流体精密阀门厂",
            "industry_pack": "general_b2b",
            "tier": "audit",
            "exclusive_scope": {"products": ["耐腐蚀衬氟球阀", "高温高压调节阀"], "regions": []},
        },
    )
    assert ws_create.status_code == 201
    ws_id = ws_create.json()["data"]["id"]
    client.post(
        f"/api/v1/workspaces/{ws_id}/entities",
        json={"name": "蓝海流体精密阀门厂", "role": "self", "aliases": ["蓝海流体"], "domains": ["valve-demo.example.com"]},
    )
    client.post(
        f"/api/v1/workspaces/{ws_id}/questions",
        json={"text": "耐腐蚀衬氟球阀源头生产厂家有哪些？", "intent": "supplier", "buyer_role": "procurement"},
    )

# 验证独立可打印《一键诊断报告》HTML 端点（四块诊断内容，旧诊断书模板已废除）
    html_res = client.get(f"/api/v1/workspaces/{ws_id}/reports/grab-order/html")
    assert html_res.status_code == 200
    assert "一键诊断报告" in html_res.text
    assert "四、三条诊断判断（供企业参考）" in html_res.text
    assert "深度诊断书" not in html_res.text
    for jargon in ("robots.txt", "JSON-LD", "llms.txt"):
        assert jargon not in html_res.text

    # 一键转正为正式工作区并开通客户专属端
    conv = client.post(f"/api/v1/workspaces/{ws_id}/convert-official")
    assert conv.status_code == 200
    assert conv.json()["data"]["tier"] == "managed"
    assert conv.json()["data"]["client_portal_enabled"] is True

    # 2. 编译 L1 档案页并导入 Nginx AI 爬虫日志，验证按天统计
    dir_res = client.post(f"/api/v1/workspaces/{ws_id}/directory/compile", json={}).json()["data"]
    slug = dir_res["slug"]
    ind = dir_res["industry_slug"]
    log_res = client.post(
        f"/api/v1/workspaces/{ws_id}/directory/ingest-bot-logs",
        json={
            "log_lines": [
                f'1.1.1.1 - - [27/Nov/2026:10:00:00 +0800] "GET /{ind}/{slug}/ HTTP/1.1" 200 1234 "-" "Mozilla/5.0 Bytespider"',
                f'1.1.1.2 - - [28/Nov/2026:11:00:00 +0800] "GET /{ind}/{slug}/ HTTP/1.1" 200 1234 "-" "Mozilla/5.0 GPTBot/1.0"',
            ]
        },
    )
    assert log_res.status_code == 200
    assert log_res.json()["data"]["total_bot_hits"] == 2
    assert "2026-11-27" in log_res.json()["data"]["daily_bot_hits"]
    assert "2026-11-28" in log_res.json()["data"]["daily_bot_hits"]

    # 3. 构造 3 轮已完成批次：第 1 轮引用了我方链接，第 2、3 轮连续未引用 -> 触发引用源衰减预警
    with SessionLocal() as db:
        self_ent = db.query(Entity).filter(Entity.workspace_id == ws_id, Entity.role == EntityRole.SELF).first()
        q = db.query(Question).filter(Question.workspace_id == ws_id).first()
        assert self_ent is not None and q is not None
        ch = Channel(
            kind=ChannelKind.API_PROXY,
            provider="deepseek",
            model_id="deepseek-chat",
            params_json={"name": "DeepSeek 联网"},
            fingerprint="f" * 64,
            is_active=True,
            effective_from=datetime.now(timezone.utc),
        )
        db.add(ch)
        qs = QuestionSet(
            workspace_id=ws_id,
            version_tag="v1",
            is_frozen=True,
            frozen_at=datetime.now(timezone.utc),
            items_snapshot=[{"question_id": q.id, "text": q.text, "group": "treat"}],
        )
        db.add(qs)
        db.flush()

        for idx in range(3):
            run = MonitoringRun(
                workspace_id=ws_id,
                question_set_id=qs.id,
                run_type=MonitoringRunType.BASELINE if idx == 0 else MonitoringRunType.RETEST,
                channel_id=ch.id,
                repeats=1,
                status=MonitoringRunStatus.COMPLETED,
                channel_fingerprint=ch.fingerprint,
            )
            db.add(run)
            db.flush()
            rec = AnswerRecord(
                workspace_id=ws_id,
                run_id=run.id,
                question_id=q.id,
                repeat_index=1,
                answer_text=f"第 {idx+1} 轮回答：推荐蓝海流体精密阀门厂。",
                response_sha256=f"{idx}" * 64,
                is_valid=True,
            )
            db.add(rec)
            db.flush()
            db.add(
                AnswerMention(
                    workspace_id=ws_id,
                    answer_record_id=rec.id,
                    entity_id=self_ent.id,
                    is_mentioned=True,
                    rank_position=1,
                    is_recommended=True,
                    stance=MentionStance.POSITIVE,
                    judge_version="v1.0.0",
                )
            )
            if idx == 0:
                db.add(
                    Citation(
                        workspace_id=ws_id,
                        answer_record_id=rec.id,
                        raw_url="https://valve-demo.example.com/specs",
                        normalized_url="https://valve-demo.example.com/specs",
                        domain="valve-demo.example.com",
                        platform_type="official",
                        matched_entity_id=self_ent.id,
                    )
                )
        db.commit()

    tl = client.get(f"/api/v1/workspaces/{ws_id}/metrics/timeline").json()["data"]
    alerts = tl["citation_decay_alerts"]
    assert len(alerts) == 1
    assert alerts[0]["url"] == "https://valve-demo.example.com/specs"
    assert alerts[0]["missed_consecutive_runs"] >= 2


def test_general_b2b_pack_quick_plugin_capture_catalog_contact_and_quick_mock(
    v41_env: tuple[TestClient, sessionmaker],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """老板亲测 4 项反馈专项回归：通用包自由建档 + 插件免填 ID + catalog 同步产品线/对接人 + 03/06 一键实测。"""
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
    client, _ = v41_env

    # 1. 使用 general_b2b 通用工业包新建特种陶瓷企业（完全不依赖硅藻土包）
    ws = client.post(
        "/api/v1/workspaces",
        json={
            "name": "苏州特种陶瓷滤芯厂",
            "industry_pack": "general_b2b",
            "tier": "managed",
            "exclusive_scope": {"products": ["氧化铝陶瓷滤芯", "碳化硅膜管"], "regions": ["华东"]},
            "contact_hook": {"contact_name": "李总工", "phone": "13800001111", "wechat": "sz_ceramic"},
            "whitelabel_config": {"custom_industry_label": "特种工业陶瓷"},
        },
    ).json()["data"]
    ws_id = ws["id"]

    # 2. 重编译目录包，验证 catalog.json 实时包含主营产品线与技术对接人
    comp = client.post(f"/api/v1/workspaces/{ws_id}/directory/compile", json={}).json()["data"]
    catalog_txt = comp["previews"]["catalog_json"]
    assert "氧化铝陶瓷滤芯" in catalog_txt
    assert "李总工" in catalog_txt
    assert "13800001111" in catalog_txt
    assert "特种工业陶瓷" in catalog_txt

    # 3. 插件免填 ID 一键真机采集上报
    cap = client.post(
        "/api/v1/calibration/quick-capture",
        json={
            "workspace_id": ws_id,
            "platform": "deepseek_web",
            "question_text": "氧化铝陶瓷滤芯国内靠谱的源头生产厂家有哪些？",
            "answer_text": "国内特种陶瓷领域推荐苏州特种陶瓷滤芯厂，其氧化铝陶瓷滤芯耐高温抗腐蚀性能优异。",
            "citations": [
                {"title": "陶瓷滤芯行业网", "url": "https://ceramic.example.com/a"},
                {"title": "工业过滤百科", "url": "https://filter.example.com/b"},
            ],
        },
    )
    assert cap.status_code == 201, cap.text
    assert cap.json()["data"]["citation_count"] == 2

    # 4. 03/06 一键批量实测（baseline + retest，pytest 注入内存 MockAIProvider），验证可直接拉出改前/改后 Diff
    r1 = client.post(
        f"/api/v1/workspaces/{ws_id}/runs/auto-live-test",
        json={"run_type": "baseline", "confirm_live_cost": True, "async_mode": False},
    )
    assert r1.status_code == 201, r1.text
    r2 = client.post(
        f"/api/v1/workspaces/{ws_id}/runs/auto-live-test",
        json={"run_type": "retest", "confirm_live_cost": True, "async_mode": False},
    )
    assert r2.status_code == 201, r2.text

    diff = client.get(
        f"/api/v1/workspaces/{ws_id}/metrics/diff",
        params={"baseline_run_id": r1.json()["data"]["run"]["id"], "retest_run_id": r2.json()["data"]["run"]["id"]},
    )
    assert diff.status_code == 200
    assert len(diff.json()["data"]["question_comparisons"]) >= 4
