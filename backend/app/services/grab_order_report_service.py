"""接地气版《一键抢单诊断报告》编排与可打印 HTML 渲染入口（工单 1D）。

核心原则：
- 只输出真实 AI 原话、真实引用网页与真实企业事实；没有数据就写没有数据，绝不编造；
- 严禁用公开搜索链接冒充 AI 引用，严禁「产品 · 主题」拼接式人造蓝海词；
- 严禁出现任何单行业/测试企业硬编码。
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    BuyerRole,
    Entity,
    EntityRole,
    FactCard,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSourceType,
    WorkspaceTier,
)
from app.services import grab_order_action_planner, grab_order_insight_blocks, workspace_service


def _split_customer_questions(raw: list[str] | None) -> list[str]:
    """客户常问问题常被粘成一段（含中文引号/分号），这里做一次稳健拆分。"""
    chunks: list[str] = []
    for item in raw or []:
        text = str(item or "")
        text = re.sub(r"[”“\"'｜|/、]", "\n", text)
        text = text.replace("；", "\n").replace(";", "\n")
        for part in text.split("\n"):
            clean = part.strip(" \t-—·:：")
            if len(clean) >= 3:
                chunks.append(clean)
    deduped: list[str] = []
    for c in chunks:
        if c not in deduped:
            deduped.append(c)
    return deduped[:5]


def enrich_diagnosis_with_grab_order_inputs(
    db: Session,
    summary: dict[str, Any],
    *,
    target_customers: str = "",
    common_questions: list[str] | None = None,
    excluded_orders: str = "",
) -> dict[str, Any]:
    """将极简 30 秒输入（目标客户群、客户常问问题、不接的单）落库并同步至诊断摘要。"""
    ws_id = str(summary.get("workspace_id") or "")
    if not ws_id:
        return summary
    ws = workspace_service.get_workspace(db, ws_id)

    clean_target = target_customers.strip()
    clean_excluded = excluded_orders.strip()
    clean_questions = _split_customer_questions(common_questions)

    scope = dict(ws.exclusive_scope or {})
    if clean_target:
        regions = [r.strip() for r in re.split(r"[,，、]", clean_target) if r.strip()]
        scope["regions"] = regions[:10]
        scope["target_customers"] = clean_target
    if clean_excluded:
        scope["excluded_orders"] = clean_excluded
    ws.exclusive_scope = scope

    existing_qs = {
        q.text.strip() for q in db.scalars(select(Question).where(Question.workspace_id == ws_id)).all()
    }
    products = list(summary.get("core_products") or scope.get("products") or [])
    cond = (products[0] if products else ws.name)[:100]
    for q_text in clean_questions:
        if q_text in existing_qs:
            continue
        existing_qs.add(q_text)
        db.add(
            Question(
                workspace_id=ws_id,
                text=q_text,
                intent=QuestionIntent.SUPPLIER,
                buyer_role=BuyerRole.PROCUREMENT,
                condition=cond,
                is_branded=(ws.name in q_text),
                quadrant=QuestionQuadrant.BLUE_OCEAN,
                source_type=QuestionSourceType.INQUIRY,
            )
        )

    cfg = dict(ws.whitelabel_config or {})
    if clean_target and not cfg.get("custom_industry_label"):
        cfg["custom_industry_label"] = clean_target
        ws.whitelabel_config = cfg
    db.commit()
    return {
        **summary,
        "grab_order_inputs": {
            "main_products": products,
            "target_customers": clean_target,
            "common_questions": clean_questions,
            "excluded_orders": clean_excluded,
        },
    }


def build_grab_order_report(db: Session, workspace_id: str) -> dict[str, Any]:
    """构建《接地气版一键抢单诊断报告》：实时读取 21 张正规表，绝不读 JSON 暗账。"""
    from app.services import presales_service

    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    diag = presales_service.get_presales_diagnosis(db, ws.id)
    scope = dict(ws.exclusive_scope or {})

    main_products = list(scope.get("products") or diag.get("core_products") or [])
    target_customers = str(
        scope.get("target_customers")
        or cfg.get("custom_industry_label")
        or ""
    ).strip()
    excluded_orders = str(scope.get("excluded_orders") or "").strip()
    inquiry_qs = list(
        db.scalars(
            select(Question.text)
            .where(
                Question.workspace_id == ws.id,
                Question.source_type == QuestionSourceType.INQUIRY,
            )
            .order_by(Question.created_at.desc())
            .limit(10)
        ).all()
    )
    common_questions = _split_customer_questions(inquiry_qs)

    inputs_summary = {
        "main_products": main_products,
        "target_customers": target_customers,
        "common_questions": common_questions,
        "excluded_orders": excluded_orders,
    }

    block1 = grab_order_insight_blocks.build_block1_ai_recommendations(db, ws.id, ws.name, diag)
    block2 = grab_order_insight_blocks.build_block2_enterprise_and_rivals(
        db, ws.id, diag, block1, inputs_summary
    )
    block3 = grab_order_action_planner.build_block3_market_opportunities(
        db, ws.id, diag, inputs_summary, block1
    )
    block4 = grab_order_action_planner.build_block4_diagnosis_conclusions(
        ws.name, block1, block2, block3
    )

    comp_count = db.scalars(
        select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.COMPETITOR)
    ).all()
    kw_count = db.scalars(select(Question).where(Question.workspace_id == ws.id)).all()
    fact_count = db.scalars(select(FactCard).where(FactCard.workspace_id == ws.id)).all()

    return {
        "workspace_id": ws.id,
        "company_name": ws.name,
        "website_url": str((ws.contact_hook or {}).get("website") or diag.get("website_url") or ""),
        "generated_at": str(diag.get("generated_at") or datetime.now(timezone.utc).isoformat()),
        "tier": ws.tier.value,
        "is_official_workbench": ws.tier == WorkspaceTier.MANAGED and not bool(cfg.get("is_presales", True)),
        "probe": block1.get("probe") or {},
        "inputs_summary": inputs_summary,
        "block1_ai_recommendations": block1,
        "block2_enterprise_reality": block2,
        "block3_market_opportunities": block3,
        "block4_diagnosis_conclusions": block4,
        "inherited_summary": {
            "products_count": len(main_products),
            "facts_count": len(fact_count),
            "competitors_count": len(comp_count),
            "keywords_count": len(kw_count),
        },
    }