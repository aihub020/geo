"""数据真实性治理、同行去重重判、防误判与多租户客户端隔离回归测试（跨行业：工业泵/阀门）。"""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient
from lxml import html as lxml_html
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Channel,
    ChannelKind,
    Entity,
    EntityRole,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSet,
    QuestionSourceType,
    BuyerRole,
    Workspace,
)
from app.db.session import get_session_factory
from app.services import site_extractor_helpers


def test_site_extractors_and_platform_relevance_guard() -> None:
    """验证电话边界、中文简介优先、产品多策略提取与百科汉字词条拦截。"""
    # 1. 电话提取：拦截前置数字粘连假座机（如 0495 13894086）
    phones = site_extractor_helpers.extract_clean_phones(
        "备案0495 13894086713 联系热线 400-888-6699 固话 0512-66778899 传真 0512-66778899"
    )
    assert "13894086713" in phones
    assert "400-888-6699" in phones
    assert "0512-66778899" in phones
    assert all("0495" not in p for p in phones)

    # 2. 企业简介：英文口号排前面时仍优先挑选中文简介
    intro = site_extractor_helpers.pick_clean_company_intro(
        [
            "PRECISION INDUSTRIAL PUMP SOURCE MANUFACTURERS SINCE 2008",
            "苏州恒锐工业泵制造有限公司专注于耐腐蚀磁力泵与化工流程泵研发制造，提供一站式工况选型方案。",
        ],
        company_name="苏州恒锐工业泵制造有限公司",
    )
    assert "苏州恒锐工业泵制造有限公司" in intro
    assert "PRECISION" not in intro

    # 3. 产品提取：支持正文“名称：xxx”及详情页标题首段
    tree = lxml_html.fromstring(
        "<html><body><div>名称：耐腐蚀氟塑料磁力泵 型号：HR-50</div></body></html>"
    )
    prods = site_extractor_helpers.extract_products_from_page(
        tree,
        title="高温化工离心泵-[苏州恒锐工业泵]",
        clean_excerpt="名称：耐腐蚀氟塑料磁力泵 型号：HR-50",
        sec="products",
        company_name="苏州恒锐工业泵制造有限公司",
    )
    assert "耐腐蚀氟塑料磁力泵" in prods
    assert "高温化工离心泵" in prods

    # 4. 平台相关性校验：拦截百度百科“汉字”词条张冠李戴
    assert not site_extractor_helpers.is_platform_hit_relevant(
        "恒（汉字）_百度百科",
        "恒（读音héng）是汉字通用规范一级字（常用字）。",
        "baike.baidu.com",
        platform_category="encyclopedia",
        platform_domain="baike.baidu.com",
        company_name="苏州恒锐工业泵",
        brand_terms=["恒", "恒锐", "苏州恒锐工业泵"],
        core_products=["磁力泵"],
    )
    assert site_extractor_helpers.is_platform_hit_relevant(
        "苏州恒锐工业泵制造有限公司_百度百科",
        "苏州恒锐工业泵制造有限公司主营耐腐蚀磁力泵与化工流程泵。",
        "baike.baidu.com",
        platform_category="encyclopedia",
        platform_domain="baike.baidu.com",
        company_name="苏州恒锐工业泵",
        brand_terms=["恒锐", "苏州恒锐工业泵"],
        core_products=["磁力泵"],
    )


def test_competitor_dedup_local_rejudge_mock_purge_and_tenant_isolation(
    isolated_client: TestClient,
) -> None:
    """验证同行三合一去重、免费本地重判恢复提及率、假监控清理与跨企业严格隔离。"""
    client = isolated_client
    db_session: Session = get_session_factory()()
    try:
        # 创建两家独立企业 A 和 B
        resp_a = client.post(
            "/api/v1/workspaces",
            json={
                "name": "苏州恒锐泵业",
                "industry_pack": "general_b2b",
                "contact_hook": {"website": "https://www.hengrui-pump.example/"},
            },
        )
        assert resp_a.status_code == 201
        ws_a_id = resp_a.json()["data"]["id"]

        resp_b = client.post(
            "/api/v1/workspaces",
            json={
                "name": "宁波精工阀门",
                "industry_pack": "general_b2b",
                "contact_hook": {"website": "https://www.ningbo-valve.example/"},
            },
        )
        assert resp_b.status_code == 201
        ws_b_id = resp_b.json()["data"]["id"]

        # 给企业 A 注入：1) 离线演练假监控；2) 同一家同行的 3 个重复实体；3) 一条提及简称的历史 AI 回答
        ws_a = db_session.get(Workspace, ws_a_id)
        assert ws_a is not None
        ws_a.whitelabel_config = {
            "client_portal_enabled": True,
            "competitor_watches": [
                {"id": "mock1", "url": "https://example-competitor.local/1", "note": "离线演练样本"},
                {"id": "real1", "url": "https://real-rival.example/products", "note": "真实同行页"},
            ],
        }

        c1 = Entity(workspace_id=ws_a_id, name="无锡恒通泵业", role=EntityRole.COMPETITOR, aliases=[], domains=[], anchors={})
        c2 = Entity(workspace_id=ws_a_id, name="无锡市恒通泵业", role=EntityRole.COMPETITOR, aliases=[], domains=[], anchors={})
        c3 = Entity(
            workspace_id=ws_a_id,
            name="无锡市恒通泵业有限公司",
            role=EntityRole.COMPETITOR,
            aliases=["无锡市恒通泵业有限公司"],
            domains=[],
            anchors={},
        )
        # 企业 B 也放一个同行，验证清理企业 A 绝不触碰企业 B
        cb = Entity(workspace_id=ws_b_id, name="温州龙湾阀门厂", role=EntityRole.COMPETITOR, aliases=[], domains=[], anchors={})
        db_session.add_all([c1, c2, c3, cb])
        db_session.flush()

        ch = db_session.scalar(select(Channel).limit(1))
        if ch is None:
            ch = Channel(
                kind=ChannelKind.API_PROXY,
                provider="test_provider",
                model_id="test-model",
                params_json={},
                fingerprint="test_fp_hygiene",
                is_active=True,
                effective_from=datetime.now(timezone.utc),
            )
            db_session.add(ch)
            db_session.flush()

        q = Question(
            workspace_id=ws_a_id,
            text="国内耐腐蚀磁力泵哪家源头厂家靠谱？",
            intent=QuestionIntent.SUPPLIER,
            buyer_role=BuyerRole.PROCUREMENT,
            quadrant=QuestionQuadrant.COMPETITOR_STEAL,
            source_type=QuestionSourceType.QA,
        )
        db_session.add(q)
        db_session.flush()

        qset = QuestionSet(
            workspace_id=ws_a_id,
            version_tag="v1-hygiene",
            is_frozen=True,
            frozen_at=datetime.now(timezone.utc),
            items_snapshot=[{"question_id": q.id, "text": q.text}],
        )
        db_session.add(qset)
        db_session.flush()

        run = MonitoringRun(
            workspace_id=ws_a_id,
            question_set_id=qset.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=ch.id,
            channel_fingerprint=ch.fingerprint,
            status=MonitoringRunStatus.COMPLETED,
        )
        db_session.add(run)
        db_session.flush()

        ans = AnswerRecord(
            workspace_id=ws_a_id,
            run_id=run.id,
            question_id=q.id,
            repeat_index=1,
            request_payload={},
            raw_response_json={},
            answer_text="工业耐腐蚀磁力泵推荐无锡恒通泵业，交期快且支持寄样。",
            response_sha256="a" * 64,
        )
        db_session.add(ans)
        db_session.flush()

        # 给 3 家重复同行预先各自写入同一条 answer_record 的 AnswerMention，验证合并绝不触发 UNIQUE 冲突
        from app.db.models import MentionStance

        db_session.add_all(
            [
                AnswerMention(
                    workspace_id=ws_a_id,
                    answer_record_id=ans.id,
                    entity_id=c1.id,
                    is_mentioned=True,
                    rank_position=1,
                    is_recommended=True,
                    stance=MentionStance.POSITIVE,
                    claim_checks=[],
                    judge_version="v1.0.0",
                ),
                AnswerMention(
                    workspace_id=ws_a_id,
                    answer_record_id=ans.id,
                    entity_id=c2.id,
                    is_mentioned=False,
                    stance=MentionStance.NEUTRAL,
                    claim_checks=[],
                    judge_version="v1.0.0",
                ),
                AnswerMention(
                    workspace_id=ws_a_id,
                    answer_record_id=ans.id,
                    entity_id=c3.id,
                    is_mentioned=False,
                    stance=MentionStance.NEUTRAL,
                    claim_checks=[],
                    judge_version="v1.0.0",
                ),
            ]
        )
        db_session.commit()

        # 执行一键数据治理接口 + 校验 /oa-home 不再报 AttributeError
        clean_resp = client.post(f"/api/v1/workspaces/{ws_a_id}/maintenance/cleanup")
        assert clean_resp.status_code == 200
        oa_resp = client.get(f"/api/v1/workspaces/{ws_a_id}/oa-home")
        assert oa_resp.status_code == 200
        assert "data_transparency" in oa_resp.json()["data"]
        clean_data = clean_resp.json()["data"]
        assert clean_data["mock_and_dirty_cleanup"]["removed_mock_watches"] == 1
        assert clean_data["competitor_dedup"]["merged_groups"] == 1
        assert clean_data["competitor_dedup"]["removed_entities"] == 2
        assert clean_data["competitor_dedup"]["remaining_competitors"] == 1

        # 校验合并后保留正式全称，且通过本地免费重判已识别到提及
        db_session.expire_all()
        rem_comps = list(
            db_session.scalars(
                select(Entity).where(Entity.workspace_id == ws_a_id, Entity.role == EntityRole.COMPETITOR)
            ).all()
        )
        assert len(rem_comps) == 1
        assert rem_comps[0].name == "无锡市恒通泵业有限公司"
        assert "无锡恒通泵业" in (rem_comps[0].aliases or [])

        mention = db_session.scalar(
            select(AnswerMention).where(
                AnswerMention.workspace_id == ws_a_id,
                AnswerMention.entity_id == rem_comps[0].id,
            )
        )
        assert mention is not None
        assert mention.is_mentioned is True

        # 校验企业 B 完好无损
        b_comps = list(
            db_session.scalars(
                select(Entity).where(Entity.workspace_id == ws_b_id, Entity.role == EntityRole.COMPETITOR)
            ).all()
        )
        assert len(b_comps) == 1 and b_comps[0].name == "温州龙湾阀门厂"

        # 校验客户端门户严格单企业隔离：已开通的 A 可访问且仅返回 A；未开通的 B 返回 403 绝不串台
        portal_a = client.get(f"/api/v1/client-portal/{ws_a_id}")
        assert portal_a.status_code == 200
        assert portal_a.json()["data"]["id"] == ws_a_id
        assert portal_a.json()["data"]["name"] == "苏州恒锐泵业"

        portal_b = client.get(f"/api/v1/client-portal/{ws_b_id}")
        assert portal_b.status_code == 403
    finally:
        db_session.close()


def test_health_exposes_free_open_source_engine_setup_hints(isolated_client: TestClient) -> None:
    """验证健康检查对未启动的三大开源引擎明确告知无需 API 及启动命令。"""
    resp = isolated_client.get("/api/v1/health")
    assert resp.status_code == 200
    engines = resp.json()["data"]["engines_health"]
    for key in ("searxng", "changedetection", "rsshub"):
        assert engines[key]["requires_api"] is False
        assert "docker compose up -d" in engines[key]["setup_hint"]
