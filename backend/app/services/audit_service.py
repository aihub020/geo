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


def _parse_occurred_at(raw_dt: str | None) -> datetime:
    cleaned = (raw_dt or "").strip()
    if not cleaned:
        return datetime.now(UTC)
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y/%m/%d",
    ):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
    except ValueError:
        return datetime.now(UTC)


def import_inquiries_batch(
    db: Session,
    workspace_id: str,
    rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """批量导入客户询盘并在入库前执行强制 PII 脱敏。"""
    get_workspace(db, workspace_id)
    if not rows:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="未识别到有效的询盘记录行，请检查内容或 CSV 表头（至少包含 text/询盘内容 列）",
            http_status=400,
        )

    masking_cfg = get_config_bundle().audit_rules.masking
    total_stats = {"phone": 0, "email": 0, "social": 0, "person": 0, "company": 0}
    created_items: list[Inquiry] = []

    for row in rows:
        raw_text = str(row.get("text") or "").strip()
        if not raw_text:
            continue

        extra_names = [str(row["contact_name"]).strip()] if row.get("contact_name") else []
        extra_companies = [str(row["company_name"]).strip()] if row.get("company_name") else []
        masked_text, stats = mask_inquiry_text(
            raw_text,
            extra_names=extra_names,
            extra_companies=extra_companies,
            masking_cfg=masking_cfg,
        )
        # 若 CSV 独立列中的手机/邮箱恰好以变体出现在文本中，再兜底替换一次
        for col_key, placeholder, stat_key in (
            ("phone", masking_cfg.phone_placeholder, "phone"),
            ("email", masking_cfg.email_placeholder, "email"),
        ):
            raw_secret = str(row.get(col_key) or "").strip()
            if raw_secret and raw_secret in masked_text:
                masked_text = masked_text.replace(raw_secret, placeholder)
                stats[stat_key] += 1

        for k, v in stats.items():
            total_stats[k] += v

        extracted_qs = extract_questions_from_masked_text(masked_text)
        source_ai_val = (str(row.get("source_ai")).strip() if row.get("source_ai") else None) or None

        inquiry = Inquiry(
            workspace_id=workspace_id,
            channel=str(row.get("channel") or "未知渠道").strip()[:64],
            occurred_at=_parse_occurred_at(row.get("occurred_at")),
            masked_text=masked_text,
            extracted_questions=extracted_qs,
            first_response_mins=row.get("first_response_mins"),
            followup_count=int(row.get("followup_count") or 0),
            is_converted=bool(row.get("is_converted", False)),
            source_ai=source_ai_val[:64] if source_ai_val else None,
        )
        db.add(inquiry)
        created_items.append(inquiry)

    if not created_items:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="所有询盘内容均为空，未写入任何记录",
            http_status=400,
        )

    db.commit()
    for item in created_items:
        db.refresh(item)

    return {
        "imported_count": len(created_items),
        "masking_stats": total_stats,
        "items": created_items,
    }


def generate_inquiry_template_csv() -> bytes:
    """生成带 UTF-8-BOM 的标准询盘模板 CSV（Excel 直接双击打开不乱码）。"""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "渠道",
            "咨询时间",
            "询盘内容",
            "联系人",
            "公司",
            "手机",
            "邮箱",
            "首次响应分钟",
            "跟进次数",
            "是否成交",
            "AI来源",
        ]
    )
    writer.writerow(
        [
            "官网表单",
            "2026-11-20 10:30",
            "请问啤酒过滤用 CD-300 硅藻土助滤剂一吨多少钱？有没有食品级检测报告？",
            "示例联系人",
            "示例采购有限公司",
            "13800000000",
            "buyer@example.com",
            "15",
            "3",
            "是",
            "豆包",
        ]
    )
    writer.writerow(
        [
            "百度爱采购",
            "2026-11-21 14:20",
            "化工树脂过滤出现滤液浑浊怎么办？需要多少目数的煅烧硅藻土？",
            "示例经理",
            "示例化工材料厂",
            "13900000000",
            "chem@example.com",
            "48",
            "1",
            "否",
            "",
        ]
    )
    return buf.getvalue().encode("utf-8-sig")


def import_inquiries_csv(
    db: Session,
    workspace_id: str,
    content_bytes: bytes,
) -> dict[str, Any]:
    """解析 CSV 字节流并强制脱敏入库。"""
    get_workspace(db, workspace_id)
    if not content_bytes:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="上传的 CSV 文件为空",
            http_status=400,
        )
    rows = parse_inquiry_csv(content_bytes)
    return import_inquiries_batch(db, workspace_id, rows)


def list_inquiries(db: Session, workspace_id: str) -> list[Inquiry]:
    """查询指定工作区已脱敏的询盘列表。"""
    get_workspace(db, workspace_id)
    return list(
        db.scalars(
            select(Inquiry)
            .where(Inquiry.workspace_id == workspace_id)
            .order_by(Inquiry.occurred_at.desc())
        ).all()
    )


def get_process_diagnosis(db: Session, workspace_id: str) -> dict[str, Any]:
    """聚合脱敏询盘响应时效、跟进深度、转化率与 AI 渠道占比，生成内部流程诊断结论。"""
    get_workspace(db, workspace_id)
    thresholds = get_config_bundle().audit_rules.thresholds
    inquiries = list_inquiries(db, workspace_id)

    total = len(inquiries)
    channel_dist: dict[str, int] = {}
    ai_dist: dict[str, int] = {}
    resp_mins: list[int] = []
    followups: list[int] = []
    converted_cnt = 0
    ai_cnt = 0
    question_counts: dict[str, int] = {}

    for item in inquiries:
        channel_dist[item.channel] = channel_dist.get(item.channel, 0) + 1
        if item.first_response_mins is not None:
            resp_mins.append(item.first_response_mins)
        followups.append(item.followup_count)
        if item.is_converted:
            converted_cnt += 1
        if item.source_ai:
            ai_cnt += 1
            ai_dist[item.source_ai] = ai_dist.get(item.source_ai, 0) + 1
        for q in item.extracted_questions:
            question_counts[q] = question_counts.get(q, 0) + 1

    sla_target = thresholds.first_response_sla_mins
    sla_breach_count = sum(1 for m in resp_mins if m > sla_target)
    sla_breach_rate = round(sla_breach_count / len(resp_mins), 4) if resp_mins else 0.0
    avg_resp = round(sum(resp_mins) / len(resp_mins), 1) if resp_mins else None
    med_resp = round(float(median(resp_mins)), 1) if resp_mins else None
    avg_followup = round(sum(followups) / total, 1) if total else 0.0
    conversion_rate = round(converted_cnt / total, 4) if total else 0.0
    ai_source_rate = round(ai_cnt / total, 4) if total else 0.0

    recommendations: list[str] = []
    if total == 0:
        recommendations.append("尚未导入历史询盘样本，建议先上传至少 20 条历史询盘 CSV 以诊断真实响应时效与 AI 渠道占比。")
    else:
        if avg_resp is not None and avg_resp > sla_target:
            recommendations.append(
                f"当前平均首次响应时长 {avg_resp} 分钟（超时率 {sla_breach_rate * 100:.1f}%），建议建立 {sla_target} 分钟内首响分配机制并配置自动提醒。"
            )
        if avg_followup < thresholds.min_followup_target:
            recommendations.append(
                f"当前平均跟进仅 {avg_followup} 次（低于 {thresholds.min_followup_target} 次标准），建议沉淀硅藻土选型/样品寄送/指标对比标准化跟进 SOP。"
            )
        if ai_cnt == 0:
            recommendations.append(
                "当前询盘未识别到「AI 搜索渠道」归因记录，强烈建议在官网表单和销售话术中增设『您通过哪个平台/AI 工具了解到我们』字段。"
            )
        else:
            recommendations.append(
                f"已识别到 {ai_cnt} 条 AI 渠道线索（占比 {ai_source_rate * 100:.1f}%），建议将该群体高频采购提问同步冻结至核心考核题库。"
            )

    top_questions = [
        q for q, _ in sorted(question_counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
    ]

    return {
        "workspace_id": workspace_id,
        "total_inquiries": total,
        "channel_distribution": channel_dist,
        "avg_first_response_mins": avg_resp,
        "median_first_response_mins": med_resp,
        "sla_target_mins": sla_target,
        "sla_breach_count": sla_breach_count,
        "sla_breach_rate": sla_breach_rate,
        "avg_followup_count": avg_followup,
        "converted_count": converted_cnt,
        "conversion_rate": conversion_rate,
        "ai_source_count": ai_cnt,
        "ai_source_rate": ai_source_rate,
        "ai_source_breakdown": ai_dist,
        "top_extracted_questions": top_questions,
        "recommendations": recommendations,
    }


def run_all_dimensions_audit(
    db: Session,
    workspace_id: str,
    *,
    website_url: str | None = None,
) -> dict[str, Any]:
    """一键运行全网全部 6 维（官网、SEO、B2B、百科、工商、自媒体、流程）体检并汇总落库。"""
    ws = get_workspace(db, workspace_id)
    audited_dims: list[str] = []

    # 1. 官网体检
    clean_url = (website_url or "").strip()
    if not clean_url:
        self_entity = db.scalar(
            select(Entity).where(
                Entity.workspace_id == workspace_id,
                Entity.role == EntityRole.SELF,
            )
        )
        if self_entity and self_entity.domains:
            clean_url = self_entity.domains[0]

    if clean_url:
        try:
            run_audit(db, workspace_id, {"dimension": AuditDimension.WEBSITE.value, "target_url": clean_url})
            audited_dims.append("website")
        except Exception:
            pass

    # 2. 依次运行其他 6 个维度
    non_web_dims = [
        AuditDimension.SEO,
        AuditDimension.B2B,
        AuditDimension.WIKI,
        AuditDimension.REGISTRY,
        AuditDimension.SOCIAL,
        AuditDimension.PROCESS,
    ]
    for dim in non_web_dims:
        run_audit(db, workspace_id, {"dimension": dim.value, "metrics": {}})
        audited_dims.append(dim.value)

    overview = list_audits(db, workspace_id)
    return {
        "workspace_id": workspace_id,
        "audited_dimensions": audited_dims,
        "overview": overview,
    }


def export_audit_checklist(
    db: Session,
    workspace_id: str,
    export_format: Literal["html", "markdown"] = "html",
) -> dict[str, Any]:
    """导出《网络营销体检与获客流程诊断清单》（HTML / Markdown）。"""
    ws = get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs.get(ws.industry_pack)
    audit_data = list_audits(db, workspace_id)
    diagnosis = get_process_diagnosis(db, workspace_id)

    # 按维度最新体检聚合全网硬伤清单，按严重度排序
    latest_by_dim: dict[AuditDimension, PresenceAudit] = {}
    for rec in audit_data["audits"]:
        if rec.dimension not in latest_by_dim:
            latest_by_dim[rec.dimension] = rec

    merged_issues: list[dict[str, Any]] = []
    for dim, rec in latest_by_dim.items():
        for iss in rec.issues_json:
            merged_issues.append(
                {
                    **iss,
                    "dimension_label": DIMENSION_LABELS.get(dim, dim.value),
                }
            )
    merged_issues.sort(key=lambda item: SEVERITY_ORDER.get(str(item.get("severity")), 9))

    if not latest_by_dim and diagnosis["total_inquiries"] == 0:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="当前工作区尚未执行任何维度体检且未导入询盘，无法导出诊断清单",
            http_status=400,
        )

    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html"]),
    )
    template_name = "audit_checklist.html.j2" if export_format == "html" else "audit_checklist.md.j2"
    template = env.get_template(template_name)

    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S UTC")
    rendered = template.render(
        workspace_name=ws.name,
        industry_pack=ws.industry_pack,
        industry_pack_name=pack.name if pack else ws.industry_pack,
        generated_at=generated_at,
        overall_score=audit_data["overall_score"],
        dimension_summary=audit_data["dimension_summary"],
        issues=merged_issues,
        diagnosis=diagnosis,
    )

    exports_root = resolve_project_path(bundle.settings.paths.exports_dir)
    ws_export_dir = exports_root / workspace_id
    ws_export_dir.mkdir(parents=True, exist_ok=True)
    ext = "html" if export_format == "html" else "md"
    filename = f"audit_checklist_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.{ext}"
    output_path = ws_export_dir / filename
    output_path.write_text(rendered, encoding="utf-8")

    return {
        "workspace_id": workspace_id,
        "workspace_name": ws.name,
        "format": export_format,
        "filename": filename,
        "output_path": str(output_path),
        "issue_count": len(merged_issues),
        "content": rendered,
    }


def run_auto_presence_probe(
    db: Session,
    workspace_id: str,
    *,
    search_client: SearchTransport | None = None,
) -> dict[str, Any]:
    """使用本地 SearXNG 一键自动探测并落库 SEO / B2B / 百科 / 工商 / 自媒体 5 维体检结果（根治 OQ-03）。"""
    ws = get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs.get(ws.industry_pack)
    self_entity = db.scalar(
        select(Entity).where(
            Entity.workspace_id == workspace_id,
            Entity.role == EntityRole.SELF,
        )
    )
    company_name = self_entity.name if self_entity else ws.name
    aliases = list(self_entity.aliases or []) if self_entity else []
    official_domains = list(self_entity.domains or []) if self_entity else []

    probe = auto_probe_presence_via_searxng(
        company_name=company_name,
        aliases=aliases,
        official_domains=official_domains,
        pack=pack,
        client=search_client,
    )
    if not probe.get("available"):
        return {
            "workspace_id": workspace_id,
            "available": False,
            "error": probe.get("error") or "SearXNG 本地容器未启动",
            "audited_dimensions": [],
        }

    saved: list[dict[str, Any]] = []
    for dim_key, dim_metrics in (probe.get("dimensions") or {}).items():
        audit_row = run_audit(
            db,
            workspace_id,
            {"dimension": dim_key, "metrics": dim_metrics},
        )
        saved.append(
            {
                "id": audit_row.id,
                "dimension": audit_row.dimension.value,
                "score": audit_row.score,
                "issue_count": len(audit_row.issues_json or []),
                "evidence_urls": dim_metrics.get("evidence_urls") or [],
            }
        )

    return {
        "workspace_id": workspace_id,
        "available": True,
        "company_name": company_name,
        "total_hits": probe.get("total_hits", 0),
        "audited_dimensions": saved,
    }


def extract_competitor_page_brief(
    db: Session,
    workspace_id: str,
    url: str,
    *,
    fetcher: PageFetcher | None = None,
) -> dict[str, Any]:
    """调用 Crawl4AI 一键剥离竞争对手霸榜网页正文、标题结构与定量指标。"""
    get_workspace(db, workspace_id)
    timeout_s = float(get_config_bundle().settings.crawl.crawl4ai_timeout_s)
    return extract_competitor_page_markdown(url, timeout_s=timeout_s, fetcher=fetcher)
