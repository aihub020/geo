"""第 4 单核心算法与端到端闭环单测（使用非硅藻土跨行业企业验证无硬编码串台）。

覆盖范围：
1. 五要素长句组词、3 类问法分类、垃圾词过滤与免 Docker 多源检索；
2. 4 信号市场空白机会机筛纯函数与 API 端到端；
3. 同题 3 问同义换问生成与稳定度判定（>=2 次稳定上榜 / 1 次波动）；
4. 群机器人 Webhook 载荷格式化与巡检预警推送；
5. 竞品三层扒皮（排名对照表 + 引文占比 + 原网页要素与 FactCard 知识库差集）；
6. 首页 Action Center 三步行动卡与三类错误旧页清理文书生成。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.db.models import (
    AnswerMention,
    AnswerRecord,
    BuyerRole,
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
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSet,
    QuestionSourceType,
)
from app.providers.search.searxng_client import SearchHit, SearchResponse
from app.services import (
    action_center_service,
    alert_webhook_service,
    buyer_question_miner,
    competitor_three_tier_service,
    error_cleanup_service,
    opportunity_signals_service,
    question_stability_service,
)


class _StubSearchClient:
    def search(self, query: str, *, engines: list[str] | None = None, max_results: int = 10) -> SearchResponse:
        return SearchResponse(
            query=query,
            available=True,
            hits=[
                SearchHit(
                    title="化工车间高温高压电动调节阀怎么选型才不漏气？ - 知乎",
                    url="https://www.zhihu.com/question/998877",
                    content="我们是江苏化工厂采购，批量采购20台电动调节阀，预算有限，哪家源头厂家交期快？",
                    engine="sogou_zhihu",
                    domain="zhihu.com",
                ),
                SearchHit(
                    title="电动调节阀怎么读拼音新华字典",
                    url="https://dict.example.com/1",
                    content="字典释义",
                    engine="bing_cn",
                    domain="dict.example.com",
                ),
            ],
        )


def test_five_element_mining_preserves_long_questions_and_filters_garbage() -> None:
    rows = buyer_question_miner.mine_real_purchase_keywords(
        company_name="星河流体阀门有限公司",
        core_products=["电动调节阀"],
        suggest_fetcher=lambda q: [
            "电动调节阀源头厂家哪家靠谱",
            "电动调节阀拼音怎么读",
            "星河流体阀门有限公司怎么样",
        ],
        search_client=_StubSearchClient(),
        target_industry="精细化工企业",
        region="华东",
        max_keywords=20,
    )
    texts = [r["text"] for r in rows]

    # 垃圾词与含本厂名自嗨词必须被过滤
    assert not any("拼音" in t or "新华字典" in t or "星河流体" in t for t in texts)
    # 必须保留超过 30 字的五要素长段求助句（不再被截断）
    assert any(len(t) > 35 for t in texts)
    # 知乎真实求助句应被免 Docker 搜索器抓回、清洗掉站点后缀并强绑定源 URL
    qa_rows = [r for r in rows if r["source_type"] == "qa"]
    assert any("化工车间高温高压电动调节阀怎么选型才不漏气？" == r["text"] for r in qa_rows)
    assert all(str(r.get("source_evidence", "")).startswith("qa_url:https://") for r in qa_rows)
    # 搜索与联想均无结果时必须诚实返回 0 条（严禁塞模板句）
    empty_rows = buyer_question_miner.mine_real_purchase_keywords(
        company_name="星河流体阀门有限公司",
        core_products=["电动调节阀"],
        suggest_fetcher=lambda _q: [],
        search_client=type("_Empty", (), {"search": lambda self, q, **kw: SearchResponse(query=q, available=True, hits=[])})(),
    )
    assert empty_rows == []


def test_four_signal_opportunity_screener_pure_logic() -> None:
    res = opportunity_signals_service.evaluate_four_signals_for_question(
        question_text="食品厂批量采购卫生级不锈钢离心泵需要什么认证和材质参数？",
        answer_texts=["选购卫生级离心泵时应重点关注316L材质抛光精度与密封性能，建议多方对比。"],
        competitor_mentioned_names=[],
        self_mentioned=False,
        citation_domains=["huangye88.com"],
        verified_facts=[
            {
                "category": "certification",
                "subject": "卫生级不锈钢离心泵",
                "attribute": "认证标准",
                "raw_value": "通过3A卫生认证与ISO 9001",
            }
        ],
    )
    assert res["signals"]["no_competitor_mentioned"] is True
    assert res["signals"]["generic_ai_answer"] is True
    assert res["signals"]["weak_citations"] is True
    assert res["signals"]["fact_advantage_match"] is True
    assert res["hit_signal_count"] == 4
    assert res["easy_win_score"] == 100


def test_citation_gap_diff_and_action_center_and_cleanup_e2e(isolated_client) -> None:
    from app.db.session import get_session_factory

    client = isolated_client
    db_session = get_session_factory()()
    try:
        # 1. 创建非硅藻土测试工作区（跨行业干净度验证，动态读取可用行业包）
        packs = client.get("/api/v1/industry-packs").json()["data"]
        first_pack = packs[0] if isinstance(packs, list) and packs else {}
        pack_id = first_pack.get("pack_id") or first_pack.get("id") or first_pack.get("key") or "general_industrial"
        ws_resp = client.post(
            "/api/v1/workspaces",
            json={
                "name": "华东精工阀门制造有限公司",
                "industry_pack": pack_id,
                "contact_hook": {"website": "https://hd-valves.example.com", "phone": "400-800-9988"},
            },
        )
        assert ws_resp.status_code == 201
        ws_id = ws_resp.json()["data"]["id"]

        # 2. 创建我方与竞品实体、问题、知识库与实测存证
        self_ent = Entity(
            workspace_id=ws_id,
            name="华东精工阀门制造有限公司",
            role=EntityRole.SELF,
            aliases=["华东精工"],
            negative_aliases=[],
            domains=["hd-valves.example.com"],
            anchors={},
        )
        comp_ent = Entity(
            workspace_id=ws_id,
            name="蓝海自控阀门集团",
            role=EntityRole.COMPETITOR,
            aliases=["蓝海阀门"],
            negative_aliases=[],
            domains=["lanhai-valves.example.com"],
            anchors={},
        )
        db_session.add_all([self_ent, comp_ent])
        db_session.flush()

        q = Question(
            workspace_id=ws_id,
            text="化工厂高温工况电动调节阀哪家源头厂家靠谱？",
            intent=QuestionIntent.SUPPLIER,
            buyer_role=BuyerRole.PROCUREMENT,
            is_branded=False,
            quadrant=QuestionQuadrant.COMPETITOR_STEAL,
            source_type=QuestionSourceType.QA,
        )
        db_session.add(q)
        db_session.commit()

        fact_resp = client.post(
            f"/api/v1/workspaces/{ws_id}/facts",
            json={
                "category": "product_spec",
                "subject": "电动调节阀",
                "attribute": "耐温等级",
                "raw_value": "最高耐温 450℃",
                "source_excerpt": "产品手册实测指标",
                "status": "verified",
            },
        )
        assert fact_resp.status_code == 201

        ch = Channel(
            kind=ChannelKind.API_PROXY,
            provider="dashscope",
            model_id="qwen-plus-search",
            params_json={},
            fingerprint="a" * 64,
            is_active=True,
            effective_from=datetime.now(timezone.utc),
        )
        db_session.add(ch)
        db_session.flush()

        qs = QuestionSet(
            workspace_id=ws_id,
            version_tag="V_TEST",
            is_frozen=True,
            frozen_at=datetime.now(timezone.utc),
            items_snapshot=[{"question_id": q.id, "text": q.text, "group": "treatment"}],
        )
        db_session.add(qs)
        db_session.flush()

        run = MonitoringRun(
            workspace_id=ws_id,
            question_set_id=qs.id,
            run_type=MonitoringRunType.BASELINE,
            channel_id=ch.id,
            repeats=1,
            status=MonitoringRunStatus.COMPLETED,
            channel_fingerprint="a" * 64,
        )
        db_session.add(run)
        db_session.flush()

        rec = AnswerRecord(
            workspace_id=ws_id,
            run_id=run.id,
            question_id=q.id,
            repeat_index=1,
            answer_text="高温电动调节阀推荐蓝海自控阀门集团，其产品通过 ISO 9001 与 GB/T 4213 认证。",
            response_sha256="b" * 64,
            returned_model_version="qwen-plus-search",
            is_valid=True,
        )
        db_session.add(rec)
        db_session.flush()

        db_session.add_all(
            [
                AnswerMention(
                    workspace_id=ws_id,
                    answer_record_id=rec.id,
                    entity_id=comp_ent.id,
                    judge_version="v1",
                    is_mentioned=True,
                    is_recommended=True,
                    rank_position=1,
                    stance=MentionStance.POSITIVE,
                    claim_checks=[],
                ),
                AnswerMention(
                    workspace_id=ws_id,
                    answer_record_id=rec.id,
                    entity_id=self_ent.id,
                    judge_version="v1",
                    is_mentioned=False,
                    is_recommended=False,
                    rank_position=None,
                    stance=MentionStance.NEUTRAL,
                    claim_checks=[],
                ),
                Citation(
                    workspace_id=ws_id,
                    answer_record_id=rec.id,
                    raw_url="https://zhihu.com/p/123456",
                    normalized_url="https://zhihu.com/p/123456",
                    domain="zhihu.com",
                    platform_type="zhihu",
                ),
            ]
        )
        db_session.commit()

        # 3. 验证第一层 & 第二层竞品分析 API
        tier_resp = client.get(f"/api/v1/workspaces/{ws_id}/competitors/three-tier")
        assert tier_resp.status_code == 200
        tier_data = tier_resp.json()["data"]
        assert len(tier_data["tier1_rank_matrix"]["rows"]) == 1
        assert tier_data["tier2_citation_share"]["total_citations"] == 1
        assert tier_data["tier2_citation_share"]["channels"][0]["channel"] == "知乎"

        # 4. 验证第三层原网页要素抓取与知识库差集（离线注入 HTML，严禁脑补）
        sample_html = """
        <html><head><title>高温电动调节阀选型参数与认证</title></head><body>
        <table><tr><td>公称压力：6.4MPa</td><td>泄漏等级：ANSI Class VI</td></tr></table>
        <p>符合 GB/T 4213 与 ISO 9001 标准。某石化客户产线稳定运行 24 个月故障率降低 35%。</p>
        <p>高温调节阀阀芯怎么选才不卡死？</p>
        </body></html>
        """
        gap = competitor_three_tier_service.dissect_citation_url_gap(
            db_session,
            ws_id,
            url="https://zhihu.com/p/123456",
            competitor_name="蓝海自控阀门集团",
            question_text=q.text,
            html_fetcher=lambda _u: sample_html,
        )
        assert gap["fetch_ok"] is True
        assert "GB/T4213" in gap["page_elements"]["standards_certs"]
        assert gap["knowledge_gap"]["missing_count"] >= 2

        # 5. 验证首页 Action Center 三步行动卡
        ac_resp = client.get(f"/api/v1/workspaces/{ws_id}/action-center")
        assert ac_resp.status_code == 200
        cards = ac_resp.json()["data"]["cards"]
        assert len(cards) == 1
        assert cards[0]["step1_gap"]["competitor_name"] == "蓝海自控阀门集团"
        assert cards[0]["step1_gap"]["cited_url"] == "https://zhihu.com/p/123456"
        assert cards[0]["step2_evidence"]["missing_attribute"]
        assert "超越文章" in cards[0]["step3_counter"]["cta_label"]

        # 6. 验证同题 3 种同义口语问法扩写（强绑定父级真实词 ID 并标明 AI 改写候选）与稳定度判定
        var_data = question_stability_service.generate_synonym_variants(
            db_session,
            ws_id,
            q.id,
            llm_rewriter=lambda base, n: [
                "高温化工厂采购电动调节阀，哪家源头生产厂更稳妥？",
                "做化工高温管路选型，电动调节阀推荐哪些靠谱生产厂家？",
                "化工厂用耐高温电动调节阀，找源头厂有哪些口碑好的选择？",
            ][:n],
        )
        assert var_data["created_count"] == 3
        assert var_data["total_variants"] == 4
        rewrites = [v for v in var_data["variants"] if v["is_ai_rewrite_candidate"]]
        assert len(rewrites) == 3
        assert all(v["parent_question_id"] == q.id for v in rewrites)
        assert all(v["source_evidence"] == f"ai_rewrite_of:{q.id}" for v in rewrites)
        st_eval = question_stability_service.evaluate_cluster_stability(
            [
                {"tested": True, "is_top_ranked": True},
                {"tested": True, "is_top_ranked": True},
                {"tested": True, "is_top_ranked": False},
            ]
        )
        assert st_eval["stability_status"] == "stable"
        assert st_eval["stability_label"] == "稳定上榜"

        # 7. 验证群机器人 Webhook 预警推送（Mock HTTP）
        captured_posts: list[dict[str, Any]] = []

        class _FakeResp:
            status_code = 200

        class _FakeHttp:
            def post(self, url: str, json: dict[str, Any], timeout: float = 8.0) -> _FakeResp:
                captured_posts.append({"url": url, "json": json})
                return _FakeResp()

        push = alert_webhook_service.send_webhook_alert(
            "https://oapi.dingtalk.com/robot/send?access_token=demo",
            "GEO 排名掉线预警",
            ["提及率下降 20%"],
            http_client=_FakeHttp(),
        )
        assert push["sent"] is True
        assert push["bot_type"] == "dingtalk"
        assert len(captured_posts) == 1

        # 8. 验证三类错误旧信息一键清理文书
        doc_resp = client.post(
            f"/api/v1/workspaces/{ws_id}/hallucinations/cleanup-doc",
            json={
                "cleanup_kind": "third_party_yellowpage",
                "wrong_claim": "某黄页错写我司最高耐温仅 200℃",
                "correct_claim": "我司实测最高耐温 450℃",
                "misleading_url": "https://huangye88.com/old-123",
                "credit_code": "91320000MA1TEST001",
            },
        )
        assert doc_resp.status_code == 200
        doc_data = doc_resp.json()["data"]
        assert "官方实名更正申诉函" in doc_data["title"]
        assert "91320000MA1TEST001" in doc_data["content"]
        assert "450℃" in doc_data["content"]
    finally:
        db_session.close()
