"""一键全网诊断落库模块：官网快照留证、FactCard 逐字溯源写入与 PresenceAudit 落库。"""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle, resolve_project_path
from app.db.models import (
    AuditDimension,
    FactCard,
    FactCardStatus,
    ParseStatus,
    PresenceAudit,
    SourceDocument,
)
from app.services.fact_doc_service import excerpt_exists_in_text

def _ensure_crawl_source_doc(
    db: Session,
    workspace_id: str,
    website_url: str,
    page_count: int,
    snapshot_text: str = "",
) -> SourceDocument:
    """将官网深爬原始文本真实落盘至 uploads/<workspace_id>/，供 FactCard 逐字溯源硬校验。"""
    sha = hashlib.sha256(f"deep-crawl:{workspace_id}:{website_url}".encode("utf-8")).hexdigest()
    uploads_root = resolve_project_path(get_config_bundle().settings.paths.uploads_dir)
    ws_dir = uploads_root / workspace_id
    ws_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = ws_dir / f"{sha[:12]}_official_site_crawl.txt"
    if snapshot_text:
        snapshot_path.write_text(snapshot_text, encoding="utf-8")
    elif not snapshot_path.exists():
        snapshot_path.write_text(f"# 官网抓取快照 {website_url}\n", encoding="utf-8")

    existing = db.scalar(
        select(SourceDocument).where(
            SourceDocument.workspace_id == workspace_id,
            SourceDocument.sha256 == sha,
        )
    )
    if existing is not None:
        existing.storage_path = str(snapshot_path)
        existing.page_count = max(1, page_count)
        existing.parse_status = ParseStatus.PARSED
        db.flush()
        return existing
    doc = SourceDocument(
        workspace_id=workspace_id,
        filename=f"官网多内页深爬({page_count}页).txt",
        storage_path=str(snapshot_path),
        sha256=sha,
        parser_used="crawl_official_site_deep",
        parse_status=ParseStatus.PARSED,
        page_count=max(1, page_count),
    )
    db.add(doc)
    db.flush()
    return doc


def persist_site_crawl_facts(
    db: Session,
    workspace_id: str,
    clean_name: str,
    site_crawl: dict[str, Any],
) -> int:
    """将官网深爬拆解出的简介、产品线、规格参数表、资质证书写入企业资料库（物理锁定 DRAFT + 原文逐字校验）。"""
    facts_created = 0
    if not site_crawl.get("reachable"):
        return 0
    snapshot_text = str(site_crawl.get("snapshot_text") or "")
    doc = _ensure_crawl_source_doc(
        db,
        workspace_id,
        site_crawl["target_url"],
        site_crawl.get("crawled_page_count", 1),
        snapshot_text=snapshot_text,
    )
    for old_fc in db.scalars(
        select(FactCard).where(
            FactCard.workspace_id == workspace_id,
            FactCard.category == "product_spec",
            FactCard.attribute == "官网主营产品线",
        )
    ).all():
        db.delete(old_fc)
    db.flush()

    existing_pairs = {
        (fc.subject, fc.attribute)
        for fc in db.scalars(select(FactCard).where(FactCard.workspace_id == workspace_id)).all()
    }

    def _add_fact(cat: str, subj: str, attr: str, val: str, quote: str) -> None:
        nonlocal facts_created
        if not subj or not attr or not val or (subj, attr) in existing_pairs:
            return
        if not excerpt_exists_in_text(quote, snapshot_text):
            return
        existing_pairs.add((subj, attr))
        db.add(
            FactCard(
                workspace_id=workspace_id,
                category=cat,
                subject=subj[:128],
                attribute=attr[:128],
                raw_value=val[:255],
                source_doc_id=doc.id,
                source_excerpt=quote[:500],
                status=FactCardStatus.DRAFT,
            )
        )
        facts_created += 1

    if site_crawl.get("company_intro"):
        _add_fact("company_profile", clean_name, "企业定位简介", site_crawl["company_intro"], site_crawl["company_intro"])
    crawled_prods = [str(p).strip() for p in (site_crawl.get("products") or [])[:12] if str(p).strip()]
    verified_prods = [p for p in crawled_prods if excerpt_exists_in_text(p, snapshot_text)]
    if verified_prods:
        _add_fact("company_profile", clean_name, "主营产品线", "、".join(verified_prods), verified_prods[0])
    for row in (site_crawl.get("spec_rows") or [])[:25]:
        row_quote = str(row.get("source_excerpt") or row.get("value") or "").strip()
        _add_fact("product_spec", row["subject"], row["attribute"], row["value"], row_quote)
    for cert in (site_crawl.get("certifications") or [])[:10]:
        _add_fact("certification", clean_name, f"资质认证-{cert}", cert, cert)
    phones = (site_crawl.get("contacts") or {}).get("phones") or []
    verified_phones = [ph for ph in phones if excerpt_exists_in_text(ph, snapshot_text)]
    if verified_phones:
        _add_fact("company_profile", clean_name, "官方联系电话", " / ".join(verified_phones), verified_phones[0])
    return facts_created


def persist_presence_audits(
    db: Session,
    workspace_id: str,
    site_crawl: dict[str, Any],
    platform_probe: dict[str, Any],
) -> None:
    """写入真实 PresenceAudit（官网白盒体检 + 第三方 25+ 平台探测结果落库）。"""
    if site_crawl.get("reachable"):
        wb = site_crawl.get("whitebox_audit") or {}
        combined_issues = [
            {
                "code": f"SITE_{m['key'].upper()}",
                "title": m["name"],
                "severity": "high" if m["status"] == "fail" else "medium",
                "evidence": m["detail"],
                "url": site_crawl["target_url"],
            }
            for m in (wb.get("metrics") or [])
            if m.get("status") not in ("pass", "info", "not_measured")
        ]
        for defect in (site_crawl.get("content_defects") or []):
            combined_issues.append(
                {
                    "code": f"CONTENT_{str(defect.get('type') or 'DEFECT').upper()}",
                    "title": str(defect.get("title") or ""),
                    "severity": str(defect.get("severity") or "high"),
                    "evidence": str(defect.get("evidence") or ""),
                    "url": str(defect.get("url") or site_crawl["target_url"]),
                }
            )
        wb_max = int(wb.get("max_score") or 0)
        wb_score = float(wb.get("total_score")) if wb_max > 0 and wb.get("total_score") is not None else None
        db.add(
            PresenceAudit(
                workspace_id=workspace_id,
                dimension=AuditDimension.WEBSITE,
                target_url=site_crawl["target_url"],
                issues_json=combined_issues,
                consistency_json={
                    "deep_crawl_pages": site_crawl.get("crawled_page_count", 0),
                    "sampled_pages_count": (wb.get("stats") or {}).get("sampled_pages_count", 1),
                    "whitebox_geo": wb,
                    "content_defects": site_crawl.get("content_defects") or [],
                    "missing_core_fields": site_crawl.get("missing_core_fields") or [],
                },
                score=wb_score,
            )
        )

    # 将第三方 25+ 平台探测按维度真实写入 presence_audits（公开平台存真实快照 URL，登录墙标 login_wall_unmeasured 不判 0 分）
    dim_buckets: dict[AuditDimension, list[dict[str, Any]]] = {
        AuditDimension.SEO: [],
        AuditDimension.B2B: [],
        AuditDimension.WIKI: [],
        AuditDimension.REGISTRY: [],
        AuditDimension.SOCIAL: [],
    }
    for plat in platform_probe.get("platforms") or []:
        pcat = plat.get("category")
        pkey = plat.get("key")
        if pcat == "search":
            dim_buckets[AuditDimension.SEO].append(plat)
        elif pcat == "b2b":
            dim_buckets[AuditDimension.B2B].append(plat)
        elif pcat == "media":
            dim_buckets[AuditDimension.SOCIAL].append(plat)
        elif pcat == "wiki_registry":
            if pkey in ("baidu_baike", "sogou_baike"):
                dim_buckets[AuditDimension.WIKI].append(plat)
            else:
                dim_buckets[AuditDimension.REGISTRY].append(plat)

    for dim_enum, bucket in dim_buckets.items():
        if not bucket:
            continue
        measured_scores = [float(p["score"]) for p in bucket if p.get("score") is not None]
        dim_score = round(sum(measured_scores) / len(measured_scores), 1) if measured_scores else None
        all_snap_urls: list[str] = []
        for p in bucket:
            for u in p.get("snapshot_urls") or []:
                if u and u not in all_snap_urls:
                    all_snap_urls.append(u)
        login_wall_keys = [p["key"] for p in bucket if p.get("probe_status") == "login_wall_unmeasured"]
        if not measured_scores and login_wall_keys:
            dim_probe_status = "login_wall_unmeasured"
        elif not measured_scores:
            dim_probe_status = "search_offline_unmeasured"
        elif login_wall_keys:
            dim_probe_status = "partial_login_wall"
        else:
            dim_probe_status = "measured"
        dim_issues = [
            {
                "code": f"PLAT_{p['key'].upper()}",
                "title": f"{p['name']}：{p['status_label']}",
                "severity": "high" if p.get("has_negative") else "medium",
                "evidence": (p.get("diag_card") or {}).get("fact") or p["status_label"],
                "url": (p.get("snapshot_urls") or [""])[0],
            }
            for p in bucket
            if p.get("probe_status") in ("not_found", "detected_with_risk")
        ]
        db.add(
            PresenceAudit(
                workspace_id=workspace_id,
                dimension=dim_enum,
                target_url=all_snap_urls[0] if all_snap_urls else None,
                issues_json=dim_issues,
                consistency_json={
                    "probe_status": dim_probe_status,
                    "snapshot_urls": all_snap_urls[:10],
                    "login_wall_platforms": login_wall_keys,
                    "platforms": [
                        {
                            "key": p["key"],
                            "name": p["name"],
                            "probe_status": p.get("probe_status"),
                            "score": p.get("score"),
                            "hit_count": p.get("hit_count", 0),
                            "snapshot_urls": p.get("snapshot_urls") or [],
                        }
                        for p in bucket
                    ],
                },
                score=dim_score,
            )
        )
