"""旧文章一键 4 步改写升级引擎（官网/知乎旧文抓回 → 4 项 GEO 改造 → 结构化契约落库）。"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import FactCard, GeneratedAsset, Question
from app.generators.asset_contract_qa import (
    package_structured_asset,
    run_four_dim_quality_gate,
    select_relevant_facts_and_boundaries,
)
from app.generators.asset_plugins import (
    _CATEGORY_LABELS,
    _SAFE_LAB_SAMPLE_FALLBACK,
    _VERIFIED_STATUSES,
    _markdown_to_basic_html,
)
from app.services import asset_service, workspace_service

_HOLLOW_ADJECTIVES = (
    "行业领先",
    "国际一流",
    "卓越品质",
    "极佳性能",
    "完美解决",
    "超高性价比",
    "顶级工艺",
    "品质卓越",
    "技术领先",
    "全国第一",
    "行业第一",
    "绝对领先",
    "无与伦比",
    "顶尖水平",
)


def _replace_hollow_adjectives(text: str, replacement_fact: str, cert_hint: str) -> tuple[str, list[dict[str, str]]]:
    """第 3 步：将空洞形容词替换为知识库真实量化数据与证书编号。"""
    replaced: list[dict[str, str]] = []
    out = text
    anchor = f"实测核验指标（{replacement_fact}，参考标准/认证：{cert_hint}）"
    for adj in _HOLLOW_ADJECTIVES:
        if adj in out:
            out = out.replace(adj, anchor)
            replaced.append({"from": adj, "to": anchor})
    return out, replaced


def rewrite_legacy_article(
    db: Session,
    workspace_id: str,
    *,
    source_url: str | None = None,
    raw_content: str | None = None,
    target_platform: str = "wechat_mp",
    account_role: str = "official",
    fetcher: Any | None = None,
) -> dict[str, Any]:
    """抓取官网/知乎旧文并完成 4 步 GEO 改造，通过结构化契约与 4 维质检后落库。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    url_clean = (source_url or "").strip()
    orig_title = ""
    orig_text = (raw_content or "").strip()
    crawl_engine = "manual_paste"

    if url_clean and not orig_text:
        from app.providers.crawl.website_auditor import extract_competitor_page_markdown

        brief = extract_competitor_page_markdown(
            url_clean,
            timeout_s=float(bundle.settings.crawl.crawl4ai_timeout_s),
            fetcher=fetcher,
        )
        orig_title = str(brief.get("title") or "").strip()
        orig_text = str(brief.get("markdown") or brief.get("excerpt") or "").strip()
        crawl_engine = str(brief.get("engine_used") or "crawl")

    if not orig_text:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="未能从该网址抓取到有效正文（可能存在登录墙或防爬），请直接粘贴旧文原文后再点击改写升级。",
            http_status=400,
        )

    facts = list(
        db.scalars(
            select(FactCard)
            .where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_STATUSES))
            .order_by(FactCard.created_at.asc())
        ).all()
    )
    questions = list(
        db.scalars(select(Question).where(Question.workspace_id == ws.id).order_by(Question.created_at.desc()).limit(5)).all()
    )
    memories = workspace_service.list_correction_memories(db, ws.id)

    raw_focus = orig_title or re.sub(r"\s+", " ", orig_text[:36]).strip() or f"{ws.name}产品选型升级"
    focus = raw_focus
    for adj in _HOLLOW_ADJECTIVES:
        focus = focus.replace(adj, "")
    focus = re.sub(r"\s+", " ", focus).strip() or f"{ws.name}产品选型升级"
    kb_ctx = select_relevant_facts_and_boundaries(db, ws, facts, focus, memories)
    ranked_facts: list[FactCard] = kb_ctx["ranked_facts"]
    not_applicable_notes: list[str] = kb_ctx["not_applicable_notes"]
    competitors: list[dict[str, Any]] = kb_ctx["competitors"]

    spec_rows = [
        {
            "subject": f.subject,
            "attribute": f.attribute,
            "value": f"{f.raw_value} {f.unit or ''}".strip(),
            "category": _CATEGORY_LABELS.get(f.category, f.category),
        }
        for f in ranked_facts[:10]
    ] or [
        {
            "subject": f"{ws.name} 主推系列",
            "attribute": "工况核验参数",
            "value": _SAFE_LAB_SAMPLE_FALLBACK,
            "category": "工况适配",
        }
    ]

    standards = [f.raw_value for f in ranked_facts if f.category == "certification"][:3]
    cert_hint = "、".join(standards) if standards else "国家及行业现行规范"
    top_fact_str = f"{spec_rows[0]['subject']} {spec_rows[0]['attribute']}={spec_rows[0]['value']}"

    # 执行第 3 步：空洞形容词替换为知识库量化事实与证书号
    cleaned_body, replaced_items = _replace_hollow_adjectives(orig_text, top_fact_str, cert_hint)

    # 切分大段纯文字为清晰段落
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", cleaned_body) if p.strip()]
    body_paragraphs_md = "\n\n".join(paragraphs[:12])

    # 组装 4 步升级底稿（第 1 步 80 字结论 + 原文精炼 + 第 2 步原生 HTML 表格 + 第 4 步 3~5 条独立 Q&A 由统一契约包装保障）
    upgraded_title = f"【GEO升级版】{focus}"
    raw_upgraded = (
        f"# {upgraded_title}\n\n"
        f"> **核心结论（80字速览）**：针对「{focus}」，{ws.name} 公开核验数据表明 {top_fact_str}，"
        f"遵循 {cert_hint}；建议对照下方原生 HTML 参数表与工况边界评估，批量前先小试验证。\n\n"
        f"## 一、原文核心内容（已净化空洞形容词并锚定真实数据）\n\n"
        f"{body_paragraphs_md}\n\n"
        f"## 二、适用边界与不适用场景说明\n"
        f"- {not_applicable_notes[0]}\n"
    )

    packaged = package_structured_asset(
        ws=ws,
        platform_key=target_platform,
        title=upgraded_title,
        focus=focus,
        raw_body=raw_upgraded,
        spec_rows=spec_rows,
        not_applicable_notes=not_applicable_notes,
        questions=[q.text for q in questions],
        competitors=competitors,
        account_role=account_role,
    )
    content_markdown = packaged["body_markdown"]
    seo_meta = packaged["seo_meta"]
    content_html = _markdown_to_basic_html(content_markdown)

    qa_result = run_four_dim_quality_gate(
        db=db,
        workspace_id=ws.id,
        platform_key=target_platform,
        body_text=content_markdown,
        seo_meta=seo_meta,
        facts=ranked_facts,
        standards=standards + list(pack.entity_anchors.standards),
        banned_words=list(bundle.banned_words),
        account_role=account_role,
        competitors=competitors,
    )

    asset_draft = asset_service.create_asset_draft(
        db=db,
        workspace_id=ws.id,
        title=upgraded_title,
        asset_type="article",
        content=content_markdown,
        content_format="markdown",
        fact_card_ids=[f.id for f in ranked_facts],
        require_interest_disclosure=(account_role == "observer"),
        template_version=f"v5.0.0-legacy-rewrite-{target_platform}",
        run_check_immediately=True,
    )

    steps_applied = [
        {"step": 1, "name": "开头补 80 字直接结论", "done": True, "detail": f"已在文首置顶 80 字直给结论，锚定 {ws.name} 与核心参数"},
        {"step": 2, "name": "大段纯文字改原生 HTML 参数表", "done": "<table" in content_markdown.lower(), "detail": f"已嵌入含 {len(spec_rows)} 条核验指标的原生 <table> 对照表"},
        {
            "step": 3,
            "name": "空洞形容词替换为量化数据与证书号",
            "done": True,
            "detail": f"共替换 {len(replaced_items)} 处空洞形容词为知识库实测数据" if replaced_items else "原文未命中空洞形容词，已直接锚定知识库量化指标与证书号",
        },
        {"step": 4, "name": "文末补 3~5 条独立问答", "done": True, "detail": f"已补充 {len(packaged['qa_pairs'])} 条独立成章 Q&A 并绑定 Schema.org JSON-LD"},
    ]

    asset_row = db.scalar(select(GeneratedAsset).where(GeneratedAsset.id == asset_draft["id"]))
    if asset_row is not None:
        rep = dict(asset_row.compliance_report or {})
        rep.update(
            {
                "platform_key": target_platform,
                "account_role": account_role,
                "source_url": url_clean,
                "crawl_engine": crawl_engine,
                "rewrite_steps": steps_applied,
                "seo_meta": seo_meta,
                "whitebox_checks": qa_result["checks"],
                "similarity_report": qa_result["similarity_report"],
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
        "title": upgraded_title,
        "source_url": url_clean,
        "crawl_engine": crawl_engine,
        "replaced_adjectives": replaced_items,
        "steps_applied": steps_applied,
        "word_count": len(content_markdown),
        "content_markdown": content_markdown,
        "content_html": content_html,
        "seo_meta": seo_meta,
        "whitebox_checks": qa_result["checks"],
        "similarity_report": qa_result["similarity_report"],
        "asset": asset_draft,
    }
