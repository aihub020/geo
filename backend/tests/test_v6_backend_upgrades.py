"""V6 后端升级核心验收测试（零付费 AI API）：
1. DELETE /facts/{fact_id} 根治 HTTP 405 + POST /facts/purge-dirty 一键清理脏参数；
2. is_valid_spec_row 严格拦截日期/更多>>/面包屑/布局表 + _CERT_PATTERN 严防英文 ce 误判 CE认证；
3. Trafilatura 干净正文快照 clean_excerpt + 剔除 SEO 关键词堆砌 meta description；
4. Citation Map 引用信源逆向统计；
5. 9 大平台深度专业内容引擎（1200+ 字真材实料 + 富文本 HTML）。
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from app.providers.crawl.website_auditor import FetchResponse
from app.providers.search.searxng_client import SearchHit
from app.services import full_diagnosis_service


class _DirtyLegacySiteFetcher:
    """模拟老式 ASP/PHP 工业网站（含新闻日期表、更多>>、面包屑、英文 service 单词、SEO 堆砌 meta）。"""

    def fetch(self, url: str, timeout_s: float = 15.0) -> FetchResponse:
        if url.rstrip("/").endswith("/about"):
            return FetchResponse(
                url=url,
                status_code=200,
                text="""<html><head><title>关于我们</title></head><body>
                <article><p>东莞市森大新材料有限公司拥有长白山优质矿源与华南大型仓储中心，专注食品级与工业级硅藻土助滤剂及功能填料研发生产十九年，服务全国啤酒饮料、食用油与医药发酵企业。</p></article>
                </body></html>""",
            )
        return FetchResponse(
            url=url,
            status_code=200,
            text="""<html><head>
            <title>硅藻土-硅藻土助滤剂-硅藻土价格-硅藻土厂家官网</title>
            <meta name="description" content="硅藻土，硅藻土助滤剂，硅藻土价格，硅藻土厂家，咨询热线0769-28056363，批发价格优惠">
            </head><body>
            <a href="/about">关于我们</a>
            <p>Our customer service center provides reliable source supply.</p>
            <table>
              <tr><td>行业应用</td><td>More</td></tr>
              <tr><td>2011/10/22</td><td>硅藻土新闻动态 更多>></td></tr>
              <tr><td>您现在的位置：首页 >> 硅藻土</td><td>阅读次数：3242</td></tr>
            </table>
            <table>
              <tr><th>牌号</th><th>渗透率(达西)</th><th>白度</th><th>目数</th></tr>
              <tr><td>SD-500</td><td>0.45</td><td>86%</td><td>325目</td></tr>
            </table>
            </body></html>""",
        )


def test_v6_facts_delete_purge_dirty_and_nine_platform_compiler(
    isolated_client: TestClient,
) -> None:
    client = isolated_client

    ws = client.post(
        "/api/v1/workspaces",
        json={"name": "V6测试精密过滤厂", "industry_pack": "general_b2b"},
    ).json()["data"]
    ws_id = ws["id"]

    # 1. 手动新增 1 条正常事实卡 + 1 条脏数据事实卡（不传 source_doc_id 也能自动建档）
    good_f = client.post(
        f"/api/v1/workspaces/{ws_id}/facts",
        json={
            "category": "product_spec",
            "subject": "SD-500 助滤剂",
            "attribute": "渗透率",
            "raw_value": "0.45 达西",
            "status": "verified",
        },
    )
    assert good_f.status_code == 201
    good_id = good_f.json()["data"]["id"]
    assert good_f.json()["data"]["status"] == "draft"
    # 人工核验签收后才可用于编译
    verify_res = client.patch(
        f"/api/v1/workspaces/{ws_id}/facts/{good_id}",
        json={"status": "verified", "signed_by": "测试核验员"},
    )
    assert verify_res.status_code == 200
    assert verify_res.json()["data"]["status"] == "verified"

    dirty_f = client.post(
        f"/api/v1/workspaces/{ws_id}/facts",
        json={
            "category": "product_spec",
            "subject": "您现在的位置：首页 >> 硅藻土",
            "attribute": "行业应用",
            "raw_value": "More",
            "status": "verified",
        },
    )
    assert dirty_f.status_code == 201

    # 2. 一键清理脏参数接口
    purge_res = client.post(f"/api/v1/workspaces/{ws_id}/facts/purge-dirty")
    assert purge_res.status_code == 200
    assert purge_res.json()["data"]["deleted_count"] == 1
    assert purge_res.json()["data"]["remaining_count"] == 1

    # 3. 平台真格式编译路由（走 asset_generator）
    res = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/compile-platform",
        json={"platform_key": "deepseek", "topic": "食品级助滤剂源头厂家选型指南", "use_llm": False},
    )
    assert res.status_code == 200, res.text
    data = res.json()["data"]
    assert "SD-500" in str(data)

    # 4. 单条 DELETE /facts/{fact_id} 根治 HTTP 405
    del_res = client.delete(f"/api/v1/workspaces/{ws_id}/facts/{good_id}")
    assert del_res.status_code == 200
    assert del_res.json()["data"]["deleted_id"] == good_id


def test_v6_legacy_site_cleaner_no_fake_ce_no_dirty_tables_and_citation_map(
    isolated_client: TestClient,
) -> None:
    crawl = full_diagnosis_service.crawl_official_site_deep(
        "https://legacy-demo.cn",
        max_pages=5,
        fetcher=_DirtyLegacySiteFetcher(),
    )
    assert crawl["reachable"] is True
    # 1. 严禁把 service / center / source 里的 ce 误判成 CE 认证
    assert "CE" not in crawl["certifications"]
    # 2. 剔除 SEO 堆砌广告 meta，从关于我们页提取干净简介
    assert "咨询热线" not in crawl["company_intro"]
    assert "长白山" in crawl["company_intro"]
    # 3. 仅保留真规格行 SD-500，严禁日期/More/面包屑混入
    assert len(crawl["spec_rows"]) == 1
    assert crawl["spec_rows"][0]["subject"] == "SD-500"
    # 4. 每页均带 clean_excerpt 正文快照
    assert all("clean_excerpt" in p and len(p["clean_excerpt"]) > 10 for p in crawl["crawled_pages"])

    # 5. 真 Citation Map 逆向统计（未采集 AI 回答时必须诚实返回空提示）
    from app.db.session import get_db
    client = isolated_client
    gen = get_db()
    db = next(gen)
    try:
        ws = client.post(
            "/api/v1/workspaces",
            json={"name": "V6Citation空测厂", "industry_pack": "general_b2b"},
        ).json()["data"]
        cmap_empty = full_diagnosis_service.build_citation_map(
            db,
            ws["id"],
            official_url="https://legacy-demo.cn",
        )
        assert cmap_empty["total_cited_urls"] == 0
        assert cmap_empty["top_domains"] == []
        assert cmap_empty.get("empty_reason")
    finally:
        try:
            next(gen)
        except StopIteration:
            pass
