"""全网 6 维体检批量编排、诊断清单导出与自动探测服务。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import AuditDimension, Entity, EntityRole, PresenceAudit
from app.providers.crawl.website_auditor import PageFetcher, extract_competitor_page_markdown
from app.providers.search.searxng_client import SearchTransport, auto_probe_presence_via_searxng
from app.services.workspace_service import get_workspace

TEMPLATES_DIR = resolve_project_path("backend/app/templates")

from app.services.audit_service import DIMENSION_LABELS, SEVERITY_ORDER, list_audits, run_audit
from app.services.inquiry_service import get_process_diagnosis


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
