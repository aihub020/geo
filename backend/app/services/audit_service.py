"""全网 6 维体检、脱敏询盘导入、内部获客流程诊断与诊断清单导出服务。

严格遵循：
- 多租户硬隔离：所有 `presence_audits` 与 `inquiries` 查询均强制校验并过滤 `workspace_id`；
- 询盘入库强制脱敏：绝不将手机号、邮箱、人名、客户企业名明文落库；
- 全部问题码、扣分与 SLA 阈值均读取 `config/audit_rules.yaml` 与 `config/settings.yaml`。
"""

from __future__ import annotations

from datetime import UTC, datetime
import csv
import io
import re
from statistics import median
from typing import Any, Literal

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AuditRuleItem, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AuditDimension,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    Inquiry,
    PresenceAudit,
    Workspace,
)
from app.providers.crawl.website_auditor import (
    PageFetcher,
    extract_competitor_page_markdown,
    run_website_audit,
)
from app.providers.search.searxng_client import SearchTransport, auto_probe_presence_via_searxng
from app.services.inquiry_masker import (
    extract_questions_from_masked_text,
    mask_inquiry_text,
    parse_inquiry_csv,
)
from app.services.workspace_service import get_workspace

TEMPLATES_DIR = resolve_project_path("backend/app/templates")

DIMENSION_LABELS: dict[AuditDimension, str] = {
    AuditDimension.WEBSITE: "官网技术与 AI 可抓取性",
    AuditDimension.SEO: "搜索引擎收录与品牌词",
    AuditDimension.B2B: "高权重 B2B 平台入驻",
    AuditDimension.WIKI: "百科与权威名录词条",
    AuditDimension.REGISTRY: "工商信息与官方口径一致",
    AuditDimension.SOCIAL: "官方自媒体内容矩阵",
    AuditDimension.PROCESS: "内部获客与跟进流程",
}

SEVERITY_ORDER: dict[str, int] = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


def _rules_by_code() -> dict[str, AuditRuleItem]:
    return {r.code: r for r in get_config_bundle().audit_rules.rules}


def _build_issue(
    rule: AuditRuleItem,
    evidence: str,
    affected_urls: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "code": rule.code,
        "dimension": rule.dimension,
        "severity": rule.severity,
        "title": rule.title,
        "business_impact": rule.business_impact,
        "deduction": rule.deduction,
        "recommendation": rule.recommendation,
        "evidence": evidence,
        "affected_urls": affected_urls or [],
    }


def _parse_evidence_urls(raw_urls: Any, fallback_url: str | None = None) -> list[str]:
    urls: list[str] = []
    if isinstance(raw_urls, list):
        candidates = [str(u).strip() for u in raw_urls]
    elif isinstance(raw_urls, str):
        candidates = [part.strip() for part in re.split(r"[\n,;，；]+", raw_urls)]
    else:
        candidates = []
    for item in [*candidates, fallback_url or ""]:
        cleaned = item.strip()
        if cleaned and cleaned not in urls:
            urls.append(cleaned)
    return urls


def _collect_verified_fact_terms(db: Session, workspace_id: str) -> list[str]:
    terms: list[str] = []
    self_entity = db.scalar(
        select(Entity).where(
            Entity.workspace_id == workspace_id,
            Entity.role == EntityRole.SELF,
        )
    )
    if self_entity:
        terms.append(self_entity.name)
        terms.extend(self_entity.aliases)

    facts = db.scalars(
        select(FactCard).where(
            FactCard.workspace_id == workspace_id,
            FactCard.status.in_([FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED]),
        )
    ).all()
    for fact in facts:
        if fact.subject:
            terms.append(fact.subject)
        if fact.category in {"certification", "company_profile"} and fact.raw_value:
            terms.append(fact.raw_value)
    return list(dict.fromkeys(t.strip() for t in terms if t and t.strip()))


def _evaluate_non_website_audit(
    db: Session,
    ws: Workspace,
    dimension: AuditDimension,
    target_url: str | None,
    metrics: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any], float]:
    bundle = get_config_bundle()
    rules = _rules_by_code()
    thresholds = bundle.audit_rules.thresholds
    pack = bundle.industry_packs.get(ws.industry_pack)
    issues: list[dict[str, Any]] = []
    evidence_urls = _parse_evidence_urls(metrics.get("evidence_urls"), fallback_url=target_url)
    consistency: dict[str, Any] = {"metrics_snapshot": metrics, "evidence_urls": evidence_urls}

    if dimension == AuditDimension.SEO:
        indexed_pages = int(metrics.get("indexed_pages", 0) or 0)
        brand_indexed = bool(metrics.get("brand_indexed", False))
        if (not brand_indexed) or indexed_pages < thresholds.min_seo_indexed_pages:
            issues.append(
                _build_issue(
                    rules["SEO_LOW_BRAND_COVERAGE"],
                    f"品牌首页收录：{'是' if brand_indexed else '否'}，当前收录 {indexed_pages} 页（行业健康线 ≥ {thresholds.min_seo_indexed_pages} 页）",
                    affected_urls=evidence_urls,
                )
            )
        if bool(metrics.get("has_negative_serp", False)):
            issues.append(
                _build_issue(
                    rules["SEO_NEGATIVE_SERP"],
                    str(metrics.get("negative_note") or "搜索结果首页出现负面或同名混淆链接"),
                    affected_urls=evidence_urls,
                )
            )

    elif dimension == AuditDimension.B2B:
        registered = {str(d).strip().lower() for d in metrics.get("registered_domains", []) if str(d).strip()}
        high_b2b = [p for p in (pack.platforms.b2b if pack else []) if p.priority == "high"]
        missing_high = [p.name for p in high_b2b if p.domain.lower() not in registered]
        missing_urls = [f"https://{p.domain}" for p in high_b2b if p.domain.lower() not in registered]
        consistency["high_priority_b2b_total"] = len(high_b2b)
        consistency["missing_high_priority_platforms"] = missing_high
        if missing_high:
            issues.append(
                _build_issue(
                    rules["B2B_MISSING_HIGH_PRIORITY"],
                    f"尚未覆盖高权重 B2B 平台：{', '.join(missing_high)}",
                    affected_urls=evidence_urls or missing_urls,
                )
            )
        if bool(metrics.get("has_fact_conflict", False)):
            issues.append(
                _build_issue(
                    rules["B2B_FACT_INCONSISTENT"],
                    str(metrics.get("conflict_note") or "平台展示参数或资质与已核验事实卡不一致"),
                    affected_urls=evidence_urls,
                )
            )

    elif dimension == AuditDimension.WIKI:
        if not bool(metrics.get("has_wiki_entry", False)):
            issues.append(
                _build_issue(
                    rules["WIKI_MISSING_ENTRY"],
                    "百度百科及主流行业百科未检索到企业词条",
                    affected_urls=evidence_urls,
                )
            )
        elif bool(metrics.get("is_outdated", False)):
            issues.append(
                _build_issue(
                    rules["WIKI_OUTDATED_INFO"],
                    "百科词条年份、产品牌号或资质信息未同步最新事实卡",
                    affected_urls=evidence_urls,
                )
            )

    elif dimension == AuditDimension.REGISTRY:
        if not bool(metrics.get("is_consistent_with_facts", True)):
            issues.append(
                _build_issue(
                    rules["REGISTRY_INCONSISTENT"],
                    str(metrics.get("inconsistency_note") or "企查查/天眼查经营范围、官网或简介与事实卡不一致"),
                    affected_urls=evidence_urls,
                )
            )

    elif dimension == AuditDimension.SOCIAL:
        if not bool(metrics.get("has_official_social", False)):
            issues.append(
                _build_issue(
                    rules["SOCIAL_MISSING_OFFICIAL"],
                    "未开通企业官方微信公众号或知乎机构号",
                    affected_urls=evidence_urls,
                )
            )
        else:
            posts = int(metrics.get("monthly_posts", 0) or 0)
            if posts < thresholds.min_social_monthly_posts:
                issues.append(
                    _build_issue(
                        rules["SOCIAL_LOW_FREQUENCY"],
                        f"近月更新 {posts} 篇，低于建议标准 {thresholds.min_social_monthly_posts} 篇/月",
                        affected_urls=evidence_urls,
                    )
                )

    elif dimension == AuditDimension.PROCESS:
        diag = get_process_diagnosis(db, ws.id)
        avg_resp = metrics.get("avg_first_response_mins", diag["avg_first_response_mins"])
        avg_follow = metrics.get("avg_followup_count", diag["avg_followup_count"])
        tracks_ai = metrics.get("tracks_ai_source", diag["ai_source_count"] > 0)

        if avg_resp is not None and float(avg_resp) > thresholds.first_response_sla_mins:
            issues.append(
                _build_issue(
                    rules["PROCESS_SLOW_FIRST_RESPONSE"],
                    f"平均首次响应 {float(avg_resp):.1f} 分钟 > SLA 阈值 {thresholds.first_response_sla_mins} 分钟",
                )
            )
        if avg_follow is not None and float(avg_follow) < thresholds.min_followup_target:
            issues.append(
                _build_issue(
                    rules["PROCESS_LOW_FOLLOWUP"],
                    f"平均跟进 {float(avg_follow):.1f} 次 < 建议跟进 {thresholds.min_followup_target} 次",
                )
            )
        if not bool(tracks_ai):
            issues.append(
                _build_issue(
                    rules["PROCESS_NO_AI_SOURCE_TRACKING"],
                    "历史线索中未设置或未采集 AI 搜索渠道来源字段",
                )
            )
        consistency["process_stats"] = diag

    failed_map = {iss["code"]: iss for iss in issues}
    dim_rules = [r for r in bundle.audit_rules.rules if r.dimension == dimension.value]
    check_items: list[dict[str, Any]] = []
    for rule in dim_rules:
        if rule.code in failed_map:
            iss = failed_map[rule.code]
            check_items.append(
                {
                    "code": rule.code,
                    "title": rule.title,
                    "passed": False,
                    "detail": iss["evidence"],
                    "evidence_urls": iss["affected_urls"],
                }
            )
        else:
            check_items.append(
                {
                    "code": rule.code,
                    "title": rule.title,
                    "passed": True,
                    "detail": "本项核查已达标",
                    "evidence_urls": evidence_urls,
                }
            )
    consistency["check_items"] = check_items

    total_deduction = sum(int(i["deduction"]) for i in issues)
    score = float(max(0, min(100, 100 - total_deduction)))
    return issues, consistency, score


def run_audit(
    db: Session,
    workspace_id: str,
    payload: dict[str, Any],
    fetcher: PageFetcher | None = None,
) -> PresenceAudit:
    """执行指定维度的体检或流程诊断并入库 `presence_audits`。"""
    ws = get_workspace(db, workspace_id)
    dimension = AuditDimension(payload["dimension"])
    target_url = (payload.get("target_url") or "").strip() or None
    metrics = payload.get("metrics") or {}

    if dimension == AuditDimension.WEBSITE:
        if not target_url:
            self_entity = db.scalar(
                select(Entity).where(
                    Entity.workspace_id == workspace_id,
                    Entity.role == EntityRole.SELF,
                )
            )
            if self_entity and self_entity.domains:
                target_url = self_entity.domains[0]
        if not target_url:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="官网体检必须提供官网 URL（或先在我方实体中配置主域名）",
                http_status=400,
            )
        fact_terms = _collect_verified_fact_terms(db, workspace_id)
        try:
            web_result = run_website_audit(target_url, verified_fact_terms=fact_terms, fetcher=fetcher)
        except ValueError as exc:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message=str(exc),
                http_status=400,
            ) from exc

        audit = PresenceAudit(
            workspace_id=workspace_id,
            dimension=dimension,
            target_url=web_result.target_url,
            issues_json=web_result.issues,
            consistency_json={
                **web_result.consistency,
                "pages_checked": web_result.pages_checked,
                "ai_bot_status": web_result.ai_bot_status,
                "pages": [p.model_dump() for p in web_result.pages],
                "check_items": web_result.check_items,
            },
            score=web_result.score,
        )
    else:
        issues, consistency, score = _evaluate_non_website_audit(
            db, ws, dimension, target_url, metrics
        )
        audit = PresenceAudit(
            workspace_id=workspace_id,
            dimension=dimension,
            target_url=target_url,
            issues_json=issues,
            consistency_json=consistency,
            score=score,
        )

    db.add(audit)
    db.commit()
    db.refresh(audit)
    return audit


def list_audits(
    db: Session,
    workspace_id: str,
    dimension: AuditDimension | None = None,
) -> dict[str, Any]:
    """查询指定工作区的体检记录与各维度最新评分汇总（强制隔离 workspace_id）。"""
    get_workspace(db, workspace_id)
    stmt = select(PresenceAudit).where(PresenceAudit.workspace_id == workspace_id)
    if dimension is not None:
        stmt = stmt.where(PresenceAudit.dimension == dimension)
    stmt = stmt.order_by(PresenceAudit.created_at.desc())
    records = list(db.scalars(stmt).all())

    all_records = (
        records
        if dimension is None
        else list(
            db.scalars(
                select(PresenceAudit)
                .where(PresenceAudit.workspace_id == workspace_id)
                .order_by(PresenceAudit.created_at.desc())
            ).all()
        )
    )

    latest_by_dim: dict[AuditDimension, PresenceAudit] = {}
    for rec in all_records:
        if rec.dimension not in latest_by_dim:
            latest_by_dim[rec.dimension] = rec

    dimension_summary: list[dict[str, Any]] = []
    scored_values: list[float] = []
    for dim in AuditDimension:
        latest = latest_by_dim.get(dim)
        if latest and latest.score is not None:
            scored_values.append(float(latest.score))
        dimension_summary.append(
            {
                "dimension": dim.value,
                "dimension_label": DIMENSION_LABELS[dim],
                "latest_score": latest.score if latest else None,
                "issue_count": len(latest.issues_json) if latest else 0,
                "target_url": latest.target_url if latest else None,
                "audited_at": latest.created_at.isoformat() if latest else None,
            }
        )

    overall_score = round(sum(scored_values) / len(scored_values), 1) if scored_values else None
    return {
        "audits": records,
        "dimension_summary": dimension_summary,
        "overall_score": overall_score,
    }


from app.services.inquiry_service import (  # noqa: E402
    _parse_occurred_at,
    generate_inquiry_template_csv,
    get_process_diagnosis,
    import_inquiries_batch,
    import_inquiries_csv,
    list_inquiries,
)
from app.services.audit_report_service import (  # noqa: E402
    export_audit_checklist,
    extract_competitor_page_brief,
    run_all_dimensions_audit,
    run_auto_presence_probe,
)
