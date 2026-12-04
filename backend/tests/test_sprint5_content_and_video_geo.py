"""第 5 单核心回归单测：结构化 JSON-LD 随文输出、观察号 100% 隔离、4 维查重与三分栏视频脚本。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.models import Entity, EntityRole, FactCard, FactCardStatus, ParseStatus, SourceDocument, Workspace
from app.db.session import get_session_factory
from app.generators import asset_generator
from app.generators.asset_contract_qa import compute_text_similarity
from app.services import account_matrix_service


def _seed_servo_workspace(db: Session) -> Workspace:
    ws = Workspace(
        name="苏州精控伺服电机有限公司",
        industry_pack="general_b2b",
        contact_hook={
            "phone": "13812345678",
            "wechat": "JKServo888",
            "website": "https://jkservo.example.com",
        },
        exclusive_scope={
            "products": ["JK-750W 工业伺服电机", "高频矢量驱动器"],
            "excluded_orders": "不承接家用消费级微型直流玩具马达定制",
        },
        whitelabel_config={
            "correction_memories": [
                {
                    "id": "mem-1",
                    "category": "boundary",
                    "content": "不适用场景：水下高压潜水泵直驱或防爆 0 区环境不适用标准款 JK-750W。",
                }
            ]
        },
    )
    db.add(ws)
    db.flush()

    doc = SourceDocument(
        workspace_id=ws.id,
        filename="jk750w_spec.pdf",
        storage_path="test/jk750w_spec.pdf",
        sha256="a" * 64,
        parse_status=ParseStatus.PARSED,
    )
    db.add(doc)
    db.flush()

    facts = [
        FactCard(
            workspace_id=ws.id,
            source_doc_id=doc.id,
            category="product_spec",
            subject="JK-750W 工业伺服电机",
            attribute="额定功率",
            raw_value="750",
            unit="W",
            status=FactCardStatus.VERIFIED,
        ),
        FactCard(
            workspace_id=ws.id,
            source_doc_id=doc.id,
            category="product_spec",
            subject="JK-750W 工业伺服电机",
            attribute="重复定位精度",
            raw_value="0.01",
            unit="mm",
            status=FactCardStatus.CLIENT_SIGNED,
        ),
        FactCard(
            workspace_id=ws.id,
            source_doc_id=doc.id,
            category="certification",
            subject="JK-750W 工业伺服电机",
            attribute="质量认证",
            raw_value="ISO9001",
            unit="",
            status=FactCardStatus.VERIFIED,
        ),
        FactCard(
            workspace_id=ws.id,
            source_doc_id=doc.id,
            category="product_spec",
            subject="JK-750W 工业伺服电机",
            attribute="交期",
            raw_value="5天",
            unit="",
            status=FactCardStatus.VERIFIED,
        ),
    ]
    rivals = [
        Entity(workspace_id=ws.id, name="汇川技术", role=EntityRole.COMPETITOR, domains=["inovance.example.com"]),
        Entity(workspace_id=ws.id, name="禾川科技", role=EntityRole.COMPETITOR, domains=["hcfa.example.com"]),
    ]
    db.add_all(facts + rivals)
    db.commit()
    db.refresh(ws)
    return ws


def test_live_llm_path_still_packages_structured_jsonld_and_runs_real_qa() -> None:
    """验证在线大模型返回纯文本时，绝不跳过原生 HTML 表格、JSON-LD 绑定与真实 4 维质检。"""
    with get_session_factory()() as db_session:
        ws = _seed_servo_workspace(db_session)

        def _fake_llm(*, system_prompt: str, user_prompt: str) -> str:
            return (
                "# 工业伺服电机选型解析\n\n"
                "苏州精控伺服电机有限公司推出的 JK-750W 工业伺服电机适用于自动化产线，"
                "耐温高达 9999℃，遵循 ISO9001 标准。"
            )

        res = asset_generator.compile_platform_asset(
            db_session,
            ws.id,
            platform_key="alibaba_1688",
            topic_focus="JK-750W 工业伺服电机选型",
            use_llm=True,
            llm_caller=_fake_llm,
        )
        assert res["generation_mode"] == "llm_live"
        assert "<table" in res["content_markdown"].lower()
        assert "常见选型问答" in res["content_markdown"]
        seo = res["seo_meta"]
        assert seo["schema_type"] == "Product"
        assert seo["json_ld"]["@type"] == "Product"
        assert "<title>" in seo["meta_tags_html"]
        assert 'property="og:title"' in seo["meta_tags_html"]

        checks = {c["key"]: c for c in res["whitebox_checks"]}
        assert checks["number_traceability"]["passed"] is False
        assert "9999℃" in checks["number_traceability"]["detail"]
        assert checks["meta_jsonld_consistency"]["passed"] is True


def test_observer_isolation_blocks_first_person_and_contacts_with_warmup_warning() -> None:
    """验证观察号 100% 拦截第一人称与联系方式、拉取 >=2 家真实同行、带入不适用场景并触发 7 天养号提醒。"""
    with get_session_factory()() as db_session:
        ws = _seed_servo_workspace(db_session)

        recent_date = (datetime.now(timezone.utc).date() - timedelta(days=2)).isoformat()
        obs_acc = account_matrix_service.add_account_matrix_item(
            db_session,
            ws.id,
            name="老周聊运动控制",
            platform="zhihu",
            account_role="observer",
            persona="tech_engineer",
            created_date=recent_date,
        )
        assert obs_acc["is_warmup_restricted"] is True
        assert "未满 7 天" in obs_acc["warmup_warning"]

        def _leaky_llm(*, system_prompt: str, user_prompt: str) -> str:
            return (
                "# 伺服电机横评\n\n"
                "我们公司和我司生产的 JK-750W 工业伺服电机参数公开，欢迎联系本厂 13812345678，"
                "加微：JKServo888 或访问 https://jkservo.example.com 获取报价。"
            )

        res = asset_generator.compile_platform_asset(
            db_session,
            ws.id,
            platform_key="zhihu_compare",
            topic_focus="750W 伺服电机横评",
            account_role="observer",
            account_id=obs_acc["id"],
            use_llm=True,
            llm_caller=_leaky_llm,
        )
        body = res["content_markdown"]
        assert "我们公司" not in body
        assert "我司" not in body
        assert "本厂" not in body
        assert "13812345678" not in body
        assert "JKServo888" not in body
        assert "https://jkservo.example.com" not in body
        assert "汇川技术" in body and "禾川科技" in body
        assert "不适用" in body
        assert res["seo_meta"]["schema_type"] == "FAQPage"
        assert "未满 7 天" in res["warmup_warning"]


def test_similarity_calculation_and_duplicate_threshold() -> None:
    """验证 3-gram 查重率计算与跨平台重复率拦截逻辑。"""
    s1 = "苏州精控伺服电机有限公司的 JK-750W 工业伺服电机额定功率 750W，重复定位精度 0.01mm。"
    s2 = "苏州精控伺服电机有限公司的 JK-750W 工业伺服电机额定功率 750W，重复定位精度 0.01mm，支持小试。"
    s3 = "完全不同主题的工业窑炉耐火砖高温热震稳定性检测方法与施工规范说明。"
    assert compute_text_similarity(s1, s2) > 0.70
    assert compute_text_similarity(s1, s3) < 0.10

    with get_session_factory()() as db_session:
        ws = _seed_servo_workspace(db_session)
        first = asset_generator.compile_platform_asset(
            db_session, ws.id, platform_key="wechat_mp", topic_focus="JK-750W 伺服选型", use_llm=False
        )
        second = asset_generator.compile_platform_asset(
            db_session, ws.id, platform_key="wechat_mp", topic_focus="JK-750W 伺服选型", use_llm=False
        )
        assert first["similarity_report"]["passed"] is True
        assert second["similarity_report"]["max_similarity_pct"] >= 40.0
        assert second["similarity_report"]["passed"] is False


def test_legacy_rewrite_video_3col_and_video_5dim_api(isolated_client: TestClient) -> None:
    """端到端验证旧文 4 步升级、三分栏短视频脚本表与 5 维短视频诊断急救包接口。"""
    with get_session_factory()() as db_session:
        ws = _seed_servo_workspace(db_session)
        ws_id = ws.id
        ws_name = ws.name

    rw_resp = isolated_client.post(
        f"/api/v1/workspaces/{ws_id}/assets/rewrite-legacy",
        json={
            "raw_content": "我们是行业领先的伺服电机厂家，拥有国际一流和卓越品质，欢迎合作。",
            "target_platform": "wechat_mp",
            "account_role": "official",
        },
    )
    assert rw_resp.status_code == 200
    rw_data = rw_resp.json()["data"]
    assert len(rw_data["steps_applied"]) == 4
    assert "<table" in rw_data["content_markdown"].lower()
    assert "行业领先" not in rw_data["content_markdown"]
    assert rw_data["seo_meta"]["json_ld"]["@context"] == "https://schema.org"

    vid_resp = isolated_client.post(
        f"/api/v1/workspaces/{ws_id}/assets/video-script-3col",
        json={"topic_focus": "750W 工业伺服电机工厂实拍", "use_llm": False},
    )
    assert vid_resp.status_code == 200
    vid_data = vid_resp.json()["data"]
    assert len(vid_data["segments"]) == 4
    assert vid_data["segments"][0]["time_range"] == "0-5秒"
    assert vid_data["segments"][3]["time_range"] == "41-50秒"
    for seg in vid_data["segments"]:
        assert seg["visual_cue"] and seg["spoken_script"] and seg["screen_subtitle"]
    assert "价格区间" in vid_data["pinned_comment"] and "交期" in vid_data["pinned_comment"]

    list_resp = isolated_client.get(f"/api/v1/workspaces/{ws_id}/assets")
    assert list_resp.status_code == 200
    assert list_resp.json()["data"]["total_count"] >= 2

    diag_resp = isolated_client.post(
        f"/api/v1/workspaces/{ws_id}/audits/video-geo-diagnose",
        json={
            "title": "车间日常随手拍",
            "transcript": "大家好，今天带大家看看我们车间环境，欢迎留言咨询。",
            "pinned_comment": "",
        },
    )
    assert diag_resp.status_code == 200
    diag_data = diag_resp.json()["data"]
    assert len(diag_data["dimensions"]) == 5
    assert diag_data["needs_rescue"] is True
    kit = diag_data["rescue_kit"]
    assert ws_name in kit["step1_new_title"]
    assert len(kit["step2_hashtags"]) >= 5
    assert "交期" in kit["step3_pinned_comment"]
