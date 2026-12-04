"""第 1 刀反造假硬门禁自动化测试：
1. 正式库反造假扫描（repo_guard.check_database_integrity）：
   - 拦截无人工签收时间却标为 VERIFIED 的 FactCard；
   - 拦截 source_excerpt 在原文快照找不到的 FactCard；
   - 拦截 citations 为空却标 search_triggered=True 的 AnswerRecord；
   - 拦截含 example.* / virtual:// 的假链接；
   - 拦截 whitelabel_config 残留 latest_full_diagnosis 暗账；
   - 合法真实记录必须 0 误报放行。
2. 空壳企业测试：
   - 新建无官网、无实测记录的空企业，遍历调用核心查询接口（诊断、竞品、蓝海、指标、平台总表），
     只要返回任何伪造分数、写死偏好文案或兜底词条，测试直接判失败。
"""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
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
    Workspace,
)
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]


def _load_repo_guard():
    spec = importlib.util.spec_from_file_location("repo_guard_mod", REPO_ROOT / "scripts" / "repo_guard.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["repo_guard_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_repo_guard_db_scan_catches_all_faking_violations(tmp_path: Path) -> None:
    """验证 repo_guard.check_database_integrity 精准拦截 5 类正式库造假/暗账行为。"""
    db_file = tmp_path / "dirty_test.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    snap_file = tmp_path / "real_snapshot.txt"
    snap_file.write_text("苏州某精密机械有限公司，主营316L卫生级隔膜阀，耐压1.6MPa。", encoding="utf-8")

    with SessionLocal() as db:
        ws = Workspace(
            name="空壳核验测试厂",
            industry_pack="general_b2b",
            contact_hook={"website": "https://example.com/fake-site"},
            whitelabel_config={"latest_full_diagnosis": {"fake": True}},
        )
        db.add(ws)
        db.flush()

        doc_real = SourceDocument(
            workspace_id=ws.id,
            filename="real_snapshot.txt",
            storage_path=str(snap_file),
            sha256="a" * 64,
            parse_status=ParseStatus.PARSED,
        )
        doc_virtual = SourceDocument(
            workspace_id=ws.id,
            filename="virtual.txt",
            storage_path="virtual://synthetic-doc",
            sha256="b" * 64,
            parse_status=ParseStatus.PARSED,
        )
        db.add_all([doc_real, doc_virtual])
        db.flush()

        # 违规 1 & 2：VERIFIED 无 signed_at，且 source_excerpt 在原文快照找不到
        fc_bad = FactCard(
            workspace_id=ws.id,
            category="product_spec",
            subject="316L隔膜阀",
            attribute="耐压等级",
            raw_value="999MPa",
            source_doc_id=doc_real.id,
            source_excerpt="捏造的不存在原文参数999MPa",
            status=FactCardStatus.VERIFIED,
            signed_at=None,
        )
        db.add(fc_bad)

        ch = Channel(
            kind=list(ChannelKind)[0],
            provider="dashscope",
            model_id="qwen-plus",
            params_json={"enable_search": True},
            fingerprint="c" * 64,
            effective_from=datetime.now(timezone.utc),
        )
        db.add(ch)
        db.flush()
        q = Question(
            workspace_id=ws.id,
            text="卫生级隔膜阀厂家推荐",
            intent=QuestionIntent.SUPPLIER,
            source_type=QuestionSourceType.INQUIRY,
            is_branded=False,
        )
        qset = QuestionSet(workspace_id=ws.id, version_tag="v1", items_snapshot=[])
        db.add_all([q, qset])
        db.flush()
        run = MonitoringRun(
            workspace_id=ws.id,
            channel_id=ch.id,
            question_set_id=qset.id,
            run_type=MonitoringRunType.EXPLORE,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint="c" * 64,
        )
        db.add(run)
        db.flush()

        # 违规 3：search_triggered=True 但 citations 为空
        rec_no_cit = AnswerRecord(
            workspace_id=ws.id,
            run_id=run.id,
            question_id=q.id,
            repeat_index=1,
            request_payload={},
            raw_response_json={},
            answer_text="某回答正文",
            response_sha256="d" * 64,
            search_triggered=True,
            is_valid=True,
        )
        # 违规 4：Citation 含 example.com 假链接
        rec_with_fake_cit = AnswerRecord(
            workspace_id=ws.id,
            run_id=run.id,
            question_id=q.id,
            repeat_index=2,
            request_payload={},
            raw_response_json={},
            answer_text="另一条回答正文",
            response_sha256="e" * 64,
            search_triggered=True,
            is_valid=True,
        )
        db.add_all([rec_no_cit, rec_with_fake_cit])
        db.flush()
        db.add(
            Citation(
                workspace_id=ws.id,
                answer_record_id=rec_with_fake_cit.id,
                raw_url="https://example.com/fake-citation",
                normalized_url="https://example.com/fake-citation",
                domain="example.com",
            )
        )
        db.commit()

    engine.dispose()

    guard = _load_repo_guard()
    errors = guard.check_database_integrity(db_path=db_file, repo_root=tmp_path)
    joined = "\n".join(errors)

    assert "缺少 signed_at 人工签收时间" in joined, f"未拦截无签收时间 VERIFIED FactCard: {errors}"
    assert "找不到匹配原文" in joined, f"未拦截 source_excerpt 造假: {errors}"
    assert "search_triggered=True 但 citations 为空" in joined, f"未拦截空引文 search_triggered: {errors}"
    assert "virtual://" in joined, f"未拦截 virtual:// 假链接: {errors}"
    assert "example.com" in joined, f"未拦截 example.com 假链接: {errors}"
    assert "latest_full_diagnosis" in joined, f"未拦截 whitelabel_config 暗账: {errors}"


def test_repo_guard_db_scan_passes_clean_verified_records(tmp_path: Path) -> None:
    """合法签收的 FactCard + 原文可溯源 + 真实引用链接必须 0 误报放行。"""
    db_file = tmp_path / "clean_test.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    snap_file = tmp_path / "real_snapshot.txt"
    snap_file.write_text("苏州精密流体有限公司，316L卫生级隔膜阀耐压1.6MPa，通过ISO9001认证。", encoding="utf-8")

    with SessionLocal() as db:
        ws = Workspace(
            name="合法合规测试厂",
            industry_pack="general_b2b",
            contact_hook={"website": "https://real-fluid-valve.cn"},
            whitelabel_config={"brand_color": "#0F4C81"},
        )
        db.add(ws)
        db.flush()

        doc = SourceDocument(
            workspace_id=ws.id,
            filename="real_snapshot.txt",
            storage_path=str(snap_file),
            sha256="1" * 64,
            parse_status=ParseStatus.PARSED,
        )
        db.add(doc)
        db.flush()

        db.add(
            FactCard(
                workspace_id=ws.id,
                category="product_spec",
                subject="316L卫生级隔膜阀",
                attribute="耐压等级",
                raw_value="1.6MPa",
                source_doc_id=doc.id,
                source_excerpt="316L卫生级隔膜阀耐压1.6MPa",
                status=FactCardStatus.VERIFIED,
                signed_by="张工",
                signed_at=datetime.now(timezone.utc),
            )
        )
        db.commit()

    engine.dispose()

    guard = _load_repo_guard()
    errors = guard.check_database_integrity(db_path=db_file, repo_root=tmp_path)
    assert errors == [], f"干净合规库出现误报: {errors}"


def test_empty_shell_enterprise_all_core_query_endpoints_honest() -> None:
    """空壳企业测试：新建无官网、无实测记录的空企业，遍历核心查询接口，严禁任何伪造分数、写死偏好文案或兜底词条。"""
    client = TestClient(app)

    create_resp = client.post(
        "/api/v1/workspaces",
        json={
            "name": "空壳零数据机电有限公司",
            "industry_pack": "general_b2b",
            "tier": "audit",
            "is_exclusive": False,
            "exclusive_scope": {},
            "contact_hook": {},
            "whitelabel_config": {},
        },
    )
    assert create_resp.status_code in (200, 201), create_resp.text
    ws_data = create_resp.json()["data"]
    ws_id = ws_data["id"]
    assert "latest_full_diagnosis" not in (ws_data.get("whitelabel_config") or {})

    # 1. 诊断接口：presales-diagnosis & grab-order
    diag_resp = client.get(f"/api/v1/workspaces/{ws_id}/presales-diagnosis")
    assert diag_resp.status_code == 200, diag_resp.text
    diag = diag_resp.json()["data"]
    assert diag["status"] == "not_measured"
    assert diag["website_url"] == ""
    assert diag["competitors"] == []
    assert diag["keywords"] == []
    assert diag["blue_ocean_cards"] == []
    assert diag["site_crawl"]["reachable"] is False
    assert diag["site_crawl"]["score"] is None
    assert diag["platform_probe"]["platforms"] == []
    assert diag["ai_probe"]["ran"] is False

    grab_resp = client.get(f"/api/v1/workspaces/{ws_id}/reports/grab-order")
    assert grab_resp.status_code == 200, grab_resp.text
    grab = grab_resp.json()["data"]
    assert grab["block1_ai_recommendations"]["has_ai_probe_data"] is False
    assert grab["block1_ai_recommendations"]["total_samples"] == 0
    assert grab["block1_ai_recommendations"]["ai_mentioned_competitors"] == []
    assert grab["block1_ai_recommendations"]["self_quotes"] == []
    assert grab["block2_enterprise_reality"]["strengths"] == []
    assert grab["block2_enterprise_reality"]["cited_pages"] == []
    assert grab["block3_market_opportunities"]["items"] == []

    # 2. 竞品接口：three-tier
    comp_resp = client.get(f"/api/v1/workspaces/{ws_id}/competitors/three-tier")
    assert comp_resp.status_code == 200, comp_resp.text
    comp = comp_resp.json()["data"]
    assert comp.get("question_matrix", []) == []
    assert comp.get("competitor_columns", []) == []

    # 3. 蓝海接口：opportunities & four-signals
    opp_resp = client.get(f"/api/v1/workspaces/{ws_id}/opportunities")
    assert opp_resp.status_code == 200, opp_resp.text
    opp_data = opp_resp.json()["data"]
    assert opp_data.get("card_count", 0) == 0
    assert opp_data.get("cards", []) == []

    sig_resp = client.get(f"/api/v1/workspaces/{ws_id}/opportunities/four-signals")
    assert sig_resp.status_code == 200, sig_resp.text
    sig = sig_resp.json()["data"]
    assert sig.get("items", []) == []

    # 4. 指标接口：oa-home, overview, timeline, diff
    oa_resp = client.get(f"/api/v1/workspaces/{ws_id}/oa-home")
    assert oa_resp.status_code == 200, oa_resp.text
    oa = oa_resp.json()["data"]
    assert oa["verified_fact_count"] == 0
    assert oa["question_count"] == 0
    assert oa["recent_opportunities"] == []
    assert oa["data_transparency"]["ai_metrics"]["source_type"] == "not_measured"
    assert oa["data_transparency"]["full_diagnosis"]["source_type"] == "not_measured"
    for card in oa.get("channel_health") or []:
        assert card.get("score") in (None, 0), f"空壳企业出现伪造渠道分: {card}"

    ov_resp = client.get(f"/api/v1/workspaces/{ws_id}/metrics/overview")
    assert ov_resp.status_code == 200, ov_resp.text
    ov = ov_resp.json()["data"]
    assert int((ov.get("self_metrics") or {}).get("sample_count") or 0) == 0
    assert float((ov.get("self_metrics") or {}).get("mention_rate") or 0.0) == 0.0
    assert float((ov.get("self_metrics") or {}).get("recommendation_rate") or 0.0) == 0.0

    tl_resp = client.get(f"/api/v1/workspaces/{ws_id}/metrics/timeline")
    assert tl_resp.status_code == 200, tl_resp.text
    assert tl_resp.json()["data"].get("run_points", []) == []

    diff_resp = client.get(f"/api/v1/workspaces/{ws_id}/metrics/diff")
    assert diff_resp.status_code == 422, diff_resp.text

    # 5. 平台总表接口：audits & facts/conflict-gap-audit
    audits_resp = client.get(f"/api/v1/workspaces/{ws_id}/audits")
    assert audits_resp.status_code == 200, audits_resp.text
    audits_data = audits_resp.json()["data"]
    assert audits_data == [] or audits_data.get("items", []) == []

    fact_audit_resp = client.get(f"/api/v1/workspaces/{ws_id}/facts/conflict-gap-audit")
    assert fact_audit_resp.status_code == 200, fact_audit_resp.text
    assert fact_audit_resp.json()["data"]["conflicts"] == []

    # 6. 全局反造假/反串台/反写死偏好文案扫描
    all_payload_text = "\n".join(
        [
            diag_resp.text,
            grab_resp.text,
            comp_resp.text,
            opp_resp.text,
            sig_resp.text,
            oa_resp.text,
            ov_resp.text,
            tl_resp.text,
            audits_resp.text,
            fact_audit_resp.text,
        ]
    )
    forbidden_markers = [
        "example.com",
        "virtual://",
        "硅藻土",
        "森大",
        "助滤剂",
        "diatomite",
        "最偏好知乎",
        "默认偏好",
        "offline_template",
    ]
    for marker in forbidden_markers:
        assert marker not in all_payload_text, f"空壳企业接口返回命中禁用伪造/偏好/串台词: {marker}"
