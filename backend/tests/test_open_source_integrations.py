"""整改包 4 自动化测试：SearXNG 全网自动体检/信号、Crawl4AI 竞品页剥离与 MinerU 解析路由。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.db import create_db_engine
from app.providers.crawl.website_auditor import FetchResponse, extract_competitor_page_markdown
from app.providers.parse.document_parser import DefaultDocumentParser, ParserDependencyError
from app.providers.search.searxng_client import SearchHit, SearchResponse
from app.providers.signals.base import SignalFetchContext
from app.providers.signals.registry import get_signal_provider, list_signal_providers
from app.services import audit_service, workspace_service


class _MockSearchTransport:
    def search(
        self,
        query: str,
        *,
        engines: list[str] | None = None,
        max_results: int = 10,
    ) -> SearchResponse:
        return SearchResponse(
            query=query,
            available=True,
            hits=[
                SearchHit(
                    title="森大硅藻土官网 - 食品级硅藻土助滤剂",
                    url="https://www.senda-diatomite.example.com/",
                    content="东莞市森大硅藻土材料有限公司，啤酒过滤专用。",
                    domain="senda-diatomite.example.com",
                ),
                SearchHit(
                    title="森大硅藻土 - 百度爱采购店铺",
                    url="https://b2b.baidu.com/shop/senda-123",
                    content="森大硅藻土源头工厂",
                    domain="b2b.baidu.com",
                ),
                SearchHit(
                    title="森大硅藻土_百度百科",
                    url="https://baike.baidu.com/item/senda",
                    content="硅藻土助滤剂生产企业",
                    domain="baike.baidu.com",
                ),
                SearchHit(
                    title="东莞市森大硅藻土材料有限公司 - 天眼查",
                    url="https://www.tianyancha.com/company/senda",
                    content="工商注册信息正常",
                    domain="tianyancha.com",
                ),
                SearchHit(
                    title="啤酒过滤怎么选硅藻土？ - 知乎",
                    url="https://zhuanlan.zhihu.com/p/123456",
                    content="森大硅藻土技术选型指南",
                    domain="zhuanlan.zhihu.com",
                ),
            ],
        )


class _MockPageFetcher:
    def fetch(self, url: str, timeout_s: float) -> FetchResponse:
        html = """
        <html>
          <head><title>啤酒过滤专用硅藻土助滤剂选型指南</title></head>
          <body>
            <h1>啤酒过滤专用硅藻土助滤剂选型指南</h1>
            <h2>一、核心理化指标</h2>
            <p>推荐选用渗透率 1.2 达西、白度 90%、酸溶铁 ≤ 120 mg/kg 的食品级助熔煅烧硅藻土。</p>
            <h2>二、325 目与微米对照</h2>
            <p>常规精滤采用 325 目（约 45 μm）梯度配比。</p>
          </body>
        </html>
        """
        return FetchResponse(url=url, status_code=200, text=html)


def _make_alembic_config(db_path: Path) -> Config:
    cfg = Config(str(REPO_ROOT / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_path = tmp_path / "t_os_tools.db"
    command.upgrade(_make_alembic_config(db_path), "head")
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    with SessionLocal() as db:
        yield db
    engine.dispose()


def test_searxng_auto_probe_saves_five_audit_dimensions(db_session: Session) -> None:
    """验证 SearXNG 一键自动探测并入库 SEO/B2B/百科/工商/自媒体 5 维体检结果。"""
    ws = workspace_service.create_workspace(
        db_session,
        {"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    )
    res = audit_service.run_auto_presence_probe(
        db_session,
        ws.id,
        search_client=_MockSearchTransport(),
    )
    assert res["available"] is True
    assert res["total_hits"] == 5
    dims = {item["dimension"] for item in res["audited_dimensions"]}
    assert dims == {"seo", "b2b", "wiki", "registry", "social"}


def test_searxng_signal_provider_registered_and_mock_works() -> None:
    """验证 SearXNG 信号源已注册，离线演练模式正常返回结构化商情线索。"""
    keys = [p.provider_key for p in list_signal_providers()]
    assert "searxng" in keys
    provider = get_signal_provider("searxng")
    bundle = get_config_bundle()
    pack = bundle.industry_packs["diatomite"]
    result = provider.fetch(
        SignalFetchContext(
            bundle=bundle,
            industry_pack_id="diatomite",
            pack=pack,
            mode="mock",
        )
    )
    assert result.status == "ok"
    assert len(result.items) >= 1


def test_extract_competitor_page_markdown_and_numeric_highlights() -> None:
    """验证竞品霸榜页正文剥离器提取标题大纲与定量参数亮点。"""
    brief = extract_competitor_page_markdown(
        "https://competitor.example.com/beer-filter",
        fetcher=_MockPageFetcher(),
    )
    assert brief["success"] is True
    assert "啤酒过滤专用硅藻土" in brief["title"]
    assert len(brief["headings"]) >= 2
    assert any("90%" in h or "120 mg/kg" in h or "325 目" in h for h in brief["numeric_highlights"])


def test_mineru_priority_routing_graceful_fallback(tmp_path: Path) -> None:
    """验证 PDF 解析按 settings.yaml 优先级（mineru -> docling）路由，未装时抛出清晰中文指引。"""
    fake_pdf = tmp_path / "sample_brochure.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4\n%mock\n")
    parser = DefaultDocumentParser()
    # 若本机未装 mineru/docling，应抛出明确的 ParserDependencyError 并含 mineru 提示
    try:
        parsed = parser.parse(fake_pdf)
        assert parsed.parser_used in {"mineru-pipeline", "mineru-api", "docling+rapidocr"}
    except ParserDependencyError as exc:
        assert "mineru" in str(exc).lower()
