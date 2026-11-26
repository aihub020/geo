"""T-05 核心测试：全网 6 维官网/平台体检、20 条硅藻土询盘零 PII 残留脱敏与诊断清单导出。"""

from __future__ import annotations

import csv
import io
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import ErrorCode
from app.db import create_db_engine, get_db
from app.db.models import Inquiry
from app.main import create_app
from app.providers.crawl.website_auditor import FetchResponse
from app.services import audit_service


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def isolated_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    bundle = get_config_bundle()
    monkeypatch.setattr(bundle.settings.paths, "exports_dir", str(tmp_path / "exports"))

    db_path = tmp_path / "t05_geo.db"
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

    app.dependency_overrides.clear()
    engine.dispose()


def _create_workspace(client: TestClient, name: str) -> str:
    resp = client.post(
        "/api/v1/workspaces",
        json={"name": name, "industry_pack": "diatomite", "tier": "audit"},
    )
    assert resp.status_code == 201
    return resp.json()["data"]["id"]


def test_website_audit_detects_tdk_jsonld_js_and_robots_ai_block(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证官网体检准确识别 TDK 缺失、无 JSON-LD、JS 空壳、缺 sitemap 及 robots 封禁 AI 爬虫。"""
    client, SessionLocal = isolated_env
    ws_id = _create_workspace(client, "森大硅藻土官网测试")

    class _MockFetcher:
        def fetch(self, url: str, timeout_s: float) -> FetchResponse:
            if url.endswith("/robots.txt"):
                return FetchResponse(
                    url=url,
                    status_code=200,
                    text="User-agent: Bytespider\nDisallow: /\n\nUser-agent: GPTBot\nDisallow: /\n",
                )
            if url.endswith("/sitemap.xml"):
                return FetchResponse(url=url, status_code=404, text="Not Found")
            if url.endswith("/products"):
                return FetchResponse(
                    url=url,
                    status_code=200,
                    text="<html><head><title>相同标题</title></head><body><h1>助滤剂</h1><p>森大硅藻土产品列表</p></body></html>",
                )
            return FetchResponse(
                url=url,
                status_code=200,
                text=(
                    "<html><head><title>相同标题</title></head>"
                    "<body><div id='root'></div><script src='/a.js'></script><script src='/b.js'></script>"
                    "<a href='/products'>产品中心</a></body></html>"
                ),
            )

    with SessionLocal() as db:
        audit = audit_service.run_audit(
            db,
            ws_id,
            {"dimension": "website", "target_url": "https://www.senda-test.com"},
            fetcher=_MockFetcher(),
        )
        codes = {iss["code"] for iss in audit.issues_json}
        assert "WEB_MISSING_DESCRIPTION" in codes
        assert "WEB_DUPLICATE_TITLE" in codes
        assert "WEB_MISSING_JSONLD" in codes
        assert "WEB_NO_VIEWPORT" in codes
        assert "WEB_JS_RENDER_RISK" in codes
        assert "WEB_ROBOTS_BLOCK_AI_BOT" in codes
        assert "WEB_MISSING_SITEMAP" in codes
        assert audit.score is not None and audit.score < 60
        assert all(iss.get("business_impact") for iss in audit.issues_json)
        assert len(audit.consistency_json["pages"]) == 2
        assert len(audit.consistency_json["check_items"]) >= 5
        bots = {b["name"]: b["allowed"] for b in audit.consistency_json["ai_bot_status"]}
        assert bots["Bytespider"] is False
        assert bots["GPTBot"] is False
        assert bots["Baiduspider"] is True


def test_multidimensional_audits_and_workspace_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证 B2B/百科/工商/自媒体/SEO 维度体检规则计算与跨工作区硬隔离。"""
    client, _ = isolated_env
    ws_a = _create_workspace(client, "森大硅藻土A")
    ws_b = _create_workspace(client, "竞品隔离B")

    b2b_resp = client.post(
        f"/api/v1/workspaces/{ws_a}/audits/run",
        json={
            "dimension": "b2b",
            "metrics": {
                "registered_domains": ["b2b.baidu.com"],
                "has_fact_conflict": True,
            },
        },
    )
    assert b2b_resp.status_code == 201
    b2b_codes = {iss["code"] for iss in b2b_resp.json()["data"]["issues_json"]}
    assert "B2B_MISSING_HIGH_PRIORITY" in b2b_codes
    assert "B2B_FACT_INCONSISTENT" in b2b_codes

    wiki_resp = client.post(
        f"/api/v1/workspaces/{ws_a}/audits/run",
        json={
            "dimension": "wiki",
            "metrics": {
                "has_wiki_entry": False,
                "evidence_urls": "https://baike.baidu.com/item/森大硅藻土",
            },
        },
    )
    assert wiki_resp.status_code == 201
    wiki_issue = wiki_resp.json()["data"]["issues_json"][0]
    assert wiki_issue["code"] == "WIKI_MISSING_ENTRY"
    assert wiki_issue["affected_urls"] == ["https://baike.baidu.com/item/森大硅藻土"]
    assert len(wiki_resp.json()["data"]["consistency_json"]["check_items"]) >= 2

    # SEO 收录仅 10 页（低于 20 页阈值）即使勾选首页收录也不得返回 100 分
    seo_low_resp = client.post(
        f"/api/v1/workspaces/{ws_a}/audits/run",
        json={
            "dimension": "seo",
            "metrics": {"brand_indexed": True, "indexed_pages": 10, "has_negative_serp": False},
        },
    )
    assert seo_low_resp.status_code == 201
    seo_data = seo_low_resp.json()["data"]
    assert seo_data["score"] < 100
    assert seo_data["issues_json"][0]["code"] == "SEO_LOW_BRAND_COVERAGE"

    # 校验标准 CSV 模板下载接口（含 UTF-8-BOM 且可直接导入脱敏）
    tpl_resp = client.get("/api/v1/inquiries/template-csv")
    assert tpl_resp.status_code == 200
    assert "text/csv" in tpl_resp.headers["content-type"]
    assert "询盘内容" in tpl_resp.content.decode("utf-8-sig")

    # 工作区 B 看不到工作区 A 的任何体检记录
    b_audits = client.get(f"/api/v1/workspaces/{ws_b}/audits").json()["data"]["audits"]
    assert b_audits == []

    # 不存在的工作区返回 404
    missing = client.get("/api/v1/workspaces/non-existent-ws/process-diagnosis")
    assert missing.status_code == 404
    assert missing.json()["code"] == ErrorCode.RESOURCE_NOT_FOUND


def test_20_inquiries_csv_masking_zero_pii_leak_and_checklist_export(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证 20 条真实格式硅藻土询盘导入后数据库零明文 PII 残留，及诊断清单导出完整。"""
    client, SessionLocal = isolated_env
    ws_id = _create_workspace(client, "森大硅藻土诊断区")

    # 构造 20 条包含手机号、座机、邮箱、微信号、人名、企业名称的模拟询盘 CSV
    sensitive_tokens: list[str] = []
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "渠道",
            "咨询时间",
            "询盘内容",
            "联系人",
            "公司",
            "手机",
            "邮箱",
            "首次响应分钟",
            "跟进次数",
            "是否成交",
            "AI来源",
        ]
    )

    sample_names = ["张伟", "李敏", "王建国", "赵丽", "陈强"]
    sample_companies = [
        "苏州宏达过滤科技有限公司",
        "青岛海润啤酒酿造有限公司",
        "佛山新瑞涂料材料厂",
        "济南康源食用油股份有限公司",
        "宁波华清环保设备有限公司",
    ]
    for idx in range(20):
        person = sample_names[idx % len(sample_names)]
        comp = sample_companies[idx % len(sample_companies)]
        phone = f"138{1000 + idx:04d}{2000 + idx:04d}"
        email = f"buyer{idx}@factory-test{idx}.com"
        wechat = f"wx_buyer_{1000 + idx}"
        landline = f"0512-6688{1000 + idx:04d}"
        sensitive_tokens.extend([person, comp, phone, email, wechat, landline])

        raw_msg = (
            f"你好，我是{comp}的{person}（微信：{wechat}），"
            f"请问食品级硅藻土助滤剂CD-300一吨多少钱？能否替代进口Celite？"
            f"请联系手机 {phone} 或座机 {landline}，发报价到 {email}。"
        )
        source_ai = "豆包" if idx < 6 else ("DeepSeek" if idx < 10 else "")
        resp_mins = 15 if idx < 8 else 65  # 12 条超过 30m SLA
        followups = 4 if idx < 8 else 1
        converted = "是" if idx < 4 else "否"

        writer.writerow(
            [
                "官网表单" if idx % 2 == 0 else "百度爱采购",
                f"2026-11-{(idx % 20) + 1:02d} 10:30",
                raw_msg,
                person,
                comp,
                phone,
                email,
                resp_mins,
                followups,
                converted,
                source_ai,
            ]
        )

    csv_bytes = buf.getvalue().encode("utf-8-sig")
    up_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/inquiries/import-csv",
        files={"file": ("inquiries_20.csv", csv_bytes, "text/csv")},
    )
    assert up_resp.status_code == 201
    up_data = up_resp.json()["data"]
    assert up_data["imported_count"] == 20
    assert up_data["masking_stats"]["phone"] >= 40
    assert up_data["masking_stats"]["email"] >= 20
    assert up_data["masking_stats"]["company"] >= 20
    assert up_data["masking_stats"]["person"] >= 20

    # 直接核查数据库表 inquiries 中零明文 PII 残留
    with SessionLocal() as db:
        db_rows = list(db.scalars(select(Inquiry).where(Inquiry.workspace_id == ws_id)).all())
        assert len(db_rows) == 20
        for row in db_rows:
            for secret in sensitive_tokens:
                assert secret not in row.masked_text, f"检测到明文敏感词泄漏: {secret} -> {row.masked_text}"
            assert "[手机号已脱敏]" in row.masked_text
            assert "[邮箱已脱敏]" in row.masked_text
            assert "[客户企业已脱敏]" in row.masked_text
            assert "[联系人已脱敏]" in row.masked_text

    # 校验流程诊断统计指标
    diag_resp = client.get(f"/api/v1/workspaces/{ws_id}/process-diagnosis")
    assert diag_resp.status_code == 200
    diag = diag_resp.json()["data"]
    assert diag["total_inquiries"] == 20
    assert diag["sla_breach_count"] == 12
    assert diag["ai_source_count"] == 10
    assert diag["ai_source_rate"] == pytest.approx(0.5)
    assert diag["converted_count"] == 4
    assert diag["conversion_rate"] == pytest.approx(0.2)

    # 运行 process 维度体检并导出《网络营销体检与获客流程诊断清单》
    proc_audit = client.post(
        f"/api/v1/workspaces/{ws_id}/audits/run",
        json={"dimension": "process"},
    )
    assert proc_audit.status_code == 201
    proc_codes = {i["code"] for i in proc_audit.json()["data"]["issues_json"]}
    assert "PROCESS_SLOW_FIRST_RESPONSE" in proc_codes
    assert "PROCESS_LOW_FOLLOWUP" in proc_codes

    html_res = client.post(
        f"/api/v1/workspaces/{ws_id}/audits/export-checklist",
        json={"format": "html"},
    )
    assert html_res.status_code == 200
    assert Path(html_res.json()["data"]["output_path"]).exists()
    assert "《网络营销体检与获客流程诊断清单》" in html_res.json()["data"]["content"]

    md_res = client.post(
        f"/api/v1/workspaces/{ws_id}/audits/export-checklist",
        json={"format": "markdown"},
    )
    assert md_res.status_code == 200
    assert Path(md_res.json()["data"]["output_path"]).exists()
