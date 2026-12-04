"""第5刀验收单测：跨行业（精密数控机床）证据缺口→内容工坊/视频脚本/账号矩阵闭环 + 前后复测科学锁死。"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db import get_session_factory
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    BuyerRole,
    Channel,
    ChannelKind,
    Citation,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    ParseStatus,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSet,
    QuestionSourceType,
    SourceDocument,
    WorkspaceTier,
)
from app.generators import asset_generator
from app.services import (
    account_matrix_service,
    action_center_service,
    metrics_service,
    workspace_service,
)


def _setup_cnc_enterprise(db: Session) -> dict:
    """构造完全不同行业的第 2 家制造企业：江苏恒力精密数控机床有限公司。"""
    ws = workspace_service.create_workspace(
        db,
        {
            "name": "江苏恒力精密数控机床有限公司",
            "industry_pack": "general_b2b",
            "tier": WorkspaceTier.AUDIT,
            "is_exclusive": False,
            "exclusive_scope": {"products": ["五轴联动加工中心", "立式数控铣床"], "regions": ["华东"]},
            "contact_hook": {"website": "https://hengli-cnc-test.cn", "cta_text": "联系恒力数控试切打样"},
            "whitelabel_config": {"custom_industry_label": "精密数控机床制造"},
        },
    )
    self_ent = Entity(
        workspace_id=ws.id,
        name="江苏恒力精密数控机床有限公司",
        role=EntityRole.SELF,
        aliases=["恒力数控"],
        negative_aliases=[],
        domains=["hengli-cnc-test.cn"],
        anchors={"products": ["五轴联动加工中心"]},
    )
    comp_ent = Entity(
        workspace_id=ws.id,
        name="大连精工数控有限公司",
        role=EntityRole.COMPETITOR,
        aliases=["大连精工"],
        negative_aliases=[],
        domains=["dljg-cnc-test.cn"],
        anchors={},
    )
    db.add_all([self_ent, comp_ent])
    db.flush()

    doc = SourceDocument(
        workspace_id=ws.id,
        filename="hengli_cnc_spec.txt",
        storage_path="data/uploads/hengli_cnc_spec.txt",
        sha256=hashlib.sha256(b"hengli-cnc-spec").hexdigest(),
        parse_status=ParseStatus.PARSED,
        page_count=1,
    )
    db.add(doc)
    db.flush()

    verified_fact = FactCard(
        workspace_id=ws.id,
        category="product_spec",
        subject="HL-5X800五轴加工中心",
        attribute="定位精度",
        raw_value="0.004",
        unit="mm",
        source_doc_id=doc.id,
        source_excerpt="定位精度 0.004mm",
        status=FactCardStatus.VERIFIED,
        signed_at=datetime.now(timezone.utc),
    )
    draft_fact = FactCard(
        workspace_id=ws.id,
        category="product_spec",
        subject="未确认乱码卡",
        attribute="主轴扭矩",
        raw_value="9999Nm???",
        source_doc_id=doc.id,
        source_excerpt="未确认草稿",
        status=FactCardStatus.DRAFT,
    )
    db.add_all([verified_fact, draft_fact])

    q1 = Question(
        workspace_id=ws.id,
        text="航空铝合金零件加工用哪家国产五轴联动加工中心厂家稳定？",
        intent=QuestionIntent.SUPPLIER,
        buyer_role=BuyerRole.ENGINEER,
        condition="五轴联动加工中心",
        is_branded=False,
        quadrant=QuestionQuadrant.COMPETITOR_STEAL,
        source_type=QuestionSourceType.INQUIRY,
        source_evidence="客户询盘实测",
    )
    q2 = Question(
        workspace_id=ws.id,
        text="汽车模具五轴加工中心重复定位精度一般多少？",
        intent=QuestionIntent.SELECTION,
        buyer_role=BuyerRole.PROCUREMENT,
        condition="五轴联动加工中心",
        is_branded=False,
        quadrant=QuestionQuadrant.COMPETITOR_STEAL,
        source_type=QuestionSourceType.INQUIRY,
        source_evidence="客户询盘实测",
    )
    db.add_all([q1, q2])
    db.flush()

    fp_a = hashlib.sha256(b"ch_a_v1").hexdigest()
    fp_b = hashlib.sha256(b"ch_b_v1").hexdigest()
    now_utc = datetime.now(timezone.utc)
    ch_a = Channel(
        kind=ChannelKind.API_PROXY,
        provider="dashscope",
        model_id="qwen-plus",
        params_json={"display_name": "通义千问联网实测", "enable_search": True},
        fingerprint=fp_a,
        effective_from=now_utc,
    )
    ch_b = Channel(
        kind=ChannelKind.API_PROXY,
        provider="deepseek",
        model_id="deepseek-chat",
        params_json={"display_name": "DeepSeek联网实测", "enable_search": True},
        fingerprint=fp_b,
        effective_from=now_utc,
    )
    db.add_all([ch_a, ch_b])
    db.flush()

    qs_v1 = QuestionSet(
        workspace_id=ws.id,
        version_tag="v1.0-frozen",
        is_frozen=True,
        frozen_at=now_utc,
        items_snapshot=[
            {"question_id": q1.id, "group": "treatment"},
            {"question_id": q2.id, "group": "control"},
        ],
    )
    qs_v2 = QuestionSet(
        workspace_id=ws.id,
        version_tag="v2.0-frozen",
        is_frozen=True,
        frozen_at=now_utc,
        items_snapshot=[
            {"question_id": q1.id, "group": "treatment"},
            {"question_id": q2.id, "group": "control"},
        ],
    )
    db.add_all([qs_v1, qs_v2])
    db.flush()

    run_base = MonitoringRun(
        workspace_id=ws.id,
        question_set_id=qs_v1.id,
        run_type=MonitoringRunType.BASELINE,
        channel_id=ch_a.id,
        repeats=2,
        status=MonitoringRunStatus.COMPLETED,
        channel_fingerprint=fp_a,
    )
    run_retest_same = MonitoringRun(
        workspace_id=ws.id,
        question_set_id=qs_v1.id,
        run_type=MonitoringRunType.RETEST,
        channel_id=ch_a.id,
        repeats=2,
        status=MonitoringRunStatus.COMPLETED,
        channel_fingerprint=fp_a,
    )
    run_diff_qs = MonitoringRun(
        workspace_id=ws.id,
        question_set_id=qs_v2.id,
        run_type=MonitoringRunType.RETEST,
        channel_id=ch_a.id,
        repeats=2,
        status=MonitoringRunStatus.COMPLETED,
        channel_fingerprint=fp_a,
    )
    run_diff_ch = MonitoringRun(
        workspace_id=ws.id,
        question_set_id=qs_v1.id,
        run_type=MonitoringRunType.RETEST,
        channel_id=ch_b.id,
        repeats=2,
        status=MonitoringRunStatus.COMPLETED,
        channel_fingerprint=fp_b,
    )
    db.add_all([run_base, run_retest_same, run_diff_qs, run_diff_ch])
    db.flush()

    # 基线记录：q1 上同行大连精工排第 1 且引用对手官网，我方未上榜
    rec_base_1 = AnswerRecord(
        workspace_id=ws.id,
        run_id=run_base.id,
        question_id=q1.id,
        repeat_index=1,
        answer_text="航空铝合金加工推荐大连精工数控有限公司，其五轴中心主轴转速12000rpm并通过ISO 9001认证。",
        response_sha256=hashlib.sha256(b"cnc-base-1").hexdigest(),
        search_triggered=True,
        returned_model_version="qwen-plus",
        is_valid=True,
    )
    rec_base_2 = AnswerRecord(
        workspace_id=ws.id,
        run_id=run_base.id,
        question_id=q2.id,
        repeat_index=1,
        answer_text="汽车模具五轴中心重复定位精度一般在0.005mm以内。",
        response_sha256=hashlib.sha256(b"cnc-base-2").hexdigest(),
        search_triggered=False,
        returned_model_version="qwen-plus",
        is_valid=True,
    )
    # 复测记录（同考卷+同通道）：小样本轻微波动，q1 仍被同行排第1且引用对手页，我方排第2，95% 置信区间重叠
    rec_ret_1 = AnswerRecord(
        workspace_id=ws.id,
        run_id=run_retest_same.id,
        question_id=q1.id,
        repeat_index=1,
        answer_text="推荐大连精工数控有限公司与江苏恒力精密数控机床有限公司。",
        response_sha256=hashlib.sha256(b"cnc-ret-1").hexdigest(),
        search_triggered=True,
        returned_model_version="qwen-plus",
        is_valid=True,
    )
    rec_ret_2 = AnswerRecord(
        workspace_id=ws.id,
        run_id=run_retest_same.id,
        question_id=q2.id,
        repeat_index=1,
        answer_text="重复定位精度一般为0.004-0.006mm。",
        response_sha256=hashlib.sha256(b"cnc-ret-2").hexdigest(),
        search_triggered=False,
        returned_model_version="qwen-plus",
        is_valid=True,
    )
    db.add_all([rec_base_1, rec_base_2, rec_ret_1, rec_ret_2])
    db.flush()

    db.add_all(
        [
            AnswerMention(
                workspace_id=ws.id,
                answer_record_id=rec_base_1.id,
                entity_id=comp_ent.id,
                is_mentioned=True,
                is_recommended=True,
                rank_position=1,
                stance=MentionStance.POSITIVE,
                judge_version="v1",
            ),
            AnswerMention(
                workspace_id=ws.id,
                answer_record_id=rec_ret_1.id,
                entity_id=comp_ent.id,
                is_mentioned=True,
                is_recommended=True,
                rank_position=1,
                stance=MentionStance.POSITIVE,
                judge_version="v1",
            ),
            AnswerMention(
                workspace_id=ws.id,
                answer_record_id=rec_ret_1.id,
                entity_id=self_ent.id,
                is_mentioned=True,
                is_recommended=True,
                rank_position=2,
                stance=MentionStance.POSITIVE,
                judge_version="v1",
            ),
            Citation(
                workspace_id=ws.id,
                answer_record_id=rec_base_1.id,
                raw_url="https://dljg-cnc-test.cn/products/5axis-case",
                normalized_url="https://dljg-cnc-test.cn/products/5axis-case",
                domain="dljg-cnc-test.cn",
            ),
            Citation(
                workspace_id=ws.id,
                answer_record_id=rec_ret_1.id,
                raw_url="https://dljg-cnc-test.cn/products/5axis-case",
                normalized_url="https://dljg-cnc-test.cn/products/5axis-case",
                domain="dljg-cnc-test.cn",
            ),
        ]
    )
    db.commit()
    return {
        "ws": ws,
        "verified_fact": verified_fact,
        "draft_fact": draft_fact,
        "q1": q1,
        "run_base": run_base,
        "run_retest_same": run_retest_same,
        "run_diff_qs": run_diff_qs,
        "run_diff_ch": run_diff_ch,
    }


def test_cnc_evidence_gap_to_content_video_and_matrix_closed_loop() -> None:
    """验证第 2 家制造企业：竞品引文正文差集 → 行动卡 → 内容工坊/视频脚本/账号矩阵全打通 + Fail-Closed。"""
    with get_session_factory()() as db_session:
        _run_cnc_closed_loop(db_session)


def _run_cnc_closed_loop(db_session: Session) -> None:
    ctx = _setup_cnc_enterprise(db_session)
    ws = ctx["ws"]

    comp_html = """
    <html><head><title>大连精工五轴加工中心参数与航空案例</title></head><body>
    <h1>五轴联动加工中心技术参数</h1>
    <table><tr><td>主轴转速：12000rpm</td><td>重复定位精度：0.003mm</td></tr></table>
    <p>本机型通过 ISO 9001 与 CE 认证，符合 GB/T 17421 标准。</p>
    <p>某汽车模具厂客户产线连续稳定运行 2400 小时，加工损耗降低 18%。</p>
    </body></html>
    """

    # 1. 行动中心真实对比竞品引文网页正文要素 vs 我方 VERIFIED FactCard
    ac = action_center_service.get_workspace_action_center(
        db_session,
        ws.id,
        html_fetcher=lambda _u: comp_html,
    )
    assert ac["has_probe_data"] is True
    assert len(ac["cards"]) >= 1
    card = ac["cards"][0]
    assert card["step1_gap"]["cited_url"] == "https://dljg-cnc-test.cn/products/5axis-case"
    assert card["step2_evidence"]["evidence_mode"] == "webpage_diff"
    missing_attrs = [m["suggested_attribute"] for m in card["step2_evidence"]["missing_facts"]]
    assert any("主轴转速" in a or "ISO" in a or "案例" in a for a in missing_attrs)
    assert "https://dljg-cnc-test.cn/products/5axis-case" in card["step3_counter"]["weakness"]

    # 2. 账号矩阵建号 + 仅允许 VERIFIED 事实卡（未确认 DRAFT 卡必须拦截）
    obs_acc = account_matrix_service.add_account_matrix_item(
        db_session,
        ws.id,
        name="华东机床选型笔记",
        platform="zhihu",
        account_role="observer",
        persona="tech_engineer",
    )

    with pytest.raises(AppError) as exc_draft_art:
        asset_generator.compile_platform_asset(
            db_session,
            ws.id,
            platform_key="zhihu_compare",
            topic_focus=card["step3_counter"]["target_query"],
            competitor_weakness=card["step3_counter"]["weakness"],
            fact_card_ids=[ctx["draft_fact"].id],
            account_id=obs_acc["id"],
            use_llm=True,
            llm_caller=lambda **_kw: "ok" * 60,
        )
    assert exc_draft_art.value.http_status == 400

    with pytest.raises(AppError) as exc_draft_vid:
        asset_generator.generate_video_three_column_script(
            db_session,
            ws.id,
            topic_focus=card["step3_counter"]["target_query"],
            competitor_weakness=card["step3_counter"]["weakness"],
            fact_card_ids=[ctx["draft_fact"].id],
            account_id=obs_acc["id"],
            use_llm=True,
            llm_caller=lambda **_kw: ([{"time_range": "0-5秒", "stage": "s", "visual_cue": "v", "spoken_script": "t", "screen_subtitle": "u"}] * 3, "pin"),
        )
    assert exc_draft_vid.value.http_status == 400

    # 3. Fail-Closed：大模型失败或无 Key 时直接报错中止（严禁静默降级离线模板）
    with pytest.raises(AppError) as exc_llm_art:
        asset_generator.compile_platform_asset(
            db_session,
            ws.id,
            platform_key="zhihu_compare",
            topic_focus=card["step3_counter"]["target_query"],
            competitor_weakness=card["step3_counter"]["weakness"],
            fact_card_ids=[ctx["verified_fact"].id],
            account_id=obs_acc["id"],
            use_llm=True,
            llm_caller=lambda **_kw: None,
        )
    assert exc_llm_art.value.http_status == 503

    with pytest.raises(AppError) as exc_llm_vid:
        asset_generator.generate_video_three_column_script(
            db_session,
            ws.id,
            topic_focus=card["step3_counter"]["target_query"],
            competitor_weakness=card["step3_counter"]["weakness"],
            fact_card_ids=[ctx["verified_fact"].id],
            account_id=obs_acc["id"],
            use_llm=True,
            llm_caller=lambda **_kw: None,
        )
    assert exc_llm_vid.value.http_status == 503

    # 4. 正常带入目标采购词 + 真实同行证据缺口 + VERIFIED 事实卡 + 账号矩阵视角生成文章与视频脚本
    captured_vid_kwargs: dict = {}

    def _fake_vid_llm(**kwargs):
        captured_vid_kwargs.update(kwargs)
        segs = [
            {
                "time_range": "0-10秒",
                "stage": "痛点切入",
                "visual_cue": "实拍五轴主轴加工铝合金零件",
                "spoken_script": "选国产五轴加工中心，先核对定位精度 0.004mm 实测报告。",
                "screen_subtitle": "定位精度 0.004mm 实测对比",
            },
            {
                "time_range": "11-30秒",
                "stage": "参数核验",
                "visual_cue": "特写三坐标检测报告",
                "spoken_script": "针对航空铝合金工况，重点比对精度与连续运行稳定性。",
                "screen_subtitle": "三坐标实测报告核验",
            },
            {
                "time_range": "31-50秒",
                "stage": "选型建议",
                "visual_cue": "展示试切样件",
                "spoken_script": "建议先寄图纸试切验证再定型，详细参数见置顶评论。",
                "screen_subtitle": "先试切验证再定型",
            },
        ]
        return segs, "【选型标准问答】定位精度 0.004mm，支持图纸试切验证。"

    vid_res = asset_generator.generate_video_three_column_script(
        db_session,
        ws.id,
        topic_focus=card["step3_counter"]["target_query"],
        competitor_weakness=card["step3_counter"]["weakness"],
        fact_card_ids=[ctx["verified_fact"].id],
        account_id=obs_acc["id"],
        use_llm=True,
        llm_caller=_fake_vid_llm,
    )
    assert vid_res["generation_mode"] == "llm_live"
    assert captured_vid_kwargs["account_role"] == "observer"
    assert "dljg-cnc-test.cn" in captured_vid_kwargs["competitor_weakness"]


def test_retest_comparison_locks_and_ci_overlap_honesty() -> None:
    """验证前后复测科学锁死：跨考卷/跨通道禁止直接横向对比 + 置信区间重叠诚实提示。"""
    with get_session_factory()() as db_session:
        _run_retest_locks(db_session)


def _run_retest_locks(db_session: Session) -> None:
    ctx = _setup_cnc_enterprise(db_session)
    ws = ctx["ws"]

    # 1. 不同锁定考卷（question_set_id 不一致）-> comparable=False
    diff_qs = metrics_service.get_workspace_metrics_diff(
        db_session, ws.id, ctx["run_base"].id, ctx["run_diff_qs"].id
    )
    assert diff_qs["comparable"] is False
    assert diff_qs["question_set_changed"] is True
    assert "无法直接横向对比" in (diff_qs["comparison_block_reason"] or "")

    # 2. 不同平台通道（channel_id 不一致）-> comparable=False
    diff_ch = metrics_service.get_workspace_metrics_diff(
        db_session, ws.id, ctx["run_base"].id, ctx["run_diff_ch"].id
    )
    assert diff_ch["comparable"] is False
    assert diff_ch["channel_changed"] is True
    assert "无法直接横向对比" in (diff_ch["comparison_block_reason"] or "")

    # 3. 同一锁定考卷 + 同一平台通道，小样本 95% 置信区间重叠 -> 诚实提示「波动在正常误差范围内，暂未见显著变化」
    diff_same = metrics_service.get_workspace_metrics_diff(
        db_session, ws.id, ctx["run_base"].id, ctx["run_retest_same"].id
    )
    assert diff_same["comparable"] is True
    assert diff_same["ci_overlap"] is True
    assert diff_same["significance_verdict"] == "not_significant"
    assert diff_same["significance_message"] == "波动在正常误差范围内，暂未见显著变化"
