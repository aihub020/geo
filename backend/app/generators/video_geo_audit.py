"""短视频内容 5 维 GEO 诊断与老视频不用重拍 3 步急救包。"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.db.models import FactCard, Question
from app.generators.asset_contract_qa import select_relevant_facts_and_boundaries
from app.generators.asset_plugins import _VERIFIED_STATUSES
from app.services import workspace_service

_VISUAL_PROOF_KEYWORDS = ("铭牌", "检测报告", "质检单", "车间", "产线", "实拍", "特写", "证书", "出厂单", "实验室", "仪器")
_PRICE_MOQ_KEYWORDS = ("价格", "报价", "元", "起订", "交期", "发货", "天", "吨", "件", "区间")


def _extract_commercial_boundary(facts: list[FactCard]) -> dict[str, str]:
    price_val = "按规格与批量阶梯报价（支持提供目标工况快速核算区间）"
    lead_val = "常规现货 3–7 天发货，定制规格按排产确认"
    moq_val = "支持先寄样小试，小批试产灵活起订"
    for f in facts:
        attr_low = f"{f.subject} {f.attribute}".lower()
        val = f"{f.raw_value} {f.unit or ''}".strip()
        if any(k in attr_low for k in ("价格", "单价", "报价", "费用")):
            price_val = val
        elif any(k in attr_low for k in ("交期", "货期", "发货", "周期")):
            lead_val = val
        elif any(k in attr_low for k in ("起订", "moq", "最小批量")):
            moq_val = val
    return {"price_range": price_val, "lead_time": lead_val, "moq": moq_val}


def diagnose_short_video_geo(
    db: Session,
    workspace_id: str,
    *,
    video_url: str = "",
    title: str = "",
    description: str = "",
    transcript: str = "",
    pinned_comment: str = "",
    visual_notes: str = "",
) -> dict[str, Any]:
    """短视频内容 5 维 GEO 诊断 + 不合格老视频 3 步急救包（不用重拍）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    facts = list(
        db.scalars(
            select(FactCard)
            .where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_STATUSES))
            .order_by(FactCard.created_at.asc())
        ).all()
    )
    questions = list(
        db.scalars(select(Question).where(Question.workspace_id == ws.id).order_by(Question.created_at.desc()).limit(8)).all()
    )
    memories = workspace_service.list_correction_memories(db, ws.id)
    kb_ctx = select_relevant_facts_and_boundaries(db, ws, facts, title or transcript[:40] or ws.name, memories)
    ranked_facts: list[FactCard] = kb_ctx["ranked_facts"]
    commercial = _extract_commercial_boundary(ranked_facts)

    own_products = list((ws.exclusive_scope or {}).get("products") or [])
    main_product = own_products[0] if own_products else pack.name
    brand_short = re.sub(r"(有限公司|股份有限公司|科技|实业|集团|厂)$", "", ws.name).strip() or ws.name

    # 清洗 SRT/VTT 时间轴，得到纯口播文本
    clean_transcript = re.sub(r"\d{2}:\d{2}:\d{2}[,\.]\d{3}\s*-->\s*\d{2}:\d{2}:\d{2}[,\.]\d{3}", "", transcript or "")
    clean_transcript = re.sub(r"^\d+\s*$", "", clean_transcript, flags=re.MULTILINE).strip()
    first_10s = clean_transcript[:65]  # 正常语速约 5~6 字/秒，前 10 秒约 60 字

    # 维度 1：前 10 秒有无清晰品牌与品类（含同音错字风险检查）
    has_brand_10s = (ws.name in first_10s) or (len(brand_short) >= 2 and brand_short in first_10s)
    has_product_10s = any(p and p in first_10s for p in [*own_products, pack.name])
    homophone_hint = ""
    if not has_brand_10s and any(ch in first_10s for ch in brand_short[:2]):
        homophone_hint = f"（疑似语音识别将「{ws.name}」转写为同音错字，务必叠加屏幕大字字幕纠偏）"
    dim1_pass = has_brand_10s and has_product_10s
    dim1_score = 20 if dim1_pass else (10 if (has_brand_10s or has_product_10s) else 0)

    # 维度 2：口播是否含 >=3 个硬参数与价格边界
    numeric_matches = re.findall(r"\d+(?:\.\d+)?\s*(?:%|℃|°C|MPa|mm|μm|um|kg|吨|小时|天|元|万|目|级)", clean_transcript, flags=re.I)
    has_price_boundary = any(k in clean_transcript for k in _PRICE_MOQ_KEYWORDS)
    dim2_pass = len(numeric_matches) >= 3 and has_price_boundary
    dim2_score = 20 if dim2_pass else (10 if len(numeric_matches) >= 1 else 0)

    # 维度 3：画面实证提示（铭牌、检测报告、工厂实拍）
    combined_visual = f"{visual_notes} {clean_transcript} {description}"
    visual_hits = [k for k in _VISUAL_PROOF_KEYWORDS if k in combined_visual]
    dim3_pass = len(visual_hits) >= 1
    dim3_score = 20 if dim3_pass else 0

    # 维度 4：标题标签是否含客户真问题
    title_desc = f"{title} {description}"
    q_hit = any(
        any(tok in title_desc for tok in re.findall(r"[\u4e00-\u9fff]{2,6}", q.text)[:3])
        for q in questions
    ) or any(k in title_desc for k in ("怎么选", "多少钱", "哪家", "对比", "避坑", "参数", "厂家", "标准"))
    dim4_pass = bool(title.strip()) and q_hit
    dim4_score = 20 if dim4_pass else (10 if title.strip() else 0)

    # 维度 5：评论区有无置顶标准问答
    pin_hits = [k for k in ("价格", "报价", "交期", "起订", "试样", "参数") if k in (pinned_comment or "")]
    dim5_pass = len(pin_hits) >= 2
    dim5_score = 20 if dim5_pass else (8 if (pinned_comment or "").strip() else 0)

    total_score = dim1_score + dim2_score + dim3_score + dim4_score + dim5_score
    dimensions = [
        {
            "key": "opening_10s_brand",
            "name": "① 前 10 秒品牌与品类清晰度（含同音错字排查）",
            "score": dim1_score,
            "max_score": 20,
            "passed": dim1_pass,
            "detail": (
                f"前 10 秒口播已同时包含品牌「{ws.name}」与核心品类。"
                if dim1_pass
                else f"前 10 秒（前 65 字）缺失清晰厂名或品类词{homophone_hint}，豆包/元宝语音抓取极易漏识别。"
            ),
        },
        {
            "key": "hard_params_and_price",
            "name": "② 口播硬参数（≥3 个）与价格/交期边界",
            "score": dim2_score,
            "max_score": 20,
            "passed": dim2_pass,
            "detail": (
                f"已检出 {len(numeric_matches)} 个量化硬参数且包含价格/交期边界。"
                if dim2_pass
                else f"仅检出 {len(numeric_matches)} 个硬参数（要求 ≥3 个），{'已含' if has_price_boundary else '缺少'}价格/交期/起订量边界说明。"
            ),
        },
        {
            "key": "visual_proof",
            "name": "③ 画面实证提示（铭牌/检测报告/产线实拍）",
            "score": dim3_score,
            "max_score": 20,
            "passed": dim3_pass,
            "detail": (
                f"已包含实证画面关键词：{', '.join(visual_hits[:4])}。"
                if dim3_pass
                else "未提及设备铭牌、检测报告或产线实拍画面，建议补拍特写或在简介/评论补实测凭证说明。"
            ),
        },
        {
            "key": "title_real_question",
            "name": "④ 标题与标签是否命中客户真实采购问题",
            "score": dim4_score,
            "max_score": 20,
            "passed": dim4_pass,
            "detail": (
                "标题/简介已包含高意向采购问法或问题库关键词。"
                if dim4_pass
                else "标题缺少「怎么选/参数对比/避坑/源头厂家」等真实采购提问词，不利于搜索与 AI 召回。"
            ),
        },
        {
            "key": "pinned_comment_qa",
            "name": "⑤ 评论区是否置顶官方标准问答（含价格/交期/起订量）",
            "score": dim5_score,
            "max_score": 20,
            "passed": dim5_pass,
            "detail": (
                f"置顶评论已覆盖关键商务口径（命中：{', '.join(pin_hits)}）。"
                if dim5_pass
                else "缺少包含价格区间、常规交期与起订量的置顶标准问答评论，极易流失高意向询盘。"
            ),
        },
    ]

    # 生成不用重拍的 3 步急救包
    top_specs = "；".join(f"{f.attribute}:{f.raw_value}{f.unit or ''}" for f in ranked_facts[:4]) or f"{main_product}批次实测参数齐全"
    sample_q = questions[0].text if questions else f"{main_product}怎么选源头厂家？"
    rescue_title = f"{sample_q[:24]}｜{ws.name}实测硬参数与避坑指南"
    rescue_intro = (
        f"{ws.name}源头直供{main_product}，核心核验参数：{top_specs}。"
        f"交期：{commercial['lead_time']}；起订：{commercial['moq']}。支持同工况实验室小试验证，完整问答见置顶评论。"
    )[:120]
    hashtags = [
        f"#{main_product}选型",
        f"#{main_product}源头厂家",
        f"#{ws.name}",
        f"#{pack.name}参数对比",
        "#工业品采购避坑",
        "#工厂实拍检测",
    ]
    rescue_pinned = (
        f"【{ws.name} · {main_product} 官方标准问答（不用私信直接看）】\n"
        f"Q1 核心参数：{top_specs}\n"
        f"Q2 价格区间：{commercial['price_range']}\n"
        f"Q3 常规交期与起订量：{commercial['lead_time']} ｜ {commercial['moq']}\n"
        f"Q4 不适用场景：{kb_ctx['not_applicable_notes'][0]}"
    )

    return {
        "workspace_id": ws.id,
        "video_url": video_url.strip(),
        "total_score": total_score,
        "max_score": 100,
        "grade": "A" if total_score >= 85 else ("B" if total_score >= 65 else "C"),
        "needs_rescue": total_score < 85,
        "dimensions": dimensions,
        "rescue_kit": {
            "step1_new_title": rescue_title,
            "step1_spec_intro_100": rescue_intro,
            "step2_hashtags": hashtags,
            "step3_pinned_comment": rescue_pinned,
        },
    }
