"""T-06 核心测试：商机四象限纯函数（OQ-02）、同义聚类、脱敏挖掘、不可变题库冻结与租户隔离。"""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, update
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db import create_db_engine, get_db
from app.db.models import Question, QuestionSet
from app.main import create_app
from app.metrics.quadrant import (
    calculate_hhi,
    classify_question_quadrant,
    validate_question_set_design,
)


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
    db_path = tmp_path / "t06_geo.db"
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
# 1. 纯函数算法测试（HHI / 四象限 OQ-02 / 对照组比例与防偏倚校验）
# ==============================================================================


def test_hhi_and_quadrant_classification_oq02_boundaries() -> None:
    """验证 OQ-02 方案 A：区分「0 品牌真蓝海」与「10 强均分混战红海（HHI=0.10）」。"""
    thresholds = get_config_bundle().settings.quadrant.thresholds.model_dump()

    # 1. 空集合 HHI=0，且 10 强均分 HHI=0.10
    assert calculate_hhi({}) == 0.0
    ten_brands_counts = {f"brand_{i}": 10 for i in range(10)}
    assert abs(calculate_hhi(ten_brands_counts) - 0.10) < 1e-6

    # 2. 真蓝海：高需求 + 几乎无品牌提及（avg_brands=0.3 < 1.5）+ HHI=0 + 竞品低可见度
    assert (
        classify_question_quadrant(
            demand_score=0.85,
            self_visibility=0.0,
            competitor_visibility=0.10,
            hhi=0.0,
            avg_brands_mentioned=0.3,
            **thresholds,
        )
        == "blue_ocean"
    )

    # 3. 10 强混战红海（OQ-02 关键边界）：虽然 HHI=0.10 < 0.25，但 avg_brands=10.0 >= 1.5 -> 必须判 red_ocean
    assert (
        classify_question_quadrant(
            demand_score=0.85,
            self_visibility=0.0,
            competitor_visibility=0.80,
            hhi=0.10,
            avg_brands_mentioned=10.0,
            **thresholds,
        )
        == "red_ocean"
    )

    # 4. 同行偷家：高需求 + 我方低可见度 + 头部少数竞品高集中度占坑
    assert (
        classify_question_quadrant(
            demand_score=0.80,
            self_visibility=0.05,
            competitor_visibility=0.70,
            hhi=0.55,
            avg_brands_mentioned=1.8,
            **thresholds,
        )
        == "competitor_steal"
    )

    # 5. 放弃区：低需求
    assert (
        classify_question_quadrant(
            demand_score=0.30,
            self_visibility=0.0,
            competitor_visibility=0.0,
            hhi=0.0,
            avg_brands_mentioned=0.0,
            **thresholds,
        )
        == "drop"
    )


def test_question_set_design_validation_rules() -> None:
    """验证对照组 >= 30% 硬校验、品牌题禁入考核组与意图覆盖告警。"""
    # 1. 实验组 4 题、对照组 1 题（25% < 30%）应被拦截
    bad_ratio_items = [
        {"question_id": f"t{i}", "group": "treatment", "is_branded": False, "intent": "selection"}
        for i in range(4)
    ] + [
        {"question_id": "c1", "group": "control", "is_branded": False, "intent": "selection"}
    ]
    res_bad = validate_question_set_design(bad_ratio_items, control_ratio_min=0.30)
    assert res_bad["is_valid"] is False
    assert res_bad["required_control_min"] == 2
    assert any("对照组题数不足" in err for err in res_bad["errors"])

    # 2. 品牌题混入实验组应被拦截
    branded_items = [
        {"question_id": "t1", "group": "treatment", "is_branded": True, "intent": "supplier"},
        {"question_id": "c1", "group": "control", "is_branded": False, "intent": "supplier"},
    ]
    res_branded = validate_question_set_design(branded_items, control_ratio_min=0.30)
    assert res_branded["is_valid"] is False
    assert any("品牌词题目" in err for err in res_branded["errors"])

    # 3. 合法比例（实验组 3 + 对照组 1 = 33.3% >= 30%），但意图缺失时给出非阻断告警
    valid_with_warn = [
        {"question_id": "t1", "group": "treatment", "is_branded": False, "intent": "selection"},
        {"question_id": "t2", "group": "treatment", "is_branded": False, "intent": "troubleshooting"},
        {"question_id": "t3", "group": "treatment", "is_branded": False, "intent": "compliance"},
        {"question_id": "c1", "group": "control", "is_branded": False, "intent": "selection"},
        {"question_id": "e1", "group": "explore", "is_branded": True, "intent": "supplier"},
    ]
    res_ok = validate_question_set_design(valid_with_warn, control_ratio_min=0.30)
    assert res_ok["is_valid"] is True
    assert res_ok["errors"] == []
    assert len(res_ok["warnings"]) == 1
    assert "troubleshooting" in res_ok["warnings"][0]


# ==============================================================================
# 2. 端到端业务链路测试（脱敏挖掘 -> 同义聚类 -> 四象限 -> 冻结不可变 -> 多租户隔离）
# ==============================================================================


def test_question_mining_clustering_quadrants_freeze_and_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    client, SessionLocal = isolated_env

    # 1. 创建主工作区「森大硅藻土」并一键初始化标杆实体，再建第二个隔离工作区
    ws1 = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]
    ws1_id = ws1["id"]
    boot_resp = client.post(f"/api/v1/workspaces/{ws1_id}/entities/bootstrap-benchmark")
    assert boot_resp.status_code == 200

    ws2 = client.post(
        "/api/v1/workspaces",
        json={"name": "竞品测试工作区", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]
    ws2_id = ws2["id"]

    # 2. 先导入一条含明文 PII 的询盘（验证抽取链路）
    inq_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/inquiries/import",
        json={
            "rows": [
                {
                    "channel": "官网表单",
                    "occurred_at": "2026-11-20T10:00:00Z",
                    "text": "张经理 13812345678 咨询：啤酒过滤用哪种硅藻土助滤剂不会浑浊？",
                }
            ]
        },
    )
    assert inq_resp.status_code == 201

    # 3. 执行多源问题挖掘：询盘抽取 + 含明文电话人名的销售问卷（已物理根除模板拼词）
    mine_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions/mine",
        json={
            "include_inquiries": True,
            "sales_form_texts": [
                "联系人：王总，电话 13900001111，问：啤酒过滤用什么渗透率的硅藻土助滤剂不容易浑浊？",
                "森大硅藻土的食品级涉水批件和检测报告能提供吗？",
                "高温酸洗工况下，食品级硅藻土酸溶铁超标怎么控制？",
                "国内做食用油脱色过滤用硅藻土助滤剂靠谱厂家有哪些？",
                "2026年煅烧硅藻土一吨多少钱？",
                "制药发酵液澄清用助滤剂需要符合哪些药典和食品级标准？",
                "板框压滤机预涂硅藻土助滤剂怎么控制滤饼厚度和压差？",
            ],
            "mine_web_signals": False,
        },
    )
    assert mine_resp.status_code == 200
    mine_data = mine_resp.json()["data"]
    assert mine_data["created_count"] >= 7
    assert mine_data["masking_stats"]["phone"] >= 1
    assert mine_data["masking_stats"]["person"] >= 1
    assert all(item.get("source_evidence") for item in mine_data["items"])

    # 校验入库硬锁：无真实凭证的 SUGGEST / QA 与未绑定父级词 ID 的 LLM_EXPAND 必须被拦截
    bad_llm = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions",
        json={"text": "工业助滤剂选型指南怎么选？", "source_type": "llm_expand"},
    )
    assert bad_llm.status_code == 400
    bad_qa = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions",
        json={"text": "工业助滤剂哪家靠谱？", "source_type": "qa"},
    )
    assert bad_qa.status_code == 400

    # 校验数据库绝无明文手机号/人名残留，且「森大硅藻土」题目被自动标为 is_branded=True
    with SessionLocal() as db:
        all_ws1_qs = db.query(Question).filter(Question.workspace_id == ws1_id).all()
        joined = "\n".join(q.text for q in all_ws1_qs)
        assert "13900001111" not in joined
        assert "13812345678" not in joined
        assert "王总" not in joined
        assert "张经理" not in joined
        branded_qs = [q for q in all_ws1_qs if q.is_branded]
        assert len(branded_qs) == 1
        assert "森大硅藻土" in branded_qs[0].text

    # 4. 执行同义聚类：两条啤酒过滤浑浊/渗透率相近问法应被归入同一 cluster_id
    cluster_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions/cluster",
        json={"similarity_threshold": 0.45},
    )
    assert cluster_resp.status_code == 200
    cluster_data = cluster_resp.json()["data"]
    assert cluster_data["cluster_count"] >= 1
    assert cluster_data["clustered_questions"] >= 2

    # 5. 执行商机四象限分级：无真实 AI 回答时严禁拍脑袋编造，必须诚实标记待实测；提供真实覆盖指标时按纯函数精准分级
    quad_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions/classify-quadrants",
        json={"overrides": []},
    )
    assert quad_resp.status_code == 200
    quad_data = quad_resp.json()["data"]
    assert quad_data.get("untested_non_branded", 0) >= 1
    assert quad_data["counts_by_quadrant"].get("unclassified", 0) >= 1

    q_list = client.get(f"/api/v1/workspaces/{ws1_id}/questions?is_branded=false").json()["data"]
    quad_override_resp = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions/classify-quadrants",
        json={
            "overrides": [
                {
                    "question_id": q_list[0]["id"],
                    "demand_score": 0.85,
                    "self_visibility": 0.0,
                    "competitor_visibility": 0.1,
                    "hhi": 0.0,
                    "avg_brands_mentioned": 0.2,
                }
            ]
        },
    )
    assert quad_override_resp.status_code == 200
    assert quad_override_resp.json()["data"]["counts_by_quadrant"].get("blue_ocean", 0) >= 1

    # 6. 校验对照组 < 30% 时冻结失败，满足后成功冻结
    treatment_ids = [q["id"] for q in q_list[:4]]
    control_id = q_list[4]["id"]

    fail_freeze = client.post(
        f"/api/v1/workspaces/{ws1_id}/question-sets/freeze",
        json={
            "version_tag": "v1.0-bad",
            "items": [{"question_id": qid, "group": "treatment"} for qid in treatment_ids]
            + [{"question_id": control_id, "group": "control"}],
        },
    )
    assert fail_freeze.status_code == 400
    assert fail_freeze.json()["code"] == int(ErrorCode.VALIDATION_ERROR)

    # 满足比例（3 实验组 + 1 对照组 = 33.3% >= 30%）成功冻结
    ok_freeze = client.post(
        f"/api/v1/workspaces/{ws1_id}/question-sets/freeze",
        json={
            "version_tag": "v1.0-baseline",
            "items": [{"question_id": qid, "group": "treatment"} for qid in treatment_ids[:3]]
            + [{"question_id": control_id, "group": "control"}],
        },
    )
    assert ok_freeze.status_code == 201
    frozen_set = ok_freeze.json()["data"]
    assert frozen_set["is_frozen"] is True
    assert len(frozen_set["items_snapshot"]) == 4

    # 7. 验证冻结后双层不可变保护（REST 删除 + ORM 底层 UPDATE/DELETE 均被拦截）
    del_resp = client.delete(f"/api/v1/workspaces/{ws1_id}/question-sets/{frozen_set['id']}")
    assert del_resp.status_code == 400
    assert del_resp.json()["code"] == int(ErrorCode.IMMUTABLE_RECORD_VIOLATION)

    with SessionLocal() as db:
        with pytest.raises(AppError) as exc_info:
            db.execute(
                update(QuestionSet)
                .where(QuestionSet.id == frozen_set["id"])
                .values(version_tag="tampered")
            )
        assert exc_info.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
        db.rollback()

        with pytest.raises(AppError) as del_exc:
            db.execute(delete(QuestionSet).where(QuestionSet.id == frozen_set["id"]))
        assert del_exc.value.code == ErrorCode.IMMUTABLE_RECORD_VIOLATION
        db.rollback()

    # 8. 验证多租户硬隔离：ws2 无法看到或操作 ws1 的问题与题库
    ws2_questions = client.get(f"/api/v1/workspaces/{ws2_id}/questions").json()["data"]
    ws2_sets = client.get(f"/api/v1/workspaces/{ws2_id}/question-sets").json()["data"]
    assert ws2_questions == []
    assert ws2_sets == []

    cross_patch = client.patch(
        f"/api/v1/workspaces/{ws2_id}/questions/{treatment_ids[0]}",
        json={"quadrant": "drop"},
    )
    assert cross_patch.status_code == 404
