"""T-14 核心测试：广告法禁用词 100% 拦截、[待确认] 禁入 ready/published、机器结构化文件防污染与多租户隔离。"""

from __future__ import annotations

from collections.abc import Generator
import hashlib
import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import ErrorCode
from app.db import create_db_engine, get_db
from app.db.models import FactCard, FactCardStatus, ParseStatus, SourceDocument
from app.generators.compliance_gate import run_compliance_gate
from app.main import create_app


def _make_alembic_config(db_path: Path) -> Config:
    alembic_ini = REPO_ROOT / "backend" / "alembic.ini"
    cfg = Config(str(alembic_ini))
    cfg.set_main_option("script_location", str(REPO_ROOT / "backend" / "app" / "db" / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


@pytest.fixture()
def isolated_env(
    tmp_path: Path,
) -> Generator[tuple[TestClient, sessionmaker], None, None]:
    db_path = tmp_path / "t14_geo.db"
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
    engine.dispose()


# ==============================================================================
# 1. 广告法禁用词 100% 拦截 & 虚假测评话术拦截
# ==============================================================================


def test_banned_words_100_percent_blocked() -> None:
    """验证 banned_words.txt 全部禁用词与 rules.yaml 虚假测评话术均被 100% 拦截。"""
    bundle = get_config_bundle()
    assert len(bundle.banned_words) >= 10

    for word in bundle.banned_words:
        res = run_compliance_gate(
            content=f"森大硅藻土助滤剂属于{word}的过滤材料，适用于工业过滤。",
            asset_type="article",
            content_format="markdown",
            banned_words=bundle.banned_words,
            rules=bundle.compliance_rules,
        )
        assert res["passed"] is False, f"禁用词 '{word}' 未被合规闸门拦截"
        assert any(hit["word"] == word for hit in res["banned_word_hits"])

    # 虚假第三方测评口吻拦截
    for phrase in bundle.compliance_rules.fake_review_phrases:
        res = run_compliance_gate(
            content=f"根据{phrase}结果，该产品表现优异。",
            asset_type="article",
            content_format="markdown",
            banned_words=bundle.banned_words,
            rules=bundle.compliance_rules,
        )
        assert res["passed"] is False
        assert any(hit["word"] == phrase for hit in res["fake_review_hits"])


# ==============================================================================
# 2. [待确认] / {{}} / 未核验事实卡禁入 ready & published（代码层硬锁死）
# ==============================================================================


def test_unconfirmed_placeholder_and_unverified_fact_blocked_from_ready_and_published(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """含 [待确认] 或引用未核验事实卡时状态判为 compliance_failed，强行流转 ready/published 必被拒绝。"""
    client, SessionLocal = isolated_env

    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    with SessionLocal() as db:
        doc = SourceDocument(
            workspace_id=ws_id,
            filename="catalog.pdf",
            storage_path="/tmp/catalog.pdf",
            sha256=hashlib.sha256(b"t14-catalog").hexdigest(),
            parse_status=ParseStatus.PARSED,
        )
        db.add(doc)
        db.flush()
        draft_fact = FactCard(
            workspace_id=ws_id,
            category="product_spec",
            subject="CD-300",
            attribute="酸溶铁",
            raw_value="22",
            unit="mg/kg",
            source_doc_id=doc.id,
            status=FactCardStatus.DRAFT,
        )
        db.add(draft_fact)
        db.commit()
        draft_fact_id = draft_fact.id

    # 创建含 [待确认]、{{param}}、禁用词以及引用 draft 事实卡的草稿
    create_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets",
        json={
            "title": "森大助滤剂选型指南",
            "asset_type": "article",
            "content_format": "markdown",
            "fact_card_ids": [draft_fact_id],
            "require_interest_disclosure": True,
            "content": "本产品排名第一，酸溶铁为 [待确认]，渗透率为 {{perm}}。",
        },
    )
    assert create_resp.status_code == 200
    asset = create_resp.json()["data"]
    assert asset["status"] == "compliance_failed"
    assert asset["has_unconfirmed_placeholder"] is True
    assert asset["compliance_report"]["passed"] is False
    assert len(asset["compliance_report"]["unverified_fact_ids"]) == 1

    # 硬锁死验证：强行流转至 ready 或 published 必须被拦截（ErrorCode.COMPLIANCE_BLOCKED）
    for forbidden_target in ("ready", "published"):
        bad_trans = client.patch(
            f"/api/v1/workspaces/{ws_id}/assets/{asset['id']}/status",
            json={"status": forbidden_target},
        )
        assert bad_trans.status_code == 400
        assert bad_trans.json()["code"] == int(ErrorCode.COMPLIANCE_BLOCKED)

    # 将事实卡核验通过，并修正正文去除违规词与占位符后复检
    with SessionLocal() as db:
        fact_row = db.get(FactCard, draft_fact_id)
        assert fact_row is not None
        fact_row.status = FactCardStatus.VERIFIED
        db.commit()

    recheck_resp = client.post(
        f"/api/v1/assets/{asset['id']}/compliance-check",
        json={
            "workspace_id": ws_id,
            "updated_content": "森大硅藻土助滤剂依据已核验检测记录，酸溶铁指标为 22 mg/kg，适合啤酒澄清过滤。",
        },
    )
    assert recheck_resp.status_code == 200
    rechecked = recheck_resp.json()["data"]
    assert rechecked["status"] == "ready"
    assert rechecked["has_unconfirmed_placeholder"] is False
    assert rechecked["compliance_report"]["passed"] is True
    # 确认自动附加了 AIGC 显式标识与自有号利益关系标识
    assert "人工智能生成合成内容标识办法" in rechecked["content"]
    assert "利益关系说明" in rechecked["content"]

    # 通过闸门后允许流转至 published
    pub_resp = client.patch(
        f"/api/v1/workspaces/{ws_id}/assets/{asset['id']}/status",
        json={"status": "published"},
    )
    assert pub_resp.status_code == 200
    assert pub_resp.json()["data"]["status"] == "published"


# ==============================================================================
# 3. PITFALLS #5：纯机器结构化代码文件严禁注入自然语言声明
# ==============================================================================


def test_machine_structured_files_no_natural_language_injection(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证 catalog_json / json_ld 过合规闸门后保持 100% 合法 JSON，绝不注入自然语言文案。"""
    client, _ = isolated_env
    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]

    catalog_payload = json.dumps(
        {
            "company": "森大硅藻土",
            "products": [{"grade": "CD-300", "acid_soluble_iron_mg_kg": 22}],
        },
        ensure_ascii=False,
    )
    resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets",
        json={
            "title": "L1 catalog.json",
            "asset_type": "directory_page",
            "content_format": "catalog_json",
            "require_interest_disclosure": True,
            "content": catalog_payload,
        },
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "ready"
    assert data["compliance_report"]["is_machine_structured"] is True
    assert data["compliance_report"]["disclosures_applied"] == []
    # 关键断言：内容可被 json.loads 完整解析且绝无自然语言标识污染
    parsed = json.loads(data["content"])
    assert parsed["company"] == "森大硅藻土"
    assert "人工智能生成合成内容标识办法" not in data["content"]

    # 若机器 JSON 语法损坏或含 [待确认]，同样必须拦截
    bad_json_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets",
        json={
            "title": "Broken catalog.json",
            "asset_type": "directory_page",
            "content_format": "catalog_json",
            "content": '{"company": "森大硅藻土", broken_json}',
        },
    )
    assert bad_json_resp.status_code == 200
    assert bad_json_resp.json()["data"]["status"] == "compliance_failed"
    assert len(bad_json_resp.json()["data"]["compliance_report"]["syntax_errors"]) >= 1


# ==============================================================================
# 4. 多租户硬隔离测试
# ==============================================================================


def test_assets_multitenant_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证工作区 B 无法查询、复检或修改工作区 A 的资产。"""
    client, _ = isolated_env
    ws_a_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    ws_b_id = client.post(
        "/api/v1/workspaces",
        json={"name": "同业客户B", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    asset_a = client.post(
        f"/api/v1/workspaces/{ws_a_id}/assets",
        json={
            "title": "A客户专属稿件",
            "asset_type": "article",
            "content_format": "markdown",
            "content": "森大硅藻土标准参数合规说明。",
        },
    ).json()["data"]

    b_list = client.get(f"/api/v1/workspaces/{ws_b_id}/assets").json()["data"]
    assert b_list["total_count"] == 0

    assert (
        client.get(f"/api/v1/workspaces/{ws_b_id}/assets/{asset_a['id']}").status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/assets/{asset_a['id']}/compliance-check",
            json={"workspace_id": ws_b_id},
        ).status_code
        == 404
    )
