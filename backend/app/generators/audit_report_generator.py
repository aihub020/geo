"""《AI 可见度体检报告》（快速版 / 深度版）模板渲染与资产归档生成器。

严格遵循 AGENTS.md 与 docs/SPEC.md 3.9 / 10.1 节：
1. 强制检查输出文本中绝无残留未替换的模板占位符（{{ / }}）；
2. 自动附加 AIGC 显式标识页脚；
3. 登记至 generated_assets 表（status=ready），可选软调用 WeasyPrint 导出 PDF。
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import AssetStatus, AssetType, GeneratedAsset
from app.services import judge_service, metrics_service, workspace_service


def generate_visibility_audit_report(
    db: Session,
    workspace_id: str,
    *,
    report_tier: Literal["fast", "deep"] = "fast",
    run_id: str | None = None,
    export_pdf: bool = False,
) -> dict[str, Any]:
    """渲染并保存《AI 可见度体检报告》，返回 HTML 原文、导出路径及 PDF 状态。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    overview = metrics_service.get_workspace_metrics_overview(
        db, workspace_id=ws.id, run_id=run_id
    )
    target_run_id = overview["run"]["id"] if overview.get("run") else run_id
    hallucinations = judge_service.list_workspace_hallucinations(
        db, workspace_id=ws.id, run_id=target_run_id
    )

    templates_dir = REPO_ROOT / "backend" / "app" / "templates"
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("visibility_audit_report.html.j2")

    tier_label = "深度诊断版" if report_tier == "deep" else "快速获客版"
    rendered_html = template.render(
        workspace=ws,
        industry_name=pack.name,
        tier_label=tier_label,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        overview=overview,
        hallucinations=hallucinations,
        top_domains_limit=15 if report_tier == "deep" else 5,
        hallucination_limit=50 if report_tier == "deep" else 5,
    )

    if "{{" in rendered_html or "}}" in rendered_html:
        raise AppError(
            code=ErrorCode.COMPLIANCE_BLOCKED,
            message="报告编译异常：检测到未替换的模板占位符，已拦截导出",
            http_status=500,
        )

    exports_base = resolve_project_path(bundle.settings.paths.exports_dir, base_root=REPO_ROOT)
    ws_export_dir = (exports_base / ws.id).resolve()
    ws_export_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    html_filename = f"visibility_audit_{report_tier}_{ts}.html"
    html_path = (ws_export_dir / html_filename).resolve()
    html_path.write_text(rendered_html, encoding="utf-8")

    pdf_generated = False
    pdf_path_str: str | None = None
    if export_pdf:
        try:
            import weasyprint  # type: ignore[import-not-found]

            pdf_path = html_path.with_suffix(".pdf")
            weasyprint.HTML(string=rendered_html, base_url=str(ws_export_dir)).write_pdf(str(pdf_path))
            pdf_generated = True
            pdf_path_str = str(pdf_path)
        except (ImportError, OSError):
            pdf_generated = False

    final_output_path = pdf_path_str or str(html_path)
    asset = GeneratedAsset(
        workspace_id=ws.id,
        asset_type=(
            AssetType.AUDIT_REPORT_DEEP if report_tier == "deep" else AssetType.AUDIT_REPORT_FAST
        ),
        template_version="v1.0.0",
        fact_card_ids=[],
        has_unconfirmed_placeholder=False,
        compliance_report={
            "aigc_labeled": True,
            "placeholder_clean": True,
            "report_tier": report_tier,
            "pdf_generated": pdf_generated,
        },
        status=AssetStatus.READY,
        output_path=final_output_path,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)

    return {
        "asset_id": asset.id,
        "workspace_id": ws.id,
        "report_tier": report_tier,
        "filename": Path(final_output_path).name,
        "output_path": final_output_path,
        "pdf_generated": pdf_generated,
        "fallback_mode": None if pdf_generated else "browser_print_html",
        "html_content": rendered_html,
    }
