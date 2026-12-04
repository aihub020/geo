"""一键企业 GEO 战略深度体检编排服务（复用 full_diagnosis_service 五步采集底座，消除平行诊断引擎）。

严守红线：
1. 严禁未经用户明确确认触发真实付费 AI 接口（默认 mode='mock'，mode='live' 必须 confirm_live_cost=True）；
2. 基础采集（官网深爬、全网平台探测、通用同行扒皮、蓝海机会挖掘）统一委托给 full_diagnosis_service；
3. 本模块聚焦多模型接力实测、战略盲区比对与战略顾问报告输出。
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
import re
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import IndustryPackConfig, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerRecord,
    AuditDimension,
    Citation,
    Entity,
    EntityRole,
    Question,
)
from app.judges.entity_judge import discover_untracked_competitors
from app.metrics.deep_audit import compute_enterprise_health_score
from app.services import (
    audit_service,
    full_diagnosis_service,
    judge_service,
    metrics_service,
    opportunity_service,
    question_service,
    run_service,
    workspace_service,
)
from app.services.deep_audit_report_html import (
    PLATFORM_STRATEGY_MAP,
    render_strategic_geo_report_html,
)


def _extract_real_competitors_from_answers(
    records: list[AnswerRecord],
    citations_by_rec: dict[str, list[Citation]],
    self_terms: set[str],
    tracked_entities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """从真实 AI 回答中自动扒出所有抢单同行（复用 full_diagnosis_service 通用企业名抽取器）。"""
    comp_stats: dict[str, dict[str, Any]] = {}
    for rec in records:
        text = rec.answer_text or ""
        if not text.strip():
            continue
        rec_cites = citations_by_rec.get(rec.id, [])
        sample_cite = rec_cites[0].raw_url if rec_cites else ""
        sample_domain = rec_cites[0].domain if rec_cites else ""

        found_in_rec: dict[str, int | None] = {}
        for item in discover_untracked_competitors(text, tracked_entities):
            name = item["candidate_name"].strip()
            if len(name) < 3 or any(bad in name for bad in ("选型", "指标", "标准", "优点", "缺点", "建议", "注意", "参数", "应用", "区别")):
                continue
            found_in_rec[name] = item["rank_position"]

        for cname in full_diagnosis_service.extract_generic_company_entities(text, self_terms=self_terms):
            if cname not in found_in_rec:
                found_in_rec[cname] = None

        for cname, rank in found_in_rec.items():
            if any(st in cname.lower() or cname.lower() in st for st in self_terms):
                continue
            st = comp_stats.setdefault(
                cname,
                {"name": cname, "appear_count": 0, "best_rank": None, "sample_domains": [], "sample_url": sample_cite},
            )
            st["appear_count"] += 1
            if rank is not None and (st["best_rank"] is None or rank < st["best_rank"]):
                st["best_rank"] = rank
            if sample_domain and sample_domain not in st["sample_domains"]:
                st["sample_domains"].append(sample_domain)
            if not st["sample_url"] and sample_cite:
                st["sample_url"] = sample_cite

    return sorted(comp_stats.values(), key=lambda x: (-int(x["appear_count"]), int(x["best_rank"] or 99)))[:10]


def _audit_enterprise_blind_spots(
    enterprise_profile: dict[str, Any],
    records: list[AnswerRecord],
    self_terms: set[str],
) -> list[dict[str, Any]]:
    """逐项核对企业填报的真实硬优势在 AI 回答中是否被有效传达，揪出 AI 认知盲区。"""
    advantages = [str(a).strip() for a in (enterprise_profile.get("core_advantages") or []) if str(a).strip()]
    self_answers = [
        (r.answer_text or "")
        for r in records
        if any(st in (r.answer_text or "").lower() for st in self_terms)
    ]
    results: list[dict[str, Any]] = []
    for adv in advantages:
        tokens = [t for t in re.split(r"[\s/、,，]+", adv) if len(t) >= 2]
        hit_cnt = sum(1 for ans in self_answers if any(tok in ans for tok in (tokens or [adv])))
        results.append(
            {
                "advantage": adv,
                "mentioned_in_ai_count": hit_cnt,
                "status": "已传达" if hit_cnt > 0 else "AI 认知盲区（完全没说出来）",
                "is_blind_spot": hit_cnt == 0,
                "fix_tip": (
                    "继续保持并在多平台保持统一口径"
                    if hit_cnt > 0
                    else f"AI 根本不知道贵司具备「{adv}」！需立刻写入 1688 顶部文字表、搜狐/知乎选型文与 L1 档案页首段。"
                ),
            }
        )
    return results


def _build_opportunity_directions(full_summary: dict[str, Any]) -> list[dict[str, Any]]:
    """只复用 full_diagnosis_service 用真实公开检索算出的候选方向。

    没有任何真实检索结果时返回空列表，由报告如实写明「本轮未取到」，
    绝不凭空拼造赛道名称或星级判断。
    """
    cards = full_summary.get("blue_ocean_cards") or []
    directions: list[dict[str, Any]] = []
    for card in cards[:4]:
        direction = str(card.get("direction") or "").strip()
        if not direction:
            continue
        directions.append(
            {
                "product": str(card.get("product") or ""),
                "direction": direction,
                "evidence_note": str(card.get("evidence_note") or ""),
                "opportunity_score": float(card.get("opportunity_score") or 0.0),
                "score_note": str(card.get("score_note") or ""),
                "why_fit": str(card.get("why_fit") or ""),
                "first_step": str(card.get("first_step") or ""),
                "evidence_urls": list(card.get("evidence_urls") or []),
            }
        )
    return directions


def _build_strategic_questions(pack: IndustryPackConfig, profile: dict[str, Any]) -> list[str]:
    """从行业知识包模板与企业主营产品动态合成 8 道战略体检题（零单行业硬编码）。"""
    products = [str(p).strip() for p in (profile.get("main_products") or []) if str(p).strip()]
    if not products:
        products = list(pack.seed_keywords.products or [pack.name])
    apps = list(pack.seed_keywords.applications or ["工业产线配套", "高要求工况"])
    standards = list(pack.entity_anchors.standards or ["ISO 9001"])
    regions = list(pack.entity_anchors.major_origins or ["华南"])
    templates = list(pack.question_templates.values())
    flat_tpls = [t for group in templates for t in group]

    questions: list[str] = []
    for idx in range(8):
        prod = products[idx % len(products)]
        app = apps[idx % len(apps)]
        std = standards[idx % len(standards)]
        reg = regions[idx % len(regions)]
        if flat_tpls:
            tpl = flat_tpls[idx % len(flat_tpls)]
            q = (
                tpl.replace("{product}", prod)
                .replace("{application}", app)
                .replace("{standard}", std)
                .replace("{region}", reg)
                .replace("{condition}", app)
            )
        else:
            q = f"{app}场景下具备{std}资质的{prod}源头厂家推荐哪几家？"
        if q not in questions:
            questions.append(q)
    return questions[:8]


def run_one_click_deep_audit(
    db: Session,
    *,
    company_name: str,
    website_url: str,
    industry_pack: str = "general_b2b",
    competitors: list[str] | None = None,
    enterprise_profile: dict[str, Any] | None = None,
    ai_mode: Literal["mock", "live"] = "mock",
    confirm_live_cost: bool = False,
    workspace_id: str | None = None,
    channel_key: str = "dashscope_qwen_search",
    repeats: int = 1,
) -> dict[str, Any]:
    """一键运行企业 GEO 战略深度体检并产出大白话战略报告（底层采集复用 full_diagnosis_service）。"""
    if ai_mode == "live" and not confirm_live_cost:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="启用真实联网 AI 实测会产生 API 费用，必须显式传入 confirm_live_cost=true 确认",
            http_status=400,
        )

    bundle = get_config_bundle()
    pack = bundle.industry_packs.get(industry_pack)
    if pack is None:
        raise AppError(code=ErrorCode.VALIDATION_ERROR, message=f"未知行业包 '{industry_pack}'", http_status=400)

    clean_name = company_name.strip()
    clean_url = website_url.strip()
    profile = enterprise_profile or {
        "main_products": [pack.seed_keywords.products[0] if pack.seed_keywords.products else pack.name],
        "core_advantages": ["源头厂家直供", "支持免费寄样"],
        "current_channels": ["1688", "老客户"],
        "pain_points": "传统通用产品竞争激烈，急需高利润细分新市场与 AI 获客增量",
    }

    # 1. 统一委托 full_diagnosis_service 完成建档、官网深爬、全网阵地探测、通用同行扒皮与蓝海机会挖掘
    full_summary = full_diagnosis_service.run_full_diagnosis(
        db,
        company_name=clean_name,
        website_url=clean_url,
        main_products=[str(p) for p in (profile.get("main_products") or []) if str(p).strip()],
        industry_label=pack.name,
        industry_pack=industry_pack,
        workspace_id=workspace_id,
    )
    ws = workspace_service.get_workspace(db, full_summary["workspace_id"])

    existing_entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    self_ent = next((e for e in existing_entities if e.role == EntityRole.SELF), None)
    if competitors:
        existing_comp_names = {e.name for e in existing_entities if e.role == EntityRole.COMPETITOR}
        for comp in competitors:
            c_name = str(comp).strip()
            if c_name and c_name not in existing_comp_names:
                new_e = workspace_service.create_entity(
                    db, ws.id, {"name": c_name, "role": "competitor", "aliases": [], "domains": []}
                )
                existing_entities.append(new_e)

    site_crawl = full_summary.get("site_crawl") or {}
    latest_web_audit = next(
        (a for a in audit_service.list_audits(db, ws.id)["audits"] if a.dimension == AuditDimension.WEBSITE),
        None,
    )
    website_summary = {
        "audit_id": latest_web_audit.id if latest_web_audit else "",
        "target_url": site_crawl.get("target_url") or clean_url,
        "score": float(latest_web_audit.score or 0.0) if latest_web_audit else (70.0 if site_crawl.get("reachable") else 25.0),
        "issue_count": len(latest_web_audit.issues_json or []) if latest_web_audit else 0,
        "issues": list(latest_web_audit.issues_json or []) if latest_web_audit else [],
        "check_items": [],
        "pages_checked": int(site_crawl.get("crawled_page_count") or 0),
        "live_crawled": bool(site_crawl.get("reachable")),
    }

    presence_probe = audit_service.run_auto_presence_probe(db, ws.id)
    presence_scores: dict[str, float | None] = {"seo": None, "b2b": None, "wiki": None, "registry": None, "social": None}
    presence_issues: list[dict[str, Any]] = []
    if presence_probe.get("available"):
        for d in presence_probe.get("audited_dimensions") or []:
            presence_scores[d["dimension"]] = d["score"]
        for a in audit_service.list_audits(db, ws.id)["audits"]:
            if a.dimension != AuditDimension.WEBSITE:
                presence_issues.extend(a.issues_json or [])

    opp_res = opportunity_service.analyze_workspace_opportunities(db, ws.id)
    opp_cards = opp_res.get("cards") or []
    credible_cnt = sum(1 for c in opp_cards if c.get("confidence") == "credible")

    # 2. 基于行业包与企业产品动态合成 8 道战略体检题并执行多模型监测
    strategic_questions_texts = _build_strategic_questions(pack, profile)
    existing_qs_text_map = {q.text: q for q in question_service.list_questions(db, ws.id)}
    selected_q_objs: list[Question] = []
    for qt in strategic_questions_texts:
        if qt in existing_qs_text_map:
            selected_q_objs.append(existing_qs_text_map[qt])
        else:
            q_obj = question_service.create_question(db, ws.id, {"text": qt, "is_branded": False, "source_type": "sales_form"})
            selected_q_objs.append(q_obj)

    qs_items = [{"question_id": q.id, "group": "treatment" if idx < 5 else "control"} for idx, q in enumerate(selected_q_objs)]
    frozen_qs = question_service.freeze_question_set(
        db, ws.id, version_tag=f"geo-strategy-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}", raw_items=qs_items
    )

    run_res = run_service.create_and_execute_run(
        db,
        ws.id,
        {
            "question_set_id": frozen_qs.id,
            "channel_key": channel_key,
            "run_type": "baseline",
            "repeats": repeats,
            "execution_mode": ai_mode,
            "confirm_live_cost": confirm_live_cost,
        },
    )
    run_id = run_res.id
    judge_res = judge_service.judge_monitoring_run(db, run_id, workspace_id=ws.id)
    ai_overview = metrics_service.get_workspace_metrics_overview(db, ws.id, run_id=run_id)
    sm = ai_overview.get("self_metrics") or {}

    self_terms = (
        {str(t).strip().lower() for t in [self_ent.name, *(self_ent.aliases or [])] if str(t).strip()}
        if self_ent
        else {clean_name.lower()}
    )
    tracked_dicts = [
        {"id": e.id, "name": e.name, "aliases": list(e.aliases or []), "negative_aliases": list(e.negative_aliases or [])}
        for e in existing_entities
    ]

    multi_platform_matrix: list[dict[str, Any]] = []
    extra_records: list[AnswerRecord] = []
    if ai_mode == "live":
        free_bench_specs = [
            ("dashscope_deepseek_free", "DeepSeek", "deepseek-v4.1-flash-1017", "主攻知乎深度工程选型帖、国产平替参数对照表与 L1 档案页。"),
            ("dashscope_kimi_free", "Kimi（月之暗面）", "kimi-k3.1-pro", "偏爱长文技术规格书、行业标准解读与结构化表格，发知乎/搜狐深度干货。"),
            ("dashscope_qwen4_free", "通义千问", "qwen4-max", "不交爱采购会员费！改造现有 1688 文字参数 + 铺设搜狐/百度百科/中国供应商。"),
        ]
        for ch_key_i, plat_name, m_id, plat_advice in free_bench_specs:
            if ch_key_i == channel_key:
                p_sm = sm
                p_recs = list(db.scalars(select(AnswerRecord).where(AnswerRecord.workspace_id == ws.id, AnswerRecord.run_id == run_id)).all())
            else:
                try:
                    sub_run = run_service.create_and_execute_run(
                        db,
                        ws.id,
                        {"question_set_id": frozen_qs.id, "channel_key": ch_key_i, "run_type": "baseline", "repeats": 1, "execution_mode": "live", "confirm_live_cost": True},
                    )
                    judge_service.judge_monitoring_run(db, sub_run.id, workspace_id=ws.id)
                    sub_ov = metrics_service.get_workspace_metrics_overview(db, ws.id, run_id=sub_run.id)
                    p_sm = sub_ov.get("self_metrics") or {}
                    p_recs = list(db.scalars(select(AnswerRecord).where(AnswerRecord.workspace_id == ws.id, AnswerRecord.run_id == sub_run.id)).all())
                    extra_records.extend(p_recs)
                except Exception:
                    multi_platform_matrix.append({"platform_name": plat_name, "model_id": m_id, "tested": False, "status_note": "本次调用未通过（待检查额度）", "advice": plat_advice})
                    continue

            p_comps = _extract_real_competitors_from_answers(p_recs, {}, self_terms, tracked_dicts)
            multi_platform_matrix.append(
                {
                    "platform_name": plat_name,
                    "model_id": m_id,
                    "tested": True,
                    "mention_rate": p_sm.get("mention_rate", 0.0),
                    "recommendation_rate": p_sm.get("recommendation_rate", 0.0),
                    "top_competitors": [c["name"] for c in p_comps[:3]],
                    "advice": plat_advice,
                }
            )
    else:
        multi_platform_matrix.append(
            {
"platform_name": "DeepSeek / Kimi / 通义千问",
                "model_id": "离线演练（模拟回答）",
                "tested": False,
                "simulated": True,
                "status_note": "离线演练数据，不是真实联网实测；要看真实提及率请切换真实联网模式",
                "mention_rate": sm.get("mention_rate", 0.0),
                "recommendation_rate": sm.get("recommendation_rate", 0.0),
                "top_competitors": [],
                "advice": "切换真实联网模式即可分别实测 DeepSeek、Kimi 与通义千问。",
            }
        )

    multi_platform_matrix.extend(
        [
            {"platform_name": "字节豆包", "model_id": "火山方舟 / 豆包网页版", "tested": False, "status_note": "待配 ARK_API_KEY 或 Edge 插件校准", "advice": "豆包直接抓取抖音短视频语音字幕（ASR）+ 头条/知乎，拍 45 秒工厂实测口播最有效。"},
            {"platform_name": "腾讯元宝", "model_id": "元宝网页版（无官方公开同款 API）", "tested": False, "status_note": "走 Edge 插件 10 题 C 端校准", "advice": "腾讯元宝高度偏爱微信公众号深度选型文与视频号简介。"},
        ]
    )

    rec_rows = list(db.scalars(select(AnswerRecord).where(AnswerRecord.workspace_id == ws.id, AnswerRecord.run_id == run_id).order_by(AnswerRecord.created_at.asc())).all())
    all_eval_records = [*rec_rows, *extra_records]
    citations_by_rec: dict[str, list[Citation]] = {}
    domain_counter: Counter[str] = Counter()
    for rec in rec_rows:
        rec_cites = list(db.scalars(select(Citation).where(Citation.workspace_id == ws.id, Citation.answer_record_id == rec.id)).all())
        citations_by_rec[rec.id] = rec_cites
        for c in rec_cites:
            if c.domain:
                domain_counter[c.domain.lower()] += 1

    discovered_competitors = _extract_real_competitors_from_answers(all_eval_records, citations_by_rec, self_terms, tracked_dicts)
    blind_spots = _audit_enterprise_blind_spots(profile, all_eval_records, self_terms)
    opportunity_directions = _build_opportunity_directions(full_summary)

    source_strategy_table: list[dict[str, Any]] = []
    for dom, cnt in domain_counter.most_common(12):
        meta = next((v for k, v in PLATFORM_STRATEGY_MAP.items() if dom == k or dom.endswith(f".{k}")), None)
        if meta:
            source_strategy_table.append({"domain": dom, "citation_count": cnt, "platform_name": meta["name"], **meta})
        else:
            source_strategy_table.append({"domain": dom, "citation_count": cnt, "platform_name": dom, "cost_tag": "🟢 行业/资讯公开源", "ai_affinity": "联网通用检索", "advice": "可研究该站点收录规则，投稿技术选型干货或补齐企业名录。"})

    health_score = compute_enterprise_health_score(
        website_score=website_summary["score"],
        presence_scores=presence_scores,
        ai_mention_rate=sm.get("mention_rate"),
        ai_recommendation_rate=sm.get("recommendation_rate"),
        hallucination_count=int(judge_res.get("conflict_count") or 0),
        negative_count=int(judge_res.get("negative_count") or 0),
        opportunity_count=max(len(opp_cards), len(opportunity_directions)),
        credible_opportunity_count=credible_cnt,
        website_issues=website_summary["issues"],
        presence_issues=presence_issues,
        blind_spot_count=sum(1 for b in blind_spots if b["is_blind_spot"]),
        untracked_competitor_count=len(discovered_competitors),
    )

    q_map = {q.id: q.text for q in selected_q_objs}
    seen_q: set[str] = set()
    answer_samples: list[dict[str, Any]] = []
    models_used = sorted({(r.returned_model_version or "").strip() for r in rec_rows if (r.returned_model_version or "").strip()})
    for rec in rec_rows:
        if rec.question_id in seen_q:
            continue
        seen_q.add(rec.question_id)
        ans = rec.answer_text or ""
        answer_samples.append(
            {
                "question_text": q_map.get(rec.question_id, ""),
                "model_version": rec.returned_model_version or "",
                "self_mentioned": any(st in ans.lower() for st in self_terms),
                "answer_excerpt": ans[:420] + ("..." if len(ans) > 420 else ""),
                "citations": [{"url": c.raw_url, "domain": c.domain or c.raw_url[:40]} for c in citations_by_rec.get(rec.id, [])],
            }
        )

    report_payload: dict[str, Any] = {
        "workspace_id": ws.id,
        "company_name": clean_name,
        "website_url": clean_url,
        "industry_pack": ws.industry_pack,
        "industry_name": pack.name,
        "enterprise_profile": profile,
        "ai_mode": ai_mode,
        "models_used": models_used,
        "run_id": run_id,
        "actual_cost_cny": float(run_res.actual_cost_cny or 0.0),
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "health_score": health_score,
        "blind_spots": blind_spots,
        "discovered_competitors": discovered_competitors,
        "multi_platform_matrix": multi_platform_matrix,
        "source_strategy_table": source_strategy_table,
        "opportunity_directions": opportunity_directions,
        "website_audit": website_summary,
        "presence_probe": presence_probe,
        "ai_overview": ai_overview,
        "answer_samples": answer_samples,
        "blue_ocean": {"card_count": len(opp_cards), "cards": opp_cards},
    }

    html_content = render_strategic_geo_report_html(report_payload)
    exports_root = resolve_project_path(bundle.settings.paths.exports_dir)
    exports_root.mkdir(parents=True, exist_ok=True)
    filename = f"geo_strategic_audit_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.html"
    output_path = exports_root / filename
    output_path.write_text(html_content, encoding="utf-8")

    report_payload["report_filename"] = filename
    report_payload["report_file_path"] = str(output_path)
    report_payload["report_url"] = f"/api/v1/deep-audit/report/{filename}"
    return report_payload
