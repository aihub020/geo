"""T-15 核心测试：四类交付物 AutoGEO 编译、缺事实标 [待确认] 拦截、JSON-LD 合法性与多租户隔离。"""

from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT
from app.core.errors import ErrorCode
from app.db import create_db_engine, get_db
from app.db.models import (
    AuditDimension,
    BuyerRole,
    FactCard,
    FactCardStatus,
    Inquiry,
    OpportunityCard,
    OpportunityConfidence,
    ParseStatus,
    PresenceAudit,
    Question,
    QuestionIntent,
    QuestionSourceType,
    SourceDocument,
)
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
    db_path = tmp_path / "t15_geo.db"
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


def _seed_rich_workspace(SessionLocal: sessionmaker, workspace_id: str) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        doc = SourceDocument(
            workspace_id=workspace_id,
            filename="senda_manual.pdf",
            storage_path="/tmp/senda_manual.pdf",
            sha256=hashlib.sha256(f"manual-{workspace_id}".encode()).hexdigest(),
            parse_status=ParseStatus.PARSED,
        )
        db.add(doc)
        db.flush()

        db.add_all(
            [
                FactCard(
                    workspace_id=workspace_id,
                    category="product_spec",
                    subject="SD-300 助滤剂",
                    attribute="酸溶铁",
                    raw_value="22",
                    unit="mg/kg",
                    source_doc_id=doc.id,
                    source_page=3,
                    status=FactCardStatus.VERIFIED,
                ),
                FactCard(
                    workspace_id=workspace_id,
                    category="product_spec",
                    subject="SD-300 助滤剂",
                    attribute="渗透率",
                    raw_value="1.45",
                    unit="达西",
                    source_doc_id=doc.id,
                    source_page=4,
                    status=FactCardStatus.CLIENT_SIGNED,
                ),
            ]
        )

        db.add(
            PresenceAudit(
                workspace_id=workspace_id,
                dimension=AuditDimension.WEBSITE,
                target_url="https://senda.example.com",
                issues_json=[
                    {
                        "code": "WEB-NO-JSONLD",
                        "severity": "high",
                        "title": "缺少 Product JSON-LD",
                        "business_impact": "AI 难以直接提取参数表",
                        "recommendation": "嵌入结构化 JSON-LD",
                    }
                ],
                consistency_json={},
                score=68.0,
            )
        )
        db.add(
            Inquiry(
                workspace_id=workspace_id,
                channel="wechat",
                occurred_at=now,
                masked_text="客户咨询啤酒过滤用硅藻土助滤剂酸溶铁指标",
                extracted_questions=["啤酒过滤用硅藻土酸溶铁怎么控制？"],
                first_response_mins=45,
                followup_count=2,
                is_converted=True,
                source_ai="豆包",
            )
        )
        db.add(
            Question(
                workspace_id=workspace_id,
                text="精酿啤酒澄清应选多大渗透率的助熔煅烧硅藻土？",
                intent=QuestionIntent.SELECTION,
                buyer_role=BuyerRole.ENGINEER,
                condition="啤酒过滤",
                is_branded=False,
                source_type=QuestionSourceType.INQUIRY,
            )
        )
        db.add(
            OpportunityCard(
                workspace_id=workspace_id,
                title="蓝海方向：啤酒过滤 · 酸溶铁 · 助滤剂",
                summary="信号显示食品级低酸溶铁助滤剂需求持续提升，建议验证。",
                scores_json={"demand": 0.8},
                total_score=0.74,
                confidence=OpportunityConfidence.CREDIBLE,
                time_window="短期抢占窗口（3–6 个月）",
                recommended_actions=["补充小试数据"],
            )
        )
        db.commit()


def test_generate_all_four_asset_types_with_verified_facts_pass_compliance(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证 4 类交付物均可基于已核验事实卡离线编译并自动通过 T-14 合规闸门。"""
    client, SessionLocal = isolated_env

    # 1. 查询注册编译插件清单
    gen_meta_resp = client.get("/api/v1/assets/generators")
    assert gen_meta_resp.status_code == 200
    assert {g["asset_type"] for g in gen_meta_resp.json()["data"]} == {
        "article",
        "site_fix_pack",
        "marketing_plan",
        "process_sop",
    }

    ws_id = client.post(
        "/api/v1/workspaces",
        json={
            "name": "森大硅藻土",
            "industry_pack": "diatomite",
            "tier": "managed",
            "contact_hook": {
                "contact_name": "陈工",
                "phone": "13800001234",
                "website": "https://senda.example.com",
            },
        },
    ).json()["data"]["id"]
    _seed_rich_workspace(SessionLocal, ws_id)

    # 2. 编译 L2 稿件（常规联系钩子模式）
    art_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={
            "asset_type": "article",
            "topic_focus": "啤酒过滤",
            "require_interest_disclosure": False,
            "include_contact_hook": True,
        },
    )
    assert art_resp.status_code == 200
    art = art_resp.json()["data"]
    assert art["status"] == "ready"
    assert art["compliance_report"]["passed"] is True
    assert "SD-300 助滤剂" in art["content"]
    assert "22 mg/kg" in art["content"]
    assert "13800001234" in art["content"]
    assert "人工智能生成合成内容标识办法" in art["content"]

    # 自有号中立科普模式：强制附利益披露，且不注入商业联系钩子
    self_media_art = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={
            "asset_type": "article",
            "topic_focus": "啤酒过滤",
            "require_interest_disclosure": True,
            "include_contact_hook": True,
        },
    ).json()["data"]
    assert self_media_art["status"] == "ready"
    assert "利益关系说明" in self_media_art["content"]
    assert "13800001234" not in self_media_art["content"]

    # 3. 编译 L3 官网改造包（验证 AI 爬虫 robots.txt 与合法 JSON-LD）
    site_pack = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={"asset_type": "site_fix_pack"},
    ).json()["data"]
    assert site_pack["status"] == "ready"
    assert "Bytespider" in site_pack["content"]
    assert "Baiduspider" in site_pack["content"]
    assert "WEB-NO-JSONLD" in site_pack["content"]
    ld_match = re.search(
        r'<script type="application/ld\+json">\s*(.*?)\s*</script>',
        site_pack["content"],
        flags=re.DOTALL,
    )
    assert ld_match is not None
    ld_json = json.loads(ld_match.group(1))
    assert ld_json["@context"] == "https://schema.org"

    # 4. 编译《网络营销整体规划书》与《获客流程优化 SOP》
    plan_asset = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={"asset_type": "marketing_plan"},
    ).json()["data"]
    assert plan_asset["status"] == "ready"
    assert "蓝海方向：啤酒过滤" in plan_asset["content"]

    sop_asset = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={"asset_type": "process_sop"},
    ).json()["data"]
    assert sop_asset["status"] == "ready"
    assert "45.0 分钟" in sop_asset["content"]
    assert "您通过哪个搜索或 AI 工具" in sop_asset["content"]


def test_generate_article_without_verified_facts_marks_unconfirmed_and_blocks(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """无已核验事实卡时绝不编造参数，强制输出 [待确认] 并被 T-14 合规闸门拦截。"""
    client, _ = isolated_env
    ws_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={"asset_type": "article", "topic_focus": "锂电池隔膜涂覆"},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "compliance_failed"
    assert data["has_unconfirmed_placeholder"] is True
    assert "[待确认]" in data["content"]
    assert data["compliance_report"]["passed"] is False

    # 状态机硬锁死：禁止流转至 ready
    bad_status = client.patch(
        f"/api/v1/workspaces/{ws_id}/assets/{data['id']}/status",
        json={"status": "ready"},
    )
    assert bad_status.status_code == 400
    assert bad_status.json()["code"] == int(ErrorCode.COMPLIANCE_BLOCKED)


def test_generate_assets_multitenant_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证工作区 B 编译资产时绝不读取工作区 A 的已核验事实卡。"""
    client, SessionLocal = isolated_env
    ws_a_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    ws_b_id = client.post(
        "/api/v1/workspaces",
        json={"name": "同业客户B", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    _seed_rich_workspace(SessionLocal, ws_a_id)

    b_art = client.post(
        f"/api/v1/workspaces/{ws_b_id}/assets/generate",
        json={"asset_type": "article"},
    ).json()["data"]
    assert b_art["fact_card_ids"] == []
    assert "SD-300 助滤剂" not in b_art["content"]
    assert b_art["status"] == "compliance_failed"


def test_generate_platform_tailored_article(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """验证针对 DeepSeek、豆包、元宝、千问等不同 AI 平台生成差异化稿件。"""
    client, SessionLocal = isolated_env
    ws_resp = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    )
    ws_id = ws_resp.json()["data"]["id"]
    _seed_rich_workspace(SessionLocal, ws_id)

    # 1. 针对 DeepSeek 生成硬核技术参数推导矩阵
    deepseek_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={"asset_type": "article", "target_platform": "deepseek"},
    )
    assert deepseek_resp.status_code == 200
    deepseek_data = deepseek_resp.json()["data"]
    assert "DeepSeek（V3 / R1 深度思考）" in deepseek_data["content"]
    assert "硬核技术白皮书" in deepseek_data["content"]
    assert "机理解析" in deepseek_data["content"]

    # 2. 针对 豆包 生成场景痛点 FAQ
    doubao_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={"asset_type": "article", "target_platform": "doubao"},
    )
    assert doubao_resp.status_code == 200
    doubao_data = doubao_resp.json()["data"]
    assert "字节跳动 · 豆包" in doubao_data["content"]
    assert "采购避坑" in doubao_data["content"]
    assert "避坑建议" in doubao_data["content"]

    # 3. 针对 腾讯元宝 生成公众号实测长文
    yuanbao_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={"asset_type": "article", "target_platform": "yuanbao"},
    )
    assert yuanbao_resp.status_code == 200
    assert "腾讯元宝（混元）" in yuanbao_resp.json()["data"]["content"]

    # 4. 针对 阿里通义千问 生成源头工厂履约规格
    qianwen_resp = client.post(
        f"/api/v1/workspaces/{ws_id}/assets/generate",
        json={"asset_type": "article", "target_platform": "qianwen"},
    )
    assert qianwen_resp.status_code == 200
    assert "阿里通义千问" in qianwen_resp.json()["data"]["content"]
    assert "源头工厂生产实力" in qianwen_resp.json()["data"]["content"]
