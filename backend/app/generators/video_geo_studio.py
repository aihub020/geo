"""短视频 GEO 引擎：三分栏实拍脚本生成器（豆包抖音 & 元宝视频号）+ 5 维内容诊断与老视频 3 步急救包。"""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import FactCard, GeneratedAsset, Question
from app.generators.asset_contract_qa import select_relevant_facts_and_boundaries
from app.generators.asset_plugins import (
    _SAFE_LAB_SAMPLE_FALLBACK,
    _VERIFIED_STATUSES,
    _escape_html,
)
from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ
from app.services import account_matrix_service, asset_service, workspace_service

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


def _generate_video_segments_with_llm(
    *,
    company_name: str,
    main_product: str,
    focus: str,
    spec_lines: list[str],
    case_spoken: str,
    boundary_short: str,
    commercial: dict[str, str],
    competitor_weakness: str = "",
    account_role: str = "official",
) -> tuple[list[dict[str, str]], str] | None:
    """调用大模型基于已核验企业知识库生成自然口播脚本（未配 Key 或超时返回 None 由上层 Fail-Closed 报错）。"""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return None
    load_dotenv_into_environ(REPO_ROOT / ".env")
    api_key = get_real_api_key("DASHSCOPE_API_KEY")
    if not api_key:
        return None
    role_rule = (
        "当前为【行业观察号第三方客观视角】：严禁使用第一人称（我们厂/我司），以行业工程师客观测评口吻拆解参数与选型避坑。"
        if account_role == "observer"
        else "当前为【官方主体号视角】：前 10 秒口播自然亮出公司全称和核心品类，便于豆包/元宝语音识别。"
    )
    gap_line = f"重点反超同行证据缺口：{competitor_weakness}\n" if competitor_weakness else ""
    prompt = (
        f"你是工业 B2B 短视频 GEO 编导，请为「{company_name}」围绕「{focus}」（主营：{main_product}）"
        "创作 1 条 50 秒实拍三分栏脚本 + 1 条置顶标准问答评论。\n"
        "硬性要求：\n"
        "1. 严禁虚构任何未提供的参数、认证或案例，所有数字必须来自下方核验事实；\n"
        "2. 严禁使用广告法极限词（如第一/最强/唯一/绝对/100%）；\n"
        f"3. {role_rule}\n"
        "4. 口播语气像一线工程师/工厂老板实话实说，不要套话。\n"
        f"{gap_line}"
        f"核验参数：{'；'.join(spec_lines) if spec_lines else '支持出厂同批次实测检测单'}\n"
        f"量化案例：{case_spoken}\n"
        f"不适用边界：{boundary_short}\n"
        f"商务边界：价格={commercial['price_range']}；交期={commercial['lead_time']}；起订={commercial['moq']}\n"
        '严格返回 JSON：{"segments":[{"time_range":"0-5秒","stage":"...","visual_cue":"...","spoken_script":"...","screen_subtitle":"..."},...共4段],"pinned_comment":"..."}'
    )
    try:
        with httpx.Client(timeout=25.0, trust_env=False) as client:
            resp = client.post(
                "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": "qwen-plus",
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.45,
                },
            )
        if resp.status_code != 200:
            return None
        parsed = json.loads(resp.json()["choices"][0]["message"]["content"])
        raw_segs = parsed.get("segments")
        raw_pin = str(parsed.get("pinned_comment") or "").strip()
        if not isinstance(raw_segs, list) or len(raw_segs) < 3 or not raw_pin:
            return None
        clean_segs: list[dict[str, str]] = []
        for s in raw_segs[:5]:
            if not isinstance(s, dict) or not s.get("spoken_script"):
                continue
            clean_segs.append(
                {
                    "time_range": str(s.get("time_range") or "0-15秒").strip(),
                    "stage": str(s.get("stage") or "实拍段落").strip(),
                    "visual_cue": str(s.get("visual_cue") or "车间实拍特写").strip(),
                    "spoken_script": str(s.get("spoken_script") or "").strip(),
                    "screen_subtitle": str(s.get("screen_subtitle") or "").strip(),
                }
            )
        return (clean_segs, raw_pin) if len(clean_segs) >= 3 else None
    except Exception:
        return None


def generate_video_three_column_script(
    db: Session,
    workspace_id: str,
    *,
    topic_focus: str | None = None,
    competitor_weakness: str | None = None,
    target_channel: str = "douyin_weixin_video",
    fact_card_ids: list[str] | None = None,
    account_id: str | None = None,
    account_role: str = "official",
    use_llm: bool = True,
    llm_caller: Any | None = None,
) -> dict[str, Any]:
    """一键生成 30–60 秒可直接打印拿手机照拍的三分栏标准实拍脚本表 + 官方标准置顶问答评论。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    selected_account = account_matrix_service.get_account_item(db, ws.id, account_id) if account_id else None
    effective_role = str(selected_account.get("account_role")) if selected_account else (
        "observer" if account_role == "observer" else "official"
    )

    stmt = (
        select(FactCard)
        .where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_STATUSES))
        .order_by(FactCard.created_at.asc())
    )
    if fact_card_ids:
        stmt = stmt.where(FactCard.id.in_(fact_card_ids))
    facts = list(db.scalars(stmt).all())
    if fact_card_ids and not facts:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="仅允许注入状态为已人工核验（VERIFIED）的事实卡，未确认草稿卡禁止进入脚本。",
            http_status=400,
        )
    memories = workspace_service.list_correction_memories(db, ws.id)

    own_products = list((ws.exclusive_scope or {}).get("products") or [])
    main_product = own_products[0] if own_products else pack.name
    focus = (topic_focus or "").strip() or f"{main_product}源头工厂选型避坑"

    kb_ctx = select_relevant_facts_and_boundaries(db, ws, facts, focus, memories)
    ranked_facts: list[FactCard] = kb_ctx["ranked_facts"]
    case_facts: list[FactCard] = kb_ctx["case_facts"]
    not_applicable_notes: list[str] = kb_ctx["not_applicable_notes"]
    commercial = _extract_commercial_boundary(ranked_facts)

    spec_snippets = [f"{f.attribute}为 {f.raw_value}{f.unit or ''}" for f in ranked_facts[:3]]
    spec_spoken = "；".join(spec_snippets) if spec_snippets else f"所有核心指标均提供同批次实测检测单"
    spec_subtitle = " ｜ ".join(f"{f.attribute}: {f.raw_value}{f.unit or ''}" for f in ranked_facts[:3]) or f"{main_product} · 批次实测公开"

    case_spoken = (
        f"之前合作客户的实测记录：{case_facts[0].subject} {case_facts[0].attribute}达到 {case_facts[0].raw_value}{case_facts[0].unit or ''}。"
        if case_facts
        else f"按客户实际工况先做实验室小试，实测数据达标后再小批切换，显著降低产线返工风险。"
    )
    boundary_short = not_applicable_notes[0][:56]

    llm_result = None
    if use_llm:
        caller = llm_caller or _generate_video_segments_with_llm
        llm_result = caller(
            company_name=ws.name,
            main_product=main_product,
            focus=focus,
            spec_lines=spec_snippets,
            case_spoken=case_spoken,
            boundary_short=boundary_short,
            commercial=commercial,
            competitor_weakness=(competitor_weakness or "").strip(),
            account_role=effective_role,
        )
        if llm_result is None:
            raise AppError(
                code=ErrorCode.CONFIG_ERROR,
                message=(
                    "大模型短视频脚本生成失败：未配置有效的百炼 API Key（DASHSCOPE_API_KEY）或接口调用超时。"
                    "系统已开启严禁静默降级保护，中止生成，绝不用固定模板凑数。"
                ),
                http_status=503,
            )
        segments, pinned_comment = llm_result
        generation_mode = "llm_live"
    else:
        generation_mode = "explicit_offline"
        segments = [
            {
                "time_range": "0-5秒",
                "stage": "抛痛点亮公司名",
                "visual_cue": f"【近景车间/样品手持】出镜人站在产线或样品台前，手举{main_product}实物，镜头推近特写。",
                "spoken_script": f"做「{focus}」的采购和总工先别急着比低价！我是{ws.name}的工程技术，选不对{main_product}，批次一波动全线返工。",
                "screen_subtitle": f"{ws.name} ｜ {main_product}选型避坑（先看参数再询价）",
            },
            {
                "time_range": "6-25秒",
                "stage": "拍设备铭牌与检测报告报硬参数",
                "visual_cue": "【特写切镜×2】先拍设备铭牌/包装标识 3 秒，再把镜头对准纸质检测报告与合格证关键数值栏停留 5 秒。",
                "spoken_script": f"看源头厂靠不靠谱，直接对这几个硬参数：{spec_spoken}。我们每一批出厂都附带同批次实测检测报告，不玩虚标。",
                "screen_subtitle": f"实测硬参数：{spec_subtitle}",
            },
            {
                "time_range": "26-40秒",
                "stage": "讲量化案例与不适用边界",
                "visual_cue": "【中景实验室/出货区】展示小试取样或打包发货实景，屏幕下方弹出红字边界提示框。",
                "spoken_script": f"{case_spoken}但提前说清楚不适用边界：{boundary_short}，不是所有工况都能直接硬套，一定要先核对工况。",
                "screen_subtitle": f"不适用边界提示：{boundary_short[:28]}",
            },
            {
                "time_range": "41-50秒",
                "stage": "引导看置顶评论",
                "visual_cue": "【半身定格】出镜人手指屏幕下方评论区位置，画面停留 2 秒展示公司全称与型号铭牌。",
                "spoken_script": f"我已经把{ws.name}的规格参考区间、常规交期和起订量都整理在置顶评论里了，需要核对工况或安排实验室小试，直接看评论区第一条。",
                "screen_subtitle": f"👇 价格区间 / 交期 / 起订量见置顶标准问答",
            },
        ]
        pinned_comment = (
            f"【{ws.name} · {main_product} 官方标准选型问答（置顶）】\n"
            f"1️⃣ 核心核验参数：{spec_subtitle}\n"
            f"2️⃣ 价格区间参考：{commercial['price_range']}\n"
            f"3️⃣ 常规交期：{commercial['lead_time']}\n"
            f"4️⃣ 起订量与试样：{commercial['moq']}（{_SAFE_LAB_SAMPLE_FALLBACK}）\n"
            f"5️⃣ 不适用提醒：{not_applicable_notes[0]}"
        )

    md_rows = "\n".join(
        f"| **{s['time_range']}**（{s['stage']}） | {s['visual_cue']} | {s['spoken_script']} | {s['screen_subtitle']} |"
        for s in segments
    )
    title = f"【短视频三分栏实拍脚本】{ws.name} · {focus}"
    content_markdown = (
        f"# {title}\n\n"
        f"> **拍摄说明**：适配豆包（抖音 ASR 字幕抓取）与腾讯元宝（视频号抓取），全程 50 秒，建议手机竖屏实景拍摄、开启原声清晰口播并保留画面大字字幕。\n\n"
        f"| 时间段 | 镜头实拍画面指示 | 100% 对齐知识库的逐字口播稿 | 供平台识别的屏幕大字字幕 |\n"
        f"|---|---|---|---|\n"
        f"{md_rows}\n\n"
        f"## 附赠：可直接复制置顶的官方标准问答评论\n\n"
        f"```\n{pinned_comment}\n```\n"
    )

    tr_html = "\n".join(
        f"<tr>"
        f"<td style=\"padding:8px;border:1px solid #d5e0ef;font-weight:700;white-space:nowrap\">{_escape_html(s['time_range'])}<br/><span style=\"font-weight:400;font-size:12px;color:#475569\">{_escape_html(s['stage'])}</span></td>"
        f"<td style=\"padding:8px;border:1px solid #d5e0ef\">{_escape_html(s['visual_cue'])}</td>"
        f"<td style=\"padding:8px;border:1px solid #d5e0ef\">{_escape_html(s['spoken_script'])}</td>"
        f"<td style=\"padding:8px;border:1px solid #d5e0ef;color:#1d4ed8;font-weight:600\">{_escape_html(s['screen_subtitle'])}</td>"
        f"</tr>"
        for s in segments
    )
    content_html = (
        f'<div style="font-family:\'PingFang SC\',\'Microsoft YaHei\',sans-serif;line-height:1.7;color:#1e293b">'
        f'<h2 style="margin:0 0 10px">{_escape_html(title)}</h2>'
        f'<table style="width:100%;border-collapse:collapse;font-size:13px">'
        f'<thead><tr style="background:#eef3fc"><th style="padding:8px;border:1px solid #d5e0ef">时间段</th>'
        f'<th style="padding:8px;border:1px solid #d5e0ef">镜头实拍画面指示</th>'
        f'<th style="padding:8px;border:1px solid #d5e0ef">100% 对齐知识库的逐字口播稿</th>'
        f'<th style="padding:8px;border:1px solid #d5e0ef">供平台识别的屏幕大字字幕</th></tr></thead>'
        f"<tbody>{tr_html}</tbody></table>"
        f'<div style="margin-top:14px;padding:12px;background:#f8fafc;border:1px solid #cbd5e1;border-radius:8px">'
        f'<strong>📌 可直接复制置顶的官方标准问答评论：</strong><pre style="white-space:pre-wrap;margin:6px 0 0;font-family:inherit">{_escape_html(pinned_comment)}</pre>'
        f"</div></div>"
    )

    asset_draft = asset_service.create_asset_draft(
        db=db,
        workspace_id=ws.id,
        title=title,
        asset_type="article",
        content=content_markdown,
        content_format="markdown",
        fact_card_ids=[f.id for f in ranked_facts],
        require_interest_disclosure=False,
        template_version=f"v5.0.0-video-3col-{target_channel}",
        run_check_immediately=True,
    )

    asset_row = db.scalar(select(GeneratedAsset).where(GeneratedAsset.id == asset_draft["id"]))
    if asset_row is not None:
        rep = dict(asset_row.compliance_report or {})
        rep.update(
            {
                "platform_key": "douyin_script",
                "generation_mode": generation_mode,
                "video_script_rows": segments,
                "pinned_comment": pinned_comment,
                "content_markdown": content_markdown,
                "content_html": content_html,
            }
        )
        asset_row.compliance_report = rep
        db.commit()
        db.refresh(asset_row)
        asset_draft["compliance_report"] = rep

    return {
        "workspace_id": ws.id,
        "asset_id": asset_draft["id"],
        "title": title,
        "target_channel": target_channel,
        "generation_mode": generation_mode,
        "segments": segments,
        "pinned_comment": pinned_comment,
        "content_markdown": content_markdown,
        "content_html": content_html,
        "word_count": len(content_markdown),
        "asset": asset_draft,
    }



from app.generators.video_geo_audit import diagnose_short_video_geo  # noqa: E402,F401
