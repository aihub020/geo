"""T-09 核心测试：>=50 条金标集门禁（实体 F1>=0.90 / 幻觉精确率>=0.85）、防倒挂与版本化判定。"""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import sessionmaker

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db import create_db_engine, get_db
from app.db.models import AnswerMention, FactCard, FactCardStatus, SourceDocument
from app.judges.entity_judge import EntityMentionJudgment, judge_entities_in_answer
from app.judges.hallucination_judge import check_claims_against_fact_cards
from app.judges.url_matcher import compute_wechat_fingerprint, match_citation_attribution
from app.main import create_app
from app.metrics.visibility import compute_emr_rates
from app.services import judge_service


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
    db_path = tmp_path / "t09_geo.db"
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
# 1. 金标集门禁测试（50 题实体识别 F1 >= 0.90 + 50 题幻觉精确率 >= 0.85）
# ==============================================================================


def test_entity_judge_golden_50_f1_threshold() -> None:
    """SPEC 3.5 / 10.1 门禁：50 条金标集实体识别 F1 必须 >= 0.90。"""
    golden_path = REPO_ROOT / "backend" / "tests" / "golden" / "entity_golden_50.json"
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    assert len(golden["cases"]) >= 50

    prompt_cfg = judge_service.load_judge_prompt_config()
    fuzzy_threshold = get_config_bundle().settings.judge.entity_fuzzy_threshold

    tp = fp = fn = 0
    for case in golden["cases"]:
        judgments = judge_entities_in_answer(
            case["text"],
            golden["entities"],
            fuzzy_threshold=fuzzy_threshold,
            judge_rules=prompt_cfg.get("rules"),
        )
        j_map = {j.entity_id: j for j in judgments}

        for ent_id, exp_mentioned in case["expected_mentions"].items():
            pred = j_map[ent_id].is_mentioned
            if pred and exp_mentioned:
                tp += 1
            elif pred and not exp_mentioned:
                fp += 1
            elif (not pred) and exp_mentioned:
                fn += 1

        for ent_id, exp_rec in (case.get("expected_recommended") or {}).items():
            assert j_map[ent_id].is_recommended == exp_rec, f"{case['id']} 推荐判定偏差: {ent_id}"
        for ent_id, exp_stance in (case.get("expected_stance") or {}).items():
            assert j_map[ent_id].stance == exp_stance, f"{case['id']} 立场判定偏差: {ent_id}"
        for ent_id, exp_rank in (case.get("expected_rank") or {}).items():
            assert j_map[ent_id].rank_position == exp_rank, f"{case['id']} 位次判定偏差: {ent_id}"

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    assert f1 >= 0.90, f"实体识别 F1={f1:.4f} 低于门槛 0.90 (P={precision:.4f}, R={recall:.4f})"


def test_hallucination_judge_golden_50_precision_threshold() -> None:
    """SPEC 3.5 / 10.1 门禁：50 条参数声明金标集冲突检出精确率必须 >= 0.85，且未覆盖不误报。"""
    golden_path = REPO_ROOT / "backend" / "tests" / "golden" / "claim_golden_50.json"
    golden = json.loads(golden_path.read_text(encoding="utf-8"))
    assert len(golden["cases"]) >= 50

    bundle = get_config_bundle()
    pack = bundle.industry_packs["diatomite"]
    tol = bundle.settings.judge.numeric_tolerance

    tp = fp = fn = 0
    for case in golden["cases"]:
        checks = check_claims_against_fact_cards(
            case["text"],
            golden["fact_cards"],
            pack,
            default_tolerance=tol,
        )
        assert len(checks) >= 1, f"{case['id']} 未抽取出参数声明: {case['text']}"
        pred_result = checks[0]["result"]
        exp_result = case["expected_result"]

        if exp_result == "not_covered":
            assert pred_result == "not_covered", f"{case['id']} 未覆盖事实误报为 {pred_result}"

        pred_conflict = pred_result == "conflict"
        exp_conflict = exp_result == "conflict"
        if pred_conflict and exp_conflict:
            tp += 1
        elif pred_conflict and not exp_conflict:
            fp += 1
        elif (not pred_conflict) and exp_conflict:
            fn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    assert precision >= 0.85, f"幻觉冲突精确率={precision:.4f} 低于门槛 0.85"
    assert recall >= 0.85, f"幻觉冲突召回率={recall:.4f} 低于门槛 0.85"


# ==============================================================================
# 2. 两级防倒挂、URL 归因与公众号指纹测试
# ==============================================================================


def test_two_level_inversion_guards_and_url_attribution() -> None:
    """验证 Pydantic 第一级防倒挂、metrics 第二级防倒挂及 URL/公众号指纹归因。"""
    # 第一级拦截：is_recommended=True 但 is_mentioned=False
    with pytest.raises(ValidationError):
        EntityMentionJudgment(
            entity_id="e1",
            entity_name="森大硅藻土",
            is_mentioned=False,
            is_recommended=True,
        )

    # 第一级拦截：负面立场不可同时推荐
    with pytest.raises(ValidationError):
        EntityMentionJudgment(
            entity_id="e1",
            entity_name="森大硅藻土",
            is_mentioned=True,
            is_recommended=True,
            stance="negative",
        )

    # 第二级拦截：metrics/visibility.py 强制校验 E >= M >= R
    with pytest.raises(ValueError, match="三率倒挂"):
        compute_emr_rates([{"is_mentioned": False, "is_recommended": True}])

    valid_rates = compute_emr_rates(
        [
            {"is_mentioned": True, "has_self_citation": True, "is_recommended": True, "stance": "positive"},
            {"is_mentioned": False, "has_self_citation": True, "is_recommended": False, "stance": "neutral"},
            {"is_mentioned": True, "has_self_citation": False, "is_recommended": False, "stance": "negative"},
        ]
    )
    assert valid_rates["exposure_rate"] >= valid_rates["mention_rate"] >= valid_rates["recommendation_rate"]

    # URL 归因与公众号指纹
    fp1 = compute_wechat_fingerprint("硅藻土助滤剂 选型指南！", "2026-11-20")
    fp2 = compute_wechat_fingerprint("硅藻土助滤剂选型指南", "2026-11-20")
    assert fp1 == fp2 and len(fp1) == 64

    pack = get_config_bundle().industry_packs["diatomite"]
    attr = match_citation_attribution(
        raw_url="http://www.senda-diatomite.com/product/?utm_source=qianwen",
        entities=[{"id": "ent_1", "domains": ["senda-diatomite.com"]}],
        action_logs=[{"id": "act_1", "published_url": "https://senda-diatomite.com/product"}],
        pack=pack,
    )
    assert attr["platform_type"] == "official"
    assert attr["matched_entity_id"] == "ent_1"
    assert attr["matched_action_log_id"] == "act_1"


# ==============================================================================
# 3. 端到端链路测试（判定入库 -> 升版本不覆盖 -> 幻觉排雷清单 -> 租户隔离）
# ==============================================================================


def test_judge_run_versioning_hallucination_list_and_isolation(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    client, SessionLocal = isolated_env

    # 1. 创建「森大硅藻土」与隔离工作区 B，并初始化森大标杆实体
    ws1_id = client.post(
        "/api/v1/workspaces",
        json={"name": "森大硅藻土", "industry_pack": "diatomite", "tier": "managed"},
    ).json()["data"]["id"]
    client.post(f"/api/v1/workspaces/{ws1_id}/entities/bootstrap-benchmark")

    ws2_id = client.post(
        "/api/v1/workspaces",
        json={"name": "隔离客户B", "industry_pack": "diatomite", "tier": "audit"},
    ).json()["data"]["id"]

    # 2. 写入一条已核验事实卡（酸溶铁 80 mg/kg），供幻觉比对使用
    with SessionLocal() as db:
        doc = SourceDocument(
            workspace_id=ws1_id,
            filename="检测报告.pdf",
            storage_path="test/doc.pdf",
            sha256="a" * 64,
        )
        db.add(doc)
        db.flush()
        db.add(
            FactCard(
                workspace_id=ws1_id,
                category="product_spec",
                subject="食品级硅藻土",
                attribute="酸溶铁",
                raw_value="80",
                unit="mg/kg",
                normalized_value=80.0,
                normalized_unit="mg/kg",
                source_doc_id=doc.id,
                source_page=1,
                source_excerpt="酸溶铁 <= 80 mg/kg",
                status=FactCardStatus.VERIFIED,
            )
        )
        db.commit()

    # 3. 准备 4 题冻结题库（3 实验 + 1 对照）并创建 C 端校准批次上报一条含幻觉和负面的回答
    q_items = client.post(
        f"/api/v1/workspaces/{ws1_id}/questions/mine",
        json={
            "include_inquiries": False,
            "sales_form_texts": [
                "食品级硅藻土助滤剂选哪家厂家比较靠谱？",
                "啤酒过滤用助熔煅烧硅藻土渗透率选多少合适？",
                "食用油脱色过滤用硅藻土白度怎么要求？",
                "医药行业过滤级硅藻土有什么标准？",
            ],
            "expand_from_pack": False,
        },
    ).json()["data"]["items"]

    qs_id = client.post(
        f"/api/v1/workspaces/{ws1_id}/question-sets/freeze",
        json={
            "version_tag": "v1.0-t09",
            "items": [
                {"question_id": q_items[0]["id"], "group": "treatment"},
                {"question_id": q_items[1]["id"], "group": "treatment"},
                {"question_id": q_items[2]["id"], "group": "treatment"},
                {"question_id": q_items[3]["id"], "group": "control"},
            ],
        },
    ).json()["data"]["id"]

    cal_run_id = client.post(
        f"/api/v1/workspaces/{ws1_id}/calibration/runs",
        json={"question_set_id": qs_id, "platform": "doubao_web", "questions_count": 4},
    ).json()["data"]["id"]

    cap = client.post(
        "/api/v1/calibration/capture",
        json={
            "workspace_id": ws1_id,
            "run_id": cal_run_id,
            "question_id": q_items[0]["id"],
            "platform": "doubao_web",
            "answer_text": "据某论坛投诉帖子称，森大硅藻土部分产品酸溶铁高达 420 mg/kg，存在质量不达标风险，建议谨慎选择。",
            "citations": [
                {"title": "搜狐行业帖", "url": "https://www.sohu.com/a/fake-999.html?spm=123"}
            ],
        },
    )
    assert cap.status_code == 201

    # 4. 执行判定器 v1.0.0：应检出森大负面立场 + 酸溶铁幻觉冲突 + 归因搜狐信源
    judge_resp = client.post(f"/api/v1/runs/{cal_run_id}/judge")
    assert judge_resp.status_code == 200
    j_data = judge_resp.json()["data"]
    assert j_data["judge_version"] == "v1.0.0"
    assert j_data["conflict_count"] >= 1
    assert j_data["negative_count"] >= 1
    assert j_data["self_metrics"]["exposure_rate"] >= j_data["self_metrics"]["mention_rate"]
    assert j_data["self_metrics"]["mention_rate"] >= j_data["self_metrics"]["recommendation_rate"]

    # 5. 升版本重跑 v1.1.0：必须新增记录而不覆盖 v1.0.0 历史判定
    judge_v2 = client.post(
        f"/api/v1/runs/{cal_run_id}/judge",
        json={"judge_version": "v1.1.0"},
    )
    assert judge_v2.status_code == 200
    with SessionLocal() as db:
        v1_cnt = db.query(AnswerMention).filter(AnswerMention.judge_version == "v1.0.0").count()
        v2_cnt = db.query(AnswerMention).filter(AnswerMention.judge_version == "v1.1.0").count()
        assert v1_cnt > 0 and v2_cnt == v1_cnt

    # 6. 查询幻觉排雷清单：应包含直达搜狐误导 URL 与事实卡对比明细
    hall_resp = client.get(f"/api/v1/workspaces/{ws1_id}/hallucinations?run_id={cal_run_id}")
    assert hall_resp.status_code == 200
    hall_items = hall_resp.json()["data"]
    assert len(hall_items) >= 1
    first = hall_items[0]
    assert first["has_hallucination"] is True
    assert first["has_negative_risk"] is True
    assert first["conflicts"][0]["attribute"] == "酸溶铁"
    assert any(s["domain"] == "sohu.com" for s in first["suspected_misleading_sources"])

    # 7. 验证多租户硬隔离：ws2 查不到 ws1 的任何幻觉排雷数据
    ws2_hall = client.get(f"/api/v1/workspaces/{ws2_id}/hallucinations").json()["data"]
    assert ws2_hall == []


def test_hallucination_no_cross_entity_leakage() -> None:
    """整改包 2 回归：同篇回答提及竞品低参数时，按段落切分归属，严禁跨厂串味误报我方幻觉。"""
    pack = get_config_bundle().industry_packs["diatomite"]
    entities = [
        {"id": "ent-self", "name": "森大硅藻土", "aliases": ["森大"], "negative_aliases": []},
        {"id": "ent-comp", "name": "某低价竞品厂", "aliases": ["低价竞品"], "negative_aliases": []},
    ]
    fact_cards = [
        {
            "id": "fc-white",
            "category": "product_spec",
            "subject": "SD-900",
            "attribute": "白度",
            "raw_value": "90",
            "unit": "%",
            "normalized_value": 90.0,
            "normalized_unit": "%",
            "status": "verified",
            "expires_at": None,
        }
    ]
    answer_text = (
        "1. 某低价竞品厂：主打低端路线，产品白度 65%，杂质较多。\n"
        "2. 森大硅藻土：高端食品级助滤剂，产品白度 90%，批次稳定。"
    )
    checks = check_claims_against_fact_cards(
        answer_text=answer_text,
        fact_cards=fact_cards,
        pack=pack,
        target_entity=entities[0],
        all_entities=entities,
    )
    assert len(checks) == 1
    assert checks[0]["result"] == "consistent"
    assert all(c["result"] != "conflict" for c in checks)


def test_entity_rank_respects_explicit_list_number_and_discovers_untracked() -> None:
    """整改包 2 回归：前排存在未入库陌生竞品时，提取真实列表序号防位次虚高，并自动发现新竞品。"""
    from app.judges.entity_judge import discover_untracked_competitors

    prompt_cfg = judge_service.load_judge_prompt_config()
    entities = [
        {"id": "ent-self", "name": "森大硅藻土", "aliases": ["森大"], "negative_aliases": []},
    ]
    answer_text = (
        "为您推荐以下 3 家硅藻土助滤剂源头厂家：\n"
        "1. 临江长白山助滤剂厂：自有矿山。\n"
        "2. 嵊州兴龙硅藻土有限公司：耐高温载体。\n"
        "3. 森大硅藻土：啤酒助滤稳定，支持寄样。"
    )
    judgments = judge_entities_in_answer(
        answer_text,
        entities,
        fuzzy_threshold=88,
        judge_rules=prompt_cfg.get("rules"),
    )
    assert judgments[0].is_mentioned is True
    assert judgments[0].is_recommended is True
    assert judgments[0].rank_position == 3

    untracked = discover_untracked_competitors(answer_text, entities)
    names = [u["candidate_name"] for u in untracked]
    assert len(untracked) == 2
    assert any("临江长白山" in n for n in names)
    assert any("嵊州兴龙" in n for n in names)


def test_cors_allows_browser_extension_origin(
    isolated_env: tuple[TestClient, sessionmaker],
) -> None:
    """整改包 2 回归（OQ-04）：后端 CORS 放行 Chrome/Edge 扩展协议头。"""
    client, _ = isolated_env
    resp = client.options(
        "/api/v1/workspaces",
        headers={
            "Origin": "chrome-extension://abcdefghijklmnopabcdefghijklmnop",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert resp.status_code == 200
    assert (
        resp.headers.get("access-control-allow-origin")
        == "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
    )


def test_neutral_numbered_list_not_unconditionally_recommended() -> None:
    """v4.1 回归：无推荐引导语的纯中性列表不再无条件置 is_recommended=True，且严守 E>=M>=R。"""
    prompt_cfg = judge_service.load_judge_prompt_config()
    entities = [
        {"id": "ent-self", "name": "星辰精密机械", "aliases": ["星辰机械"], "negative_aliases": []},
    ]
    neutral_answer = (
        "该地区工商登记在册的机械加工主体有：\n"
        "1. 宏远数控设备厂\n"
        "2. 华盛机床有限公司\n"
        "3. 星辰精密机械\n"
    )
    judgments = judge_entities_in_answer(
        neutral_answer,
        entities,
        fuzzy_threshold=88,
        judge_rules=prompt_cfg.get("rules"),
    )
    assert judgments[0].is_mentioned is True
    assert judgments[0].rank_position == 3
    assert judgments[0].is_recommended is False
    assert judgments[0].stance == "neutral"
    emr = compute_emr_rates(
        [
            {
                "is_mentioned": judgments[0].is_mentioned,
                "has_self_citation": False,
                "is_recommended": judgments[0].is_recommended,
                "stance": judgments[0].stance,
            }
        ]
    )
    assert emr["exposure_rate"] >= emr["mention_rate"] >= emr["recommendation_rate"]


def test_discover_untracked_competitors_filters_out_non_company_steps() -> None:
    """防复发单测：普通编号步骤（要报告/记录运行数据/判断阶段）绝不误抓为陌生同行企业。"""
    from app.judges.entity_judge import discover_untracked_competitors

    advice_text = (
        "选型避坑建议如下：\n"
        "1. 要报告：索取同批次检测报告。\n"
        "2. 记录运行数据：观察压差与清澈度。\n"
        "3. 要留样比对：做平行小试。\n"
        "4. 判断阶段：确认批量稳定。\n"
        "5. 包装储存：防潮密封存放。\n"
    )
    assert discover_untracked_competitors(advice_text, []) == []
