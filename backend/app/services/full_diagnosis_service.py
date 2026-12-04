"""一键全网深度诊断 5 步真实采集流水线（编排门面，子模块严格 <= 500 行）。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.core.runtime_log import LEVEL_INFO, LEVEL_WARN, record_event
from app.db.models import (
    AnswerRecord,
    BuyerRole,
    Entity,
    EntityRole,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSourceType,
    Workspace,
    WorkspaceTier,
)
from app.providers.crawl.website_auditor import PageFetcher
from app.providers.search.direct_web_searcher import SmartSearchClient
from app.providers.search.searxng_client import SearchTransport
from app.services import data_hygiene_service, workspace_service
from app.services.buyer_question_miner import (
    SuggestFetcher,
    _dedupe_product_root,
    _default_suggest_fetch,
    _infer_intent_and_role,
    fetch_free_buyer_qa_questions as _fetch_searxng_troubleshooting_titles,
    mine_real_purchase_keywords,
)
from app.services.diagnosis_competitor_discovery import (
    _dynamic_bad_entity_names,
    _extract_main_domain,
    build_citation_map,
    discover_dynamic_blue_ocean_opportunities,
    discover_real_competitors_generic,
    dissect_competitor_page,
    extract_generic_company_entities,
)
from app.services.diagnosis_persistence import (
    _ensure_crawl_source_doc,
    persist_presence_audits,
    persist_site_crawl_facts,
)
from app.services.diagnosis_platform_probe import (
    _probe_single_platform_searxng,
    load_platforms_catalog,
    probe_all_platforms_real,
    save_platforms_catalog,
)
from app.services.diagnosis_site_crawler import crawl_official_site_deep
from app.services.diagnosis_site_quality import (
    _classify_link_section,
    _clean_text,
    _extract_clean_page_text,
    _fetch_with_scheme_fallback,
    _is_seo_stuffed_intro,
    _llm_refine_site_facts_and_defects,
    _scan_page_content_defects,
    is_valid_spec_row,
)

def run_full_diagnosis(
    db: Session,
    *,
    company_name: str = "",
    website_url: str = "",
    main_products: list[str] | None = None,
    industry_label: str = "",
    industry_pack: str = "general_b2b",
    workspace_id: str | None = None,
    enabled_platform_keys: list[str] | None = None,
    max_site_pages: int = 20,
    fetcher: PageFetcher | None = None,
    search_client: SearchTransport | None = None,
    suggest_fetcher: SuggestFetcher | None = None,
    on_progress: Any | None = None,
) -> dict[str, Any]:
    """统一编排入口：POST /api/v1/workspaces/full-diagnosis 及 /{id}/deep-crawl。

    on_progress 为可选进度回调，后台异步任务用它向前端播报真实阶段进度。
    """

    def _report_progress(phase: str, pct: float, message: str) -> None:
        if on_progress is not None:
            on_progress({"phase": phase, "progress_pct": pct, "message": message})
    if workspace_id:
        ws = workspace_service.get_workspace(db, workspace_id)
        clean_name = company_name.strip() or ws.name
        resolved_website = website_url.strip() or str((ws.contact_hook or {}).get("website") or "").strip()
    else:
        clean_name = company_name.strip()
        if not clean_name:
            raise AppError(ErrorCode.BAD_REQUEST, "企业名称不能为空")
        resolved_website = website_url.strip()
        target_domain = _extract_main_domain(resolved_website)

        existing_ws: Workspace | None = None
        for candidate in workspace_service.list_workspaces(db):
            # 主体识别去重：「大族激光」「大族激光科技产业集团股份有限公司」视为同一家，
            # 复用已有档案而非新建，杜绝同一主体被录成多条客户档案。
            if data_hygiene_service.is_same_company_entity(candidate.name, clean_name):
                existing_ws = candidate
                break
            cand_site = str((candidate.contact_hook or {}).get("website") or "").strip()
            if target_domain and cand_site and _extract_main_domain(cand_site) == target_domain:
                existing_ws = candidate
                break

        if existing_ws is not None:
            ws = existing_ws
            if not resolved_website:
                resolved_website = str((ws.contact_hook or {}).get("website") or "").strip()
            elif not str((ws.contact_hook or {}).get("website") or "").strip():
                hook = dict(ws.contact_hook or {})
                hook["website"] = resolved_website
                ws.contact_hook = hook
                db.commit()
                db.refresh(ws)
        else:
            ws = workspace_service.create_workspace(
                db,
                {
                    "name": clean_name,
                    "industry_pack": industry_pack or "general_b2b",
                    "tier": WorkspaceTier.AUDIT,
                    "is_exclusive": False,
                    "exclusive_scope": {"products": [p for p in (main_products or []) if p], "regions": []},
                    "contact_hook": {
                        "website": resolved_website,
                        "cta_text": f"联系 {clean_name} 获取小试与选型方案",
                    },
                    "whitelabel_config": {
                        "custom_industry_label": industry_label.strip() or "通用工业制造",
                        "enabled_platforms": enabled_platform_keys or [],
                    },
                },
            )

    _report_progress("prepare", 8.0, "已确认企业档案")

    # 每次重采先自动清理该工作区历史离线演练假样本与误抓脏 FactCard（强制 workspace_id 隔离）
    data_hygiene_service.purge_mock_and_dirty_workspace_data(db, ws.id)

    # 第 1 步：官网全站多内页深爬
    _report_progress("site_crawl", 15.0, "正在读取官网公开信息")
    active_searcher = search_client or SmartSearchClient()
    site_crawl = crawl_official_site_deep(
        resolved_website,
        max_pages=max_site_pages,
        fetcher=fetcher,
    )
    # 抓取成败必须留痕：报告里“企业优势”为空时，用户能在这里看到是官网没连通，而不是我们没说
    record_event(
        LEVEL_INFO if site_crawl.get("reachable") else LEVEL_WARN,
        "full_diagnosis",
        "site_crawl",
        status="ok" if site_crawl.get("reachable") else "not_reachable",
        message=(
            f"官网抓取完成：{site_crawl.get('crawled_page_count', 0)} 个内页，产品 {len(site_crawl.get('products') or [])} 项"
            if site_crawl.get("reachable")
            else ("未填写官网，跳过官网抓取" if not resolved_website else f"官网抓取失败，目标 {site_crawl.get('target_url') or resolved_website} 不可达或无正文")
        ),
        detail={
            "workspace_id": ws.id,
            "target_url": site_crawl.get("target_url") or resolved_website,
            "http_status": (site_crawl.get("whitebox_audit") or {}).get("http_status"),
            "crawled_pages": site_crawl.get("crawled_page_count", 0),
            "products": len(site_crawl.get("products") or []),
        },
    )

    # 合并主营产品词（用户输入优先，官网提取自动补全）
    merged_products: list[str] = []
    for p in [*(main_products or []), *(site_crawl.get("products") or [])]:
        cp = _clean_text(str(p))
        if cp and cp not in merged_products:
            merged_products.append(cp)

    # 确保我方实体存在并更新域名/简介
    self_ent = db.scalar(
        select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.SELF)
    )
    # 同步最新官网抓取摘要，防止前端一直显示建档时的历史旧域名（如旧站 crawl_summary 未覆盖）
    fresh_crawl_summary: dict[str, Any] | None = None
    if site_crawl.get("reachable"):
        first_page = ((site_crawl.get("crawled_pages") or [{}])[0]) or {}
        fresh_crawl_summary = {
            "url": site_crawl.get("target_url") or resolved_website,
            "title": str(first_page.get("title") or ((site_crawl.get("whitebox_audit") or {}).get("page_title") or "")),
            "crawled_pages": int(site_crawl.get("crawled_page_count") or 0),
            "products_count": len(site_crawl.get("products") or []),
            "crawled_at": datetime.now(timezone.utc).isoformat(),
            "engine": "deep_crawl",
        }

    if self_ent is None:
        self_ent = Entity(
            workspace_id=ws.id,
            name=clean_name,
            role=EntityRole.SELF,
            aliases=[clean_name],
            negative_aliases=[],
            domains=[resolved_website] if resolved_website else [],
            anchors={
                "products": merged_products[:10],
                "company_intro": site_crawl.get("company_intro", ""),
                **({"crawl_summary": fresh_crawl_summary} if fresh_crawl_summary else {}),
            },
        )
        db.add(self_ent)
        db.flush()
    else:
        anchors = dict(self_ent.anchors or {})
        anchors["products"] = merged_products[:10]
        if site_crawl.get("company_intro"):
            anchors["company_intro"] = site_crawl["company_intro"]
        if site_crawl.get("b2b_links"):
            anchors["b2b_links"] = site_crawl["b2b_links"]
        if fresh_crawl_summary is not None:
            anchors["crawl_summary"] = fresh_crawl_summary
        self_ent.anchors = anchors
        if resolved_website:
            other_domains = [d for d in (self_ent.domains or []) if d != resolved_website]
            self_ent.domains = [resolved_website, *other_domains]


    facts_created = persist_site_crawl_facts(db, ws.id, clean_name, site_crawl)
    _report_progress("site_crawl_done", 30.0, "官网信息已采集完成")

    # 第 2 步：全网 5 大类 25+ 平台真实探测（无 Docker 自动切免容器原生搜索）
    platform_probe = probe_all_platforms_real(
        company_name=clean_name,
        aliases=list(self_ent.aliases or []),
        core_products=merged_products,
        official_url=resolved_website,
        website_crawl=site_crawl,
        enabled_platform_keys=enabled_platform_keys,
        search_client=active_searcher,
    )
    persist_presence_audits(db, ws.id, site_crawl, platform_probe)
    _report_progress("platform_probe", 50.0, "公开平台探测完成")

    # 第 3 步：跨行业通用真实同行发现与入库
    self_terms = {clean_name, *(self_ent.aliases or [])}
    existing_answers = list(
        db.scalars(select(AnswerRecord).where(AnswerRecord.workspace_id == ws.id).limit(30)).all()
    )
    competitors = discover_real_competitors_generic(
        core_products=merged_products or [clean_name],
        self_terms=self_terms,
        existing_answers=existing_answers,
        search_client=active_searcher,
        fetcher=fetcher,
    )
    existing_comp_entities = list(
        db.scalars(
            select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.COMPETITOR)
        ).all()
    )
    competitors_created = 0
    for comp in competitors:
        if any(data_hygiene_service.is_same_company_entity(comp["name"], e.name) for e in existing_comp_entities):
            continue
        new_comp = Entity(
            workspace_id=ws.id,
            name=comp["name"],
            role=EntityRole.COMPETITOR,
            aliases=[comp["name"]],
            negative_aliases=[],
            domains=[comp["sample_url"]] if comp["sample_url"] else [],
            anchors={
                "search_top_hits": comp["appear_count"],
                "covered_platforms": len(comp["sample_domains"]),
                "page_dissection": comp["page_dissection"],
            },
        )
        db.add(new_comp)
        existing_comp_entities.append(new_comp)
        competitors_created += 1
    db.flush()
    # 自动合并历史残留的重复同行实体，并对已有 AI 实测记录做零成本本地重判
    dedup_result = data_hygiene_service.deduplicate_workspace_competitors(db, ws.id)
    rejudge_result = data_hygiene_service.rejudge_workspace_answers_locally(db, ws.id)
    _report_progress("competitors", 65.0, "同行信息已整理完成")

    # 第 4 步：真实搜索下拉联想词 + 痛点词挖掘入库（严禁拿公司名当词根）
    kw_products = list(merged_products)
    if not kw_products:
        pack_cfg = get_config_bundle().industry_packs.get(ws.industry_pack)
        if pack_cfg:
            kw_products = list(pack_cfg.seed_keywords.products[:3])
    mined_keywords = mine_real_purchase_keywords(
        company_name=clean_name,
        core_products=kw_products,
        search_hits=platform_probe.get("raw_hits") or [],
        suggest_fetcher=suggest_fetcher,
        search_client=active_searcher,
    )
    existing_q_texts = {
        q.text for q in db.scalars(select(Question).where(Question.workspace_id == ws.id)).all()
    }
    keywords_created = 0
    for kw in mined_keywords:
        ev = str(kw.get("source_evidence") or "").strip()
        if kw["text"] in existing_q_texts or kw["is_rejected"] or not ev:
            continue
        existing_q_texts.add(kw["text"])
        db.add(
            Question(
                workspace_id=ws.id,
                text=kw["text"],
                intent=QuestionIntent(kw["intent"]),
                buyer_role=BuyerRole(kw["buyer_role"]),
                condition=(merged_products[0] if merged_products else clean_name)[:100],
                is_branded=(clean_name in kw["text"]),
                quadrant=QuestionQuadrant(kw["quadrant"]),
                source_type=QuestionSourceType(kw["source_type"]),
                source_evidence=ev,
            )
        )
        keywords_created += 1
    _report_progress("keywords", 80.0, "采购问题已挖掘完成")

    # 第 5 步：基于真实买家需求词 + AI 实测回答无固定头部推荐企业计算蓝海机会卡 + 引用信源逆向图谱
    blue_ocean_cards = discover_dynamic_blue_ocean_opportunities(
        company_name=clean_name,
        core_products=merged_products or [clean_name],
        website_crawl=site_crawl,
        competitors=competitors,
        search_client=active_searcher,
        db=db,
        workspace_id=ws.id,
    )
    citation_map = build_citation_map(
        db,
        ws.id,
        official_url=resolved_website,
        competitors=competitors,
    )
    _report_progress("blue_ocean", 92.0, "市场机会与引用信源已汇总")

    # 持久化最新诊断摘要到 whitelabel_config（不新增表），附带诚实告警与数据透明标签
    now_iso = datetime.now(timezone.utc).isoformat()
    all_ai_answers = list(
        db.scalars(
            select(AnswerRecord.created_at)
            .where(AnswerRecord.workspace_id == ws.id)
            .order_by(AnswerRecord.created_at.desc())
        ).all()
    )
    latest_ai_run_at = all_ai_answers[0].isoformat() if all_ai_answers else None
    data_transparency, honest_warnings = data_hygiene_service.build_diagnosis_transparency_and_warnings(
        now_iso=now_iso,
        site_crawl=site_crawl,
        platform_probe=platform_probe,
        citation_map=citation_map,
        latest_ai_run_at=latest_ai_run_at,
        ai_answer_count=len(all_ai_answers),
    )
    summary = {
        "workspace_id": ws.id,
        "company_name": clean_name,
        "website_url": resolved_website,
        "generated_at": now_iso,
        "core_products": merged_products[:12],
        "site_crawl": {k: v for k, v in site_crawl.items() if k != "whitebox_audit"},
        "platform_probe": {k: v for k, v in platform_probe.items() if k != "raw_hits"},
        "competitors": competitors,
        "keywords": mined_keywords,
        "blue_ocean_cards": blue_ocean_cards,
        "citation_map": citation_map,
        "data_transparency": data_transparency,
        "warnings": honest_warnings,
        "hygiene_summary": {
            "competitor_dedup": dedup_result,
            "local_rejudge": rejudge_result,
        },
        "stats": {
            "crawled_pages": site_crawl.get("crawled_page_count", 0),
            "facts_created": facts_created,
            "platforms_probed": platform_probe["total_probed"],
            "platforms_covered": platform_probe["covered_count"],
            "competitors_created": competitors_created,
            "keywords_created": keywords_created,
            "blue_ocean_count": len(blue_ocean_cards),
            "cited_domains": citation_map["unique_domains"],
            "warning_count": len(honest_warnings),
        },
    }
    db.commit()
    db.refresh(ws)
    _report_progress("diagnosis_done", 96.0, "诊断数据已汇总完成")
    return summary
