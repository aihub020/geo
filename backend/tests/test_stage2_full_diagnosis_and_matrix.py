"""阶段 2 核心验收测试（零付费 API、双行业盲测：氟塑料磁力泵 vs 全自动包装机械）。

覆盖：
1. 官网多内页深爬自动填满企业基本资料库（FactCard）；
2. 全网 5 大类 25+ 平台字典加载与真实探测；
3. 100% 跨行业通用同行发现与同行高排名网页盲区扒皮（严禁出现硅藻土硬编码泄漏）；
4. 真实下拉词根去重（严防重复拼接病句）与买家痛点分级；
5. 动态同行对比指标列增删改 + 单元格修订 + 自动爬虫抽取填充（严守 21 表上限不加新表）；
6. 浏览器插件自媒体/B2B 一键吸取接口（我方证据 / 同行靶子 / 评论痛点词）；
7. 严禁生成 example-competitor.local 假网址。
"""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, Entity, EntityRole, FactCard, Question
from app.main import create_app
from app.providers.crawl.website_auditor import FetchResponse
from app.providers.search.searxng_client import SearchHit, SearchResponse
from app.services import full_diagnosis_service, workspace_service


class _FakeSiteFetcher:
    """确定性离线多内页网站模拟器（零外网依赖）。"""

    def __init__(self, pages: dict[str, str]) -> None:
        self.pages = pages

    def fetch(self, url: str, timeout_s: float = 15.0) -> FetchResponse:
        norm = url.rstrip("/")
        for k, html in self.pages.items():
            if k.rstrip("/") == norm:
                return FetchResponse(url=url, status_code=200, text=html)
        return FetchResponse(url=url, status_code=404, text="")


class _FakeSearchClient:
    """确定性离线元搜索模拟器（模拟 SearXNG 返回真实结构命中）。"""

    def __init__(self, hits_by_keyword: dict[str, list[SearchHit]]) -> None:
        self.hits_by_keyword = hits_by_keyword

    def search(self, query: str, *, engines=None, max_results: int = 10) -> SearchResponse:
        matched: list[SearchHit] = []
        for k, hits in self.hits_by_keyword.items():
            if k in query:
                matched.extend(hits)
        return SearchResponse(query=query, available=True, hits=matched[:max_results])


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return SessionLocal()


def test_double_blind_cross_industry_full_diagnosis() -> None:
    """双行业盲测：氟塑料磁力泵企业 + 全自动包装机企业，验证 5 步真采集零硅藻土泄漏。"""
    db = _make_memory_db()
    try:
        # 行业 A：氟塑料磁力泵制造企业
        pump_fetcher = _FakeSiteFetcher(
            {
                "https://huadong-pump.cn": """
                    <html><head><title>华东耐腐泵业 - 氟塑料磁力泵源头厂家</title>
                    <meta name="description" content="华东耐腐泵业专注衬氟磁力泵与耐酸碱化工泵源头制造20年，支持免费选型与寄样。"></head>
                    <body>
                      <nav>
                        <a href="/about">关于我们</a>
                        <a href="/products">产品中心</a>
                        <a href="/certs">资质荣誉</a>
                        <a href="/contact">联系我们</a>
                      </nav>
                      <h1>氟塑料磁力泵</h1>
                    </body></html>
                """,
                "https://huadong-pump.cn/about": "<html><body><p>江苏华东耐腐泵业有限公司成立于2006年，自有铸造与衬氟车间，专注强酸强碱工况无泄漏磁力泵研发制造。</p></body></html>",
                "https://huadong-pump.cn/products": """
                    <html><body><h2>CQB-F 氟塑料磁力泵</h2>
                    <table>
                      <tr><th>型号</th><th>流量</th><th>扬程</th><th>耐温</th></tr>
                      <tr><td>CQB50-32-160F</td><td>12.5m3/h</td><td>32m</td><td>120℃</td></tr>
                      <tr><td>IMD65-50-160</td><td>25m3/h</td><td>36m</td><td>150℃</td></tr>
                    </table></body></html>
                """,
                "https://huadong-pump.cn/certs": "<html><body><p>已通过 ISO 9001 质量管理体系认证、CE认证、高新技术企业认定。</p></body></html>",
                "https://huadong-pump.cn/contact": "<html><body><p>联系电话：400-888-6612，厂址：江苏省靖江市工业园区88号</p></body></html>",
                "https://comp-pump.cn/p1": "<html><head><title>耐酸碱磁力泵哪家好？源头厂家推荐</title></head><body><h1>大洋泵业</h1><p>专业生产化工泵，欢迎来电咨询价格。</p></body></html>",
            }
        )
        pump_search = _FakeSearchClient(
            {
                "华东耐腐泵业": [
                    SearchHit(title="华东耐腐泵业-知乎技术专栏", url="https://zhihu.com/p/101", content="氟塑料磁力泵选型指南", domain="zhihu.com"),
                    SearchHit(title="氟塑料磁力泵退磁故障怎么排查？ - 知乎", url="https://zhihu.com/question/202", content="耐酸碱泵退磁原因", domain="zhihu.com"),
                ],
                "氟塑料磁力泵": [
                    SearchHit(title="国内靠谱磁力泵厂家：江苏大洋泵业有限公司与安徽绿环泵阀有限公司", url="https://comp-pump.cn/p1", content="源头生产厂家对比", domain="comp-pump.cn"),
                ],
            }
        )
        res_a = full_diagnosis_service.run_full_diagnosis(
            db,
            company_name="江苏华东耐腐泵业有限公司",
            website_url="https://huadong-pump.cn",
            main_products=["华东耐腐泵业氟塑料磁力泵"],
            industry_label="化工耐腐泵阀",
            fetcher=pump_fetcher,
            search_client=pump_search,
            suggest_fetcher=lambda q: [f"{q}推荐", f"{q}价格行情"],
        )

        assert res_a["stats"]["crawled_pages"] >= 5
        assert res_a["stats"]["facts_created"] >= 4
        assert res_a["platform_probe"]["total_probed"] >= 20
        assert any(c["name"] == "江苏大洋泵业有限公司" for c in res_a["competitors"])
        # 验证同行扒皮自动识别盲区
        top_comp = next(c for c in res_a["competitors"] if c["name"] == "江苏大洋泵业有限公司")
        assert top_comp["page_dissection"] is not None
        assert len(top_comp["page_dissection"]["blind_spots"]) >= 2
        # 验证零硅藻土硬编码泄漏
        serialized = str(res_a)
        assert "硅藻土" not in serialized
        assert "example-competitor.local" not in serialized
        # 验证词根去重无“的”重复病句
        for kw in res_a["keywords"]:
            assert "华东耐腐泵业的华东" not in kw["text"]

        # 行业 B：全自动高速包装机械企业（双盲验证 100% 通用）
        pack_fetcher = _FakeSiteFetcher(
            {
                "https://ruida-pack.cn": """
                    <html><head><title>瑞达智能装备 - 全自动高速枕式包装机</title></head>
                    <body><a href="/products">产品中心</a><h1>全自动高速包装机</h1></body></html>
                """,
                "https://ruida-pack.cn/products": """
                    <html><body><h2>RD-450 伺服枕式包装机</h2>
                    <table><tr><th>型号</th><th>包装速度</th><th>功率</th></tr>
                    <tr><td>RD-450</td><td>260包/分</td><td>4.5kW</td></tr></table></body></html>
                """,
            }
        )
        pack_search = _FakeSearchClient(
            {
                "全自动": [
                    SearchHit(title="高速包装机厂家：温州恒力包装机械有限公司", url="https://hlpack.cn", content="伺服包装机源头厂", domain="hlpack.cn"),
                ]
            }
        )
        res_b = full_diagnosis_service.run_full_diagnosis(
            db,
            company_name="佛山瑞达智能装备有限公司",
            website_url="https://ruida-pack.cn",
            main_products=["全自动高速包装机"],
            industry_label="食品包装机械",
            fetcher=pack_fetcher,
            search_client=pack_search,
            suggest_fetcher=lambda q: [f"{q}源头厂家"],
        )
        assert res_b["stats"]["facts_created"] >= 2
        assert any(c["name"] == "温州恒力包装机械有限公司" for c in res_b["competitors"])
        assert "硅藻土" not in str(res_b)
    finally:
        db.close()


def test_dynamic_competitor_matrix_and_no_fake_watch_urls() -> None:
    """验证同行对比指标列自由增删改、自动抽取填充，且绝不生成 example-competitor.local。"""
    db = _make_memory_db()
    try:
        ws = workspace_service.create_workspace(
            db,
            {"name": "宁波精工阀业有限公司", "industry_pack": "general_b2b"},
        )
        comp = Entity(
            workspace_id=ws.id,
            name="浙江海天阀业有限公司",
            role=EntityRole.COMPETITOR,
            aliases=["海天阀业"],
            negative_aliases=[],
            domains=[],  # 故意留空域名，验证绝不编造 example-competitor.local
            anchors={},
        )
        db.add(comp)
        db.commit()
        db.refresh(comp)

        # 1. 同步监控绝不生成假网址
        sync_res = workspace_service.sync_competitor_watches(db, ws.id)
        assert sync_res["items"] == []

        # 2. 自定义增删改对比列
        updated = workspace_service.update_competitor_dimensions(
            db,
            ws.id,
            [
                {"key": "biz_type", "label": "源头工厂/贸易商"},
                {"key": "pressure", "label": "最高耐压等级"},
                {"key": "certs", "label": "权威认证"},
            ],
        )
        assert len(updated["dimensions"]) == 3
        assert updated["dimensions"][1]["label"] == "最高耐压等级"

        # 3. 修订单元格 + 自动爬取提取填充
        fake_fetcher = _FakeSiteFetcher(
            {
                "https://haitian-valve.cn": "<html><head><title>海天阀业</title></head><body><p>源头工厂直供，通过 ISO 9001 与 CE 认证，现货48小时发货。</p></body></html>"
            }
        )
        patched = workspace_service.update_entity_matrix_values(
            db,
            ws.id,
            comp.id,
            dimension_values={"pressure": "PN40 / 4.0MPa"},
            auto_extract=True,
            target_url="https://haitian-valve.cn",
            fetcher=fake_fetcher,
        )
        assert patched["dimension_values"]["pressure"] == "PN40 / 4.0MPa"
        assert "源头" in patched["dimension_values"]["biz_type"]
        assert "ISO 9001" in patched["dimension_values"]["certs"]
    finally:
        db.close()


def test_platforms_catalog_and_extension_social_capture_api(
    isolated_client: TestClient,
) -> None:
    """验证 25+ 平台字典接口与浏览器插件自媒体/B2B 一键吸取接口。"""
    client = isolated_client

    # 1. 平台字典读取（5 大类 25+ 平台）
    resp = client.get("/api/v1/system/platforms")
    assert resp.status_code == 200
    catalog = resp.json()["data"]
    assert len(catalog["platforms"]) >= 25

    # 2. 新建工作区并测试浏览器插件自媒体/B2B 吸取（我方证据 + 同行靶子 + 评论痛点词）
    ws_resp = client.post(
        "/api/v1/workspaces",
        json={"name": "测试智能分选设备厂", "industry_pack": "general_b2b"},
    )
    assert ws_resp.status_code == 201
    ws_id = ws_resp.json()["data"]["id"]

    cap1 = client.post(
        "/api/v1/calibration/page-capture",
        json={
            "workspace_id": ws_id,
            "platform": "xiaohongshu",
            "purpose": "competitor_target",
            "page_url": "https://www.xiaohongshu.com/explore/123456",
            "title": "光电分选机怎么选？3年工厂实测分享",
            "author": "某分选设备同行",
            "body_text": "我们厂做了10年分选机，支持各种物料测试，欢迎私信。",
            "pain_points": [
                "光电分选机价格多少钱一台？",
                "高湿物料分选容易误踢故障怎么解决？",
            ],
        },
    )
    assert cap1.status_code == 201
    data = cap1.json()["data"]
    assert data["entity_id"] is not None
    assert data["pain_points_created"] >= 1
