"""企业知识库模糊词拦截、关联文章过期联动、全网参数冲突缺口核查与客户签收子服务。"""

from __future__ import annotations

import csv
import io
import re
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import FactCard, FactCardStatus, GeneratedAsset
from app.services.fact_doc_service import _get_pack_for_workspace
from app.services.workspace_service import get_workspace

_NUMBER_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?")
_YEAR_TOKEN_RE = re.compile(r"\b(?:19\d{2}|20\d{2})\b")


def check_vague_fact_value(
    category: str,
    raw_value: str,
    subject: str = "",
    attribute: str = "",
) -> None:
    """录入产品参数时自动检测并拦截无具体数字的模糊表述及广告法禁用词（词库读取自 settings.yaml 与 banned_words.txt）。"""
    if category not in {"product_spec", "application"}:
        return
    val = (raw_value or "").strip()
    if not val:
        return
    bundle = get_config_bundle()
    combined = f"{subject} {attribute} {val}"

    banned_hit = next((bw for bw in bundle.banned_words if bw and bw in combined), None)
    if banned_hit:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"检测到广告法绝对化禁用词「{banned_hit}」，请改为客观可核验的技术参数描述",
            http_status=400,
        )

    has_digit = bool(_NUMBER_TOKEN_RE.search(val))
    if has_digit:
        return
    vague_terms = bundle.settings.fact.vague_terms
    hit = next((term for term in vague_terms if term in combined), None)
    if hit:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"检测到无具体数字的模糊表述「{hit}」，请填写具体量化指标、数值区间或可执行标准",
            http_status=400,
        )


def flag_stale_assets_for_fact(db: Session, workspace_id: str, fact_id: str) -> int:
    """当知识库参数或状态变更时，顺着 generated_assets.fact_card_ids 标记关联文章为建议微调。"""
    assets = list(
        db.scalars(
            select(GeneratedAsset).where(GeneratedAsset.workspace_id == workspace_id)
        ).all()
    )
    flagged = 0
    for asset in assets:
        ids = [str(x) for x in (asset.fact_card_ids or [])]
        if fact_id not in ids:
            continue
        report = dict(asset.compliance_report or {})
        stale_ids = [str(x) for x in (report.get("updated_fact_ids") or [])]
        if fact_id not in stale_ids:
            stale_ids.append(fact_id)
        report["stale_fact_warning"] = True
        report["stale_message"] = "资料已更新·建议微调"
        report["updated_fact_ids"] = stale_ids
        asset.compliance_report = report
        flagged += 1
    if flagged:
        db.commit()
    return flagged


def export_facts_csv(db: Session, workspace_id: str) -> str:
    """导出工作区全部知识库事实卡为 UTF-8 CSV 文本。"""
    get_workspace(db, workspace_id)
    rows = list(
        db.scalars(
            select(FactCard)
            .where(FactCard.workspace_id == workspace_id)
            .order_by(FactCard.category.asc(), FactCard.subject.asc())
        ).all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["category", "subject", "attribute", "raw_value", "unit", "expires_at", "status", "source_excerpt"])
    for r in rows:
        writer.writerow([
            r.category,
            r.subject,
            r.attribute,
            r.raw_value,
            r.unit or "",
            r.expires_at.isoformat() if r.expires_at else "",
            r.status.value,
            r.source_excerpt or "",
        ])
    return buf.getvalue()


def import_facts_csv(db: Session, workspace_id: str, csv_text: str) -> dict[str, Any]:
    """批量导入 CSV 事实卡行（自动进行模糊词拦截与单位归一）。"""
    from datetime import date
    from app.services.fact_service import create_fact_card

    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    created = 0
    errors: list[str] = []
    for idx, row in enumerate(reader, start=2):
        try:
            expires_raw = (row.get("expires_at") or "").strip()
            create_fact_card(
                db,
                workspace_id,
                {
                    "category": (row.get("category") or "product_spec").strip(),
                    "subject": (row.get("subject") or "").strip(),
                    "attribute": (row.get("attribute") or "").strip(),
                    "raw_value": (row.get("raw_value") or "").strip(),
                    "unit": (row.get("unit") or "").strip() or None,
                    "expires_at": date.fromisoformat(expires_raw) if expires_raw else None,
                    "source_excerpt": (row.get("source_excerpt") or "CSV批量导入").strip(),
                    "status": FactCardStatus.DRAFT,
                },
            )
            created += 1
        except Exception as exc:
            errors.append(f"第{idx}行: {exc}")
    return {"created_count": created, "error_count": len(errors), "errors": errors[:10]}


def analyze_fact_conflicts_and_gaps(db: Session, workspace_id: str) -> dict[str, Any]:
    """比对官网抓取、上传文档事实卡与外部平台摘要，生成《全网参数冲突与缺口提醒表》。"""
    ws = get_workspace(db, workspace_id)
    pack = _get_pack_for_workspace(ws)
    facts = list(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == workspace_id,
                FactCard.status != FactCardStatus.REJECTED,
            )
        ).all()
    )

    from app.db.models import AuditDimension, PresenceAudit

    audits = list(
        db.scalars(
            select(PresenceAudit)
            .where(PresenceAudit.workspace_id == workspace_id)
            .order_by(PresenceAudit.created_at.desc())
        ).all()
    )
    site_audit = next((a for a in audits if a.dimension == AuditDimension.WEBSITE), None)
    site_metrics = dict((site_audit.metrics_json or {}) if site_audit else {})
    crawled_specs = list(site_metrics.get("spec_rows") or [])
    crawled_pages = list(site_metrics.get("crawled_pages") or [])
    platform_matrix = [
        {
            "name": a.dimension.value,
            "key": a.dimension.value,
            "snippet": " ".join(str(x) for x in (a.issues_json or [])),
            "sample_hits": list((a.metrics_json or {}).get("sample_hits") or []),
        }
        for a in audits
        if a.dimension != AuditDimension.WEBSITE
    ]

    conflicts: list[dict[str, Any]] = []
    gaps: list[dict[str, Any]] = []

    # 1. 比对同对象+同指标多来源数值不一致冲突（按 subject+attribute 分组，避免不同产品型号误报冲突）
    fact_by_subj_attr: dict[tuple[str, str], list[FactCard]] = {}
    fact_by_attr: dict[str, list[FactCard]] = {}
    for f in facts:
        if f.attribute.strip() == "官网主营产品线":
            continue
        subj_key = f.subject.strip().lower()
        attr_key = f.attribute.strip().lower()
        fact_by_subj_attr.setdefault((subj_key, attr_key), []).append(f)
        fact_by_attr.setdefault(attr_key, []).append(f)

    for (_, _), group in fact_by_subj_attr.items():
        distinct_nums = {
            tuple(_NUMBER_TOKEN_RE.findall(item.raw_value))
            for item in group
            if _NUMBER_TOKEN_RE.search(item.raw_value)
        }
        if len(distinct_nums) > 1:
            conflicts.append(
                {
                    "type": "internal_conflict",
                    "severity": "high",
                    "attribute": f"{group[0].subject} · {group[0].attribute}",
                    "detail": f"知识库内「{group[0].subject}」的「{group[0].attribute}」存在多个不一致数值："
                    + " vs ".join(f"{g.raw_value}" for g in group[:3]),
                }
            )

    for row in crawled_specs:
        subj = str(row.get("subject") or "").strip()
        attr = str(row.get("attribute") or "").strip()
        web_val = str(row.get("value") or "").strip()
        if not attr or not web_val:
            continue
        matched_facts = fact_by_subj_attr.get((subj.lower(), attr.lower())) or fact_by_attr.get(attr.lower()) or []
        web_nums = _NUMBER_TOKEN_RE.findall(web_val)
        for mf in matched_facts:
            if subj and mf.subject.strip() and subj.lower() not in mf.subject.strip().lower() and mf.subject.strip().lower() not in subj.lower():
                continue
            fact_nums = _NUMBER_TOKEN_RE.findall(mf.raw_value)
            if web_nums and fact_nums and web_nums != fact_nums:
                conflicts.append(
                    {
                        "type": "website_vs_fact_conflict",
                        "severity": "high",
                        "attribute": f"{mf.subject} · {attr}",
                        "detail": f"官网抓取为「{web_val}」，知识库核验为「{mf.raw_value}」，建议统一口径",
                    }
                )

    # 2. 比对外部平台公开摘要中的年份差异（真实读取 platform_probe.platforms 与 sample_hits）
    fact_years = {
        yr
        for f in facts
        for yr in _YEAR_TOKEN_RE.findall(f.raw_value)
    }
    for plat in platform_matrix:
        hit_texts = [
            f"{h.get('title', '')} {h.get('snippet', '')}"
            for h in (plat.get("sample_hits") or [])
            if isinstance(h, dict)
        ]
        snippet = " ".join(
            [
                str(plat.get("snippet") or ""),
                str(plat.get("summary") or ""),
                str(plat.get("evidence") or ""),
                *hit_texts,
            ]
        )
        plat_years = set(_YEAR_TOKEN_RE.findall(snippet))
        if fact_years and plat_years and not (fact_years & plat_years):
            conflicts.append(
                {
                    "type": "external_platform_year_mismatch",
                    "severity": "medium",
                    "attribute": str(plat.get("name") or plat.get("platform_name") or plat.get("key") or "外部平台"),
                    "detail": f"外部平台公开信息年份 {sorted(plat_years)} 与知识库年份 {sorted(fact_years)} 不一致，建议排查过期简介",
                }
            )

    # 3. 检查行业包核心指标缺口
    existing_attrs = {f.attribute.strip() for f in facts}
    for kp in pack.units.key_parameters:
        aliases = {kp.name, *(kp.aliases or [])}
        if not (existing_attrs & aliases):
            gaps.append(
                {
                    "type": "missing_key_parameter",
                    "severity": "medium",
                    "item": kp.name,
                    "detail": f"行业核心指标「{kp.name}（{kp.canonical_unit}）」尚无已录入参数，AI 选型对比易缺失数据",
                }
            )

    # 4. 检查“官网参数是图片导致爬虫读不到”的盲区
    min_chars = get_config_bundle().audit_rules.thresholds.min_visible_text_chars
    low_text_pages = [p for p in crawled_pages if int(p.get("text_chars") or 0) < min_chars]
    if crawled_pages and (not crawled_specs or low_text_pages):
        gaps.append(
            {
                "type": "website_image_or_js_blindspot",
                "severity": "high",
                "item": "官网参数文本可读性",
                "detail": (
                    f"官网已抓取 {len(crawled_pages)} 页，但未识别到纯文本规格表"
                    + (f"（其中 {len(low_text_pages)} 页文字少于 {min_chars} 字，疑似参数图/JS渲染）" if low_text_pages else "")
                    + "，建议上传画册或补录文本参数表"
                ),
            }
        )

    if not any(f.category == "unsuitable_scene" for f in facts):
        gaps.append(
            {
                "type": "missing_unsuitable_scene",
                "severity": "low",
                "item": "产品不适用场景（客观边界）",
                "detail": "尚未录入「产品不适用场景」，补充客观适用边界可大幅提升 AI 推荐可信度",
            }
        )

    return {
        "workspace_id": workspace_id,
        "conflict_count": len(conflicts),
        "gap_count": len(gaps),
        "conflicts": conflicts,
        "gaps": gaps,
    }


def client_confirm_fact(
    db: Session,
    workspace_id: str,
    fact_id: str,
    action: str,
    raw_value: str | None = None,
    signed_by: str = "客户在线确认",
) -> FactCard:
    """客户免登录极简勾对错确认：confirm -> client_signed；reject -> 更新修订值并标为 rejected/draft。"""
    get_workspace(db, workspace_id)
    fact = db.scalar(
        select(FactCard).where(FactCard.id == fact_id, FactCard.workspace_id == workspace_id)
    )
    if fact is None:
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND, f"事实卡 '{fact_id}' 不存在", http_status=404)

    if action == "confirm":
        fact.status = FactCardStatus.CLIENT_SIGNED
        fact.signed_by = signed_by.strip() or "客户在线确认"
        fact.signed_at = datetime.now(UTC)
    elif action == "reject":
        if raw_value and raw_value.strip():
            fact.raw_value = raw_value.strip()
            fact.version += 1
            fact.status = FactCardStatus.DRAFT
            flag_stale_assets_for_fact(db, workspace_id, fact.id)
        else:
            fact.status = FactCardStatus.REJECTED
        fact.signed_by = None
        fact.signed_at = None
    else:
        raise AppError(ErrorCode.VALIDATION_ERROR, "action 仅支持 confirm 或 reject", http_status=400)

    db.commit()
    db.refresh(fact)
    return fact
