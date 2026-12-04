"""售前诊断原始数据服务（一键建工作区 + 转正式工作区）。

旧「3 屏刺痛诊断书 / 微信破冰简报」形式化模板已彻底废除：
对外的实战报告统一由 grab_order_report_service 产出《接地气版一键抢单诊断报告》，
本模块只提供结构化原始数据与转正写入，不再渲染任何诊断书 HTML。

说明：
- 所有新建企业诊断均统一走 full_diagnosis_service.run_full_diagnosis 五步真采集流水线；
- 严禁未经老板书面确认调用任何在线付费大模型 API；
- 严禁返回假网址或拼词病句模板。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import WorkspaceTier
from app.providers.crawl.website_auditor import PageFetcher
from app.providers.search.searxng_client import SearchTransport
from app.services import full_diagnosis_service, workspace_service


def create_presales_diagnosis(
    db: Session,
    *,
    company_name: str,
    website_url: str = "",
    shop_url: str = "",
    industry_label: str = "",
    industry_pack: str | None = None,
    main_products: list[str] | None = None,
    selling_points: list[str] | None = None,
    competitors: list[dict[str, str]] | None = None,
    fetcher: PageFetcher | None = None,
    search_client: SearchTransport | None = None,
    suggest_fetcher: Any = None,
) -> dict[str, Any]:
    """兼容入口：统一路由至 5 步真实全网深度诊断流水线（零死模板、零假 HTML、零付费 AI 自动调用）。"""
    summary = full_diagnosis_service.run_full_diagnosis(
        db,
        company_name=company_name,
        website_url=website_url,
        main_products=main_products,
        industry_label=industry_label,
        industry_pack=industry_pack or "general_b2b",
        fetcher=fetcher,
        search_client=search_client,
        suggest_fetcher=suggest_fetcher,
    )
    ws = workspace_service.get_workspace(db, summary["workspace_id"])
    cfg = dict(ws.whitelabel_config or {})
    if shop_url.strip():
        cfg["shop_url"] = shop_url.strip()
    if selling_points:
        cfg["selling_points"] = [str(s).strip() for s in selling_points if str(s).strip()]
    ws.whitelabel_config = cfg
    db.commit()
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "diagnosis": summary,
    }


def get_presales_diagnosis(db: Session, workspace_id: str) -> dict[str, Any]:
    """实时从 21 张正规表聚合工作区诊断视图（严禁读取 whitelabel_config JSON 暗账）。"""
    from urllib.parse import urlparse
    from sqlalchemy import select
    from app.db.models import (
        AnswerRecord,
        AuditDimension,
        Channel,
        Citation,
        Entity,
        EntityRole,
        FactCard,
        MonitoringRun,
        OpportunityCard,
        PresenceAudit,
        Question,
    )
    from app.services.probe_channels import channel_returns_citations

    ws = workspace_service.get_workspace(db, workspace_id)
    website_url = str((ws.contact_hook or {}).get("website") or "").strip()
    core_products = list((ws.exclusive_scope or {}).get("products") or [])

    competitors_rows = list(
        db.scalars(
            select(Entity)
            .where(Entity.workspace_id == ws.id, Entity.role == EntityRole.COMPETITOR)
            .order_by(Entity.created_at.desc())
        ).all()
    )
    competitors = [
        {
            "id": e.id,
            "name": e.name,
            "sample_url": (e.domains or [""])[0] if e.domains else "",
            "appear_count": int((e.anchors or {}).get("search_top_hits") or 0),
        }
        for e in competitors_rows
    ]

    question_rows = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws.id)
            .order_by(Question.created_at.desc())
            .limit(200)
        ).all()
    )
    keywords = [
        {
            "id": q.id,
            "text": q.text,
            "intent": q.intent.value,
            "quadrant": q.quadrant.value,
            "source_type": q.source_type.value,
        }
        for q in question_rows
    ]

    opp_rows = list(
        db.scalars(
            select(OpportunityCard)
            .where(OpportunityCard.workspace_id == ws.id)
            .order_by(OpportunityCard.created_at.desc())
            .limit(50)
        ).all()
    )
    blue_ocean_cards = [
        {
            "id": o.id,
            "title": o.title,
            "intent": o.intent.value if o.intent else "",
            "opportunity_score": o.opportunity_score,
            "status": o.status.value,
        }
        for o in opp_rows
    ]

    fact_count = len(
        db.scalars(select(FactCard.id).where(FactCard.workspace_id == ws.id)).all()
    )
    audits = list(
        db.scalars(
            select(PresenceAudit)
            .where(PresenceAudit.workspace_id == ws.id)
            .order_by(PresenceAudit.created_at.desc())
        ).all()
    )
    site_audit = next((a for a in audits if a.dimension == AuditDimension.WEBSITE), None)
    site_metrics = dict((site_audit.metrics_json or {}) if site_audit else {})
    crawled_pages_count = int(site_metrics.get("crawled_page_count") or len(site_metrics.get("crawled_pages") or []))
    site_crawl = (
        {
            "status": "measured",
            "reachable": bool(site_metrics.get("reachable", True)),
            "crawled_page_count": crawled_pages_count,
            "score": site_audit.score,
            "captured_at": site_audit.created_at.isoformat(),
        }
        if site_audit
        else {
            "status": "not_measured",
            "reachable": False,
            "crawled_page_count": 0,
            "score": None,
            "captured_at": None,
        }
    )

    non_site_audits = [a for a in audits if a.dimension != AuditDimension.WEBSITE]
    platform_probe = {
        "status": "measured" if non_site_audits else "not_measured",
        "total_probed": len(non_site_audits),
        "covered_count": sum(1 for a in non_site_audits if (a.score or 0) > 0),
        "blank_count": sum(1 for a in non_site_audits if (a.score or 0) == 0),
        "platforms": [
            {
                "key": a.dimension.value,
                "name": a.dimension.value,
                "score": a.score,
                "covered": (a.score or 0) > 0,
            }
            for a in non_site_audits
        ],
    }

    latest_run = db.scalars(
        select(MonitoringRun)
        .where(MonitoringRun.workspace_id == ws.id)
        .order_by(MonitoringRun.created_at.desc())
        .limit(1)
    ).first()
    if latest_run is not None:
        ch = db.get(Channel, latest_run.channel_id)
        rec_rows = list(
            db.scalars(
                select(AnswerRecord).where(
                    AnswerRecord.workspace_id == ws.id,
                    AnswerRecord.run_id == latest_run.id,
                    AnswerRecord.is_valid.is_(True),
                )
            ).all()
        )
        rec_ids = [r.id for r in rec_rows]
        cits = (
            list(
                db.scalars(
                    select(Citation).where(
                        Citation.workspace_id == ws.id,
                        Citation.answer_record_id.in_(rec_ids),
                    )
                ).all()
            )
            if rec_ids
            else []
        )
        ch_params = dict((ch.params_json or {}) if ch else {})
        ch_key = str(ch_params.get("channel_key") or (ch.provider if ch else ""))
        ch_name = str(ch_params.get("name") or (f"{ch.provider}/{ch.model_id}" if ch else ""))
        ai_probe: dict[str, Any] = {
            "ran": len(rec_rows) > 0,
            "status": latest_run.status.value,
            "run_id": latest_run.id,
            "channel_key": ch_key,
            "channel_name": ch_name,
            "model_id": ch.model_id if ch else "",
            "question_count": len(rec_rows),
            "citation_count": len(cits),
            "citation_capable": None,
            "actual_cost_cny": round(float(latest_run.actual_cost_cny or 0.0), 4),
            "finished_at": (latest_run.updated_at or latest_run.created_at).isoformat(),
            "message": "",
        }
        try:
            from app.core.config import get_config_bundle

            matched_ch = next(
                (c for c in get_config_bundle().channels.channels if c.channel_key == ch_key),
                None,
            )
            if matched_ch is not None:
                ai_probe["citation_capable"] = channel_returns_citations(matched_ch)
        except Exception:
            pass
    else:
        ai_probe = {
            "ran": False,
            "status": "not_measured",
            "message": "尚未运行 AI 实测。",
        }

    all_cits = list(
        db.scalars(select(Citation).where(Citation.workspace_id == ws.id).limit(500)).all()
    )
    cit_domains = {
        str(c.domain or urlparse(c.final_url or c.normalized_url or c.raw_url or "").netloc).lower().removeprefix("www.")
        for c in all_cits
        if c.domain or c.final_url or c.normalized_url or c.raw_url
    }
    has_any_measurement = bool(site_audit or non_site_audits or latest_run)
    return {
        "workspace_id": ws.id,
        "company_name": ws.name,
        "website_url": website_url,
        "status": "measured" if has_any_measurement else "not_measured",
        "generated_at": (
            (latest_run.updated_at or latest_run.created_at).isoformat()
            if latest_run
            else (audits[0].created_at.isoformat() if audits else None)
        ),
        "core_products": core_products,
        "site_crawl": site_crawl,
        "platform_probe": platform_probe,
        "ai_probe": ai_probe,
        "competitors": competitors,
        "keywords": keywords,
        "blue_ocean_cards": blue_ocean_cards,
        "citation_map": {
            "total_citations": len(all_cits),
            "unique_domains": len(cit_domains),
        },
        "stats": {
            "crawled_pages": crawled_pages_count,
            "facts_created": fact_count,
            "platforms_probed": platform_probe["total_probed"],
            "platforms_covered": platform_probe["covered_count"],
            "competitors_created": len(competitors),
            "keywords_created": len(keywords),
            "blue_ocean_count": len(blue_ocean_cards),
            "cited_domains": len(cit_domains),
        },
    }


def convert_presales_to_official(db: Session, workspace_id: str) -> dict[str, Any]:
    """一键转正式工作台：基于 21 张正规表已有记录升级工作区状态。"""
    from sqlalchemy import select
    from app.db.models import Entity, EntityRole, Question

    ws = workspace_service.get_workspace(db, workspace_id)
    ws.tier = WorkspaceTier.MANAGED
    cfg = dict(ws.whitelabel_config or {})

    merged_products = list((ws.exclusive_scope or {}).get("products") or [])
    existing_comps = list(
        db.scalars(
            select(Entity.id).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.COMPETITOR)
        ).all()
    )
    existing_qs = list(
        db.scalars(select(Question.id).where(Question.workspace_id == ws.id)).all()
    )

    cfg["is_presales"] = False
    cfg["client_portal_enabled"] = True
    cfg["client_portal_enabled_at"] = datetime.now(timezone.utc).isoformat()
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "tier": ws.tier.value,
        "client_portal_enabled": True,
        "inherited_products": len(merged_products),
        "inherited_competitors": len(existing_comps),
        "inherited_keywords": len(existing_qs),
    }
