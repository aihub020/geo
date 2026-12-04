"""零容忍反造假 / Fail-Closed 自动化打假测试套件。

验证目标：当无 API Key、搜索断网/无命中、无 AI 实测记录、无无头浏览器时，
系统必须诚实报错或返回空白/未实测，绝不允许静默降级为固定模板、硬编码分数或假词库。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.core.errors import AppError, ErrorCode
from app.db.models import Question, QuestionIntent, QuestionSourceType, Workspace
from app.db.session import get_session_factory
from app.generators import platform_compiler, video_geo_studio
from app.metrics.deep_audit import compute_enterprise_health_score
from app.metrics.oa_dashboard import build_channel_health_cards
from app.providers.crawl.website_auditor import run_geo_whitebox_audit
from app.providers.search.searxng_client import SearchResponse
from app.services import (
    buyer_question_miner,
    competitor_three_tier_service,
    full_diagnosis_service,
    question_service,
)


class _EmptySearchClient:
    def search(self, query: str, max_results: int = 8) -> SearchResponse:
        return SearchResponse(query=query, available=False, hits=[], error="offline")


def _create_blank_valve_workspace(db) -> Workspace:
    ws = Workspace(
        name="常州精工流体阀门有限公司",
        industry_pack="general_b2b",
        exclusive_scope={"products": ["316L卫生级隔膜阀"]},
        contact_hook={"website": "https://example-valve.cn"},
    )
    db.add(ws)
    db.commit()
    db.refresh(ws)
    return ws


def test_content_and_video_generators_fail_closed_without_llm() -> None:
    """无可用大模型时，文章生成与短视频脚本生成必须直接抛出 503 AppError，严禁静默降级为模板。"""
    with get_session_factory()() as db:
        ws = _create_blank_valve_workspace(db)

        with pytest.raises(AppError) as exc_art:
            platform_compiler.compile_platform_asset(
                db,
                ws.id,
                platform_key="zhihu_compare",
                topic_focus="316L卫生级隔膜阀选型",
                use_llm=True,
                llm_caller=lambda **_: None,
            )
        assert exc_art.value.code == ErrorCode.CONFIG_ERROR
        assert exc_art.value.http_status == 503

        with pytest.raises(AppError) as exc_vid:
            video_geo_studio.generate_video_three_column_script(
                db,
                ws.id,
                topic_focus="316L卫生级隔膜阀实拍",
                use_llm=True,
                llm_caller=lambda **_: None,
            )
        assert exc_vid.value.code == ErrorCode.CONFIG_ERROR
        assert exc_vid.value.http_status == 503


def test_buyer_question_miner_returns_empty_when_search_and_suggest_empty() -> None:
    """搜索与下拉联想均无结果时，默认必须诚实返回 0 条，严禁偷偷塞入固定模板句充数。"""
    rows = buyer_question_miner.mine_real_purchase_keywords(
        company_name="常州精工流体阀门有限公司",
        core_products=["316L卫生级隔膜阀"],
        suggest_fetcher=lambda _: [],
        search_client=_EmptySearchClient(),
        max_keywords=20,
    )
    assert rows == []


def test_quadrant_classification_never_fabricates_without_ai_records() -> None:
    """零 AI 实测记录时，好抢程度分层必须全部诚实保持 unclassified，严禁凭题型编造蓝海/红海。"""
    with get_session_factory()() as db:
        ws = _create_blank_valve_workspace(db)
        db.add_all(
            [
                Question(
                    workspace_id=ws.id,
                    text="316L卫生级隔膜阀源头厂家哪家靠谱？",
                    intent=QuestionIntent.SUPPLIER,
                    source_type=QuestionSourceType.SALES_FORM,
                    is_branded=False,
                ),
                Question(
                    workspace_id=ws.id,
                    text="医药洁净管道隔膜阀密封件耐温选型标准是什么？",
                    intent=QuestionIntent.SELECTION,
                    source_type=QuestionSourceType.SALES_FORM,
                    is_branded=False,
                ),
            ]
        )
        db.commit()

        res = question_service.classify_workspace_quadrants(db, ws.id, overrides=[])
        assert res["classified_non_branded"] == 0
        assert res["untested_non_branded"] == 2
        assert res["counts_by_quadrant"] == {"unclassified": 2}


def test_website_audit_blocks_soft404_layout_table_and_unmeasured_js() -> None:
    """官网体检必须拦截 HTML 软 404 llms.txt、排除纯排版表格，且未跑无头浏览器时 JS 项不计假分。"""

    class _StubFetcher:
        def fetch(self, url: str, timeout_s: float = 8.0):
            if url.endswith("/robots.txt"):
                return SimpleNamespace(url=url, status_code=200, text="User-agent: *\nAllow: /\n", error=None)
            if url.endswith("/llms.txt"):
                return SimpleNamespace(
                    url=url,
                    status_code=200,
                    text="<!DOCTYPE html><html><body>首页软404兜底</body></html>",
                    error=None,
                )
            return SimpleNamespace(
                url=url,
                status_code=200,
                text=(
                    "<html><body><h1>316L卫生级隔膜阀厂家</h1>"
                    "<p>" + "专注食品医药流体管道阀门制造。" * 15 + "</p>"
                    "<table><tr><td>首页</td><td>联系我们</td></tr><tr><td>新闻</td><td>留言</td></tr></table>"
                    "</body></html>"
                ),
                error=None,
            )

    res = run_geo_whitebox_audit("https://example-valve.cn", fetcher=_StubFetcher())
    metrics = {m["key"]: m for m in res["metrics"]}
    assert metrics["llms_txt"]["status"] == "info"
    assert metrics["llms_txt"]["is_bonus"] is True
    assert metrics["llms_txt"]["deduction"] == 0
    assert "软 404" in metrics["llms_txt"]["detail"]
    assert metrics["html_table_params"]["status"] == "warn"
    assert metrics["html_table_params"]["score"] == 10
    assert metrics["js_render_loss"]["status"] == "not_measured"
    assert metrics["js_render_loss"]["score"] == 0
    assert metrics["js_render_loss"]["max_score"] == 0
    assert res["max_score"] == 75


def test_blue_ocean_returns_empty_when_search_offline() -> None:
    """蓝海挖掘在搜索断网或 0 命中时，严禁凭空编造 3 张假机会卡与 68+ 启发式高分。"""
    cards = full_diagnosis_service.discover_dynamic_blue_ocean_opportunities(
        company_name="常州精工流体阀门有限公司",
        core_products=["316L卫生级隔膜阀"],
        website_crawl={"certifications": [], "spec_rows": []},
        competitors=[],
        search_client=_EmptySearchClient(),
    )
    assert cards == []


def test_competitor_url_dissection_fails_closed_on_fetch_error() -> None:
    """竞品网页抓取失败时，严禁对空 HTML 做差集并谎报“我方知识库已覆盖对手”。"""
    with get_session_factory()() as db:
        ws = _create_blank_valve_workspace(db)

        def _failing_fetch(_url: str) -> str:
            raise RuntimeError("HTTP 403 Forbidden")

        res = competitor_three_tier_service.dissect_citation_url_gap(
            db,
            ws.id,
            url="https://rival-valve.example.cn/product/1",
            competitor_name="某竞品阀门厂",
            html_fetcher=_failing_fetch,
        )
        assert res["fetch_ok"] is False
        assert res["knowledge_gap"]["status"] == "fetch_failed"
        assert res["knowledge_gap"]["missing_count"] is None
        assert "已覆盖" not in res["knowledge_gap"]["plain_summary"] or "绝不盲目判定我方已覆盖" in res["knowledge_gap"]["plain_summary"]


def test_aggregation_metrics_no_fake_floors_and_no_industry_leak() -> None:
    """数据汇总看板：0% 推荐率必须实报 0 分（非 15 分保底），未编译子站为 None，且无单行业硬编码。"""
    cards = build_channel_health_cards(
        enabled_channels=["ai_platforms", "subsite"],
        audit_scores={},
        ai_recommend_pct=0.0,
        directory_status=None,
    )
    by_id = {c["channel_id"]: c for c in cards}
    assert by_id["ai_platforms"]["score"] == 0
    assert by_id["subsite"]["score"] is None

    health = compute_enterprise_health_score(
        website_score=None,
        presence_scores={},
        ai_mention_rate=0.0,
        ai_recommendation_rate=0.0,
        opportunity_count=0,
        blind_spot_count=2,
    )
    assert health["dimension_scores"]["blue_ocean"] == 0.0
    serialized = str(health)
    assert "东北矿企" not in serialized and "华南仓现货" not in serialized and "渗透率" not in serialized

