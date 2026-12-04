"""工单 1D 回归测试：《接地气版一键抢单诊断报告》与月度战报/一键转正全链路。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT
from app.db import create_db_engine, get_db
from app.main import create_app


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def grab_order_env(tmp_path: Path) -> Generator[TestClient, None, None]:
    db_path = tmp_path / "test_1d.db"
    command.upgrade(_make_alembic_config(db_path), "head")
    engine = create_db_engine(f"sqlite:///{db_path.as_posix()}")
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    app = create_app()

    def _override_db() -> Generator:
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as client:
        yield client
    engine.dispose()


def test_grab_order_report_and_convert_official_for_ordinary_sme(
    grab_order_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证非硅藻土普通中小企业：极简 4 项输入 -> 4 块实战抢单报告 -> 可打印 HTML -> 一键转正继承。"""
    from app.providers.search.searxng_client import SearchResponse
    from app.services import full_diagnosis_service

    class _OfflineSearchClient:
        def search(self, query: str, *, engines=None, max_results: int = 10) -> SearchResponse:
            return SearchResponse(query=query, available=True, hits=[])

    monkeypatch.setattr(full_diagnosis_service, "SmartSearchClient", _OfflineSearchClient)
    client = grab_order_env

    # 1. 极简 30 秒输入（无官网留空）
    diag_res = client.post(
        "/api/v1/workspaces/full-diagnosis",
        json={
            "company_name": "江阴顺达食品级不锈钢管件厂",
            "website_url": "",
            "main_products": ["316L卫生级卡箍接头", "食品级无缝不锈钢弯头"],
            "target_customers": "华东乳制品厂、全国制药设备厂",
            "common_questions": ["食品厂管道卡箍用304还是316L？", "316L卫生级管件源头厂家哪家好？"],
            "excluded_orders": "零散小单",
            "industry_pack": "general_b2b",
        },
    )
    assert diag_res.status_code == 201
    diag_data = diag_res.json()["data"]
    ws_id = diag_data["workspace_id"]
    assert diag_data["grab_order_inputs"]["target_customers"] == "华东乳制品厂、全国制药设备厂"

# 2. 获取《一键诊断报告》四块诊断内容
    rpt_res = client.get(f"/api/v1/workspaces/{ws_id}/reports/grab-order")
    assert rpt_res.status_code == 200
    rpt = rpt_res.json()["data"]
    assert rpt["inputs_summary"]["excluded_orders"] == "零散小单"
    b1 = rpt["block1_ai_recommendations"]
    b2 = rpt["block2_enterprise_reality"]
    b3 = rpt["block3_market_opportunities"]
    b4 = rpt["block4_diagnosis_conclusions"]
    assert isinstance(b1["self_quotes"], list)
    # 未勾选 AI 实测时，块 1 必须如实标注没有 AI 回答数据，而不是留空白或编造
    assert b1["has_ai_probe_data"] is False
    assert b1["probe"]["ran"] is False
    assert "未运行 AI 实测" in b1["verdict_text"]
    # 块 2 是优势/短板与同行依据，不再是“竞品信源清单”
    assert isinstance(b2["strengths"], list) and b2["strengths"]
    assert isinstance(b2["gaps"], list) and b2["gaps"]
    assert b2["citation_gap_note"]
    # 块 3 只保留客户真实问法（本用例 2 条客户亲口问），不再拿百度/搜狗下拉拼词充数
    assert len(b3["items"]) >= 2
    assert sum(1 for i in b3["items"] if i["kind_label"] == "客户亲口问") >= 2
    for item in b3["items"]:
        assert item["kind_label"] in {"客户亲口问", "买家求助帖", "诊断样本问法"}
        assert item["ai_coverage"] == "not_covered"
        assert "baidu.com" not in item["keyword"]
        assert " · " not in item["keyword"]
    # 块 4 是三条诊断判断，不再是强制优化任务；且同行数量与块 1 真实结果一致
    assert len(b4) == 3
    assert b3["market_summary"]["rival_count"] == len(b1["ai_mentioned_competitors"])

    # 3. 导出独立打印版 HTML（旧 3 屏刺痛/破冰简报入口已废除）
    html_res = client.get(f"/api/v1/workspaces/{ws_id}/reports/grab-order/html")
    assert html_res.status_code == 200
    assert "一键诊断报告" in html_res.text
    assert "一、企业现在在 AI 里是什么位置" in html_res.text
    assert "逐条问法：AI 有没有提到你" in html_res.text
    assert "四、三条诊断判断（供企业参考）" in html_res.text
    assert "baidu.com/s?wd=" not in html_res.text
    assert "深度诊断书" not in html_res.text
    legacy_html = client.get(f"/api/v1/workspaces/{ws_id}/presales-diagnosis/html")
    assert legacy_html.status_code == 404

    # 4. 一键转正式工作台无缝继承产品、同行与蓝海词
    conv_res = client.post(f"/api/v1/workspaces/{ws_id}/convert-official")
    assert conv_res.status_code == 200
    conv = conv_res.json()["data"]
    assert conv["tier"] == "managed"
    assert conv["client_portal_enabled"] is True
    assert conv["inherited_products"] >= 2
    assert conv["inherited_keywords"] >= 2
