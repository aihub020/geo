"""《月度考核报告》（AssetType.MONTHLY_REPORT）编译、合规校验与 PDF/HTML 导出生成器（T-19）。

严格遵循 docs/SPEC.md 3.4 / 3.9 / 7.5 节：
1. 按「直接证据（发布 URL 引用命中 + 动作台账）→ 原文证据（同题前后并排）→ 统计证据（对照组 DiD + 95% 区间）→ 业务证据（脱敏询盘 AI 占比）」四级顺序呈现；
2. 通道指纹变化时强制标注「基线已失效」并置灰统计区；
3. 自动附加 config/compliance/rules.yaml 中的 AIGC 显式标识，并拦截任何残留 {{ / }} 模板占位符；
4. 归档至 generated_assets 表（asset_type=monthly_report, status=ready），软调用 WeasyPrint 生成 PDF 并保留 HTML 浏览器打印兜底。
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    ActionLog,
    AssetStatus,
    AssetType,
    GeneratedAsset,
    Inquiry,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
)
from app.services import action_service, metrics_service, workspace_service


def _resolve_default_run_pair(
    db: Session,
    workspace_id: str,
    baseline_run_id: str | None,
    retest_run_id: str | None,
) -> tuple[str, str]:
    """当未显式传参时，自动选取工作区最早与最近两个已完成非校准批次作为基线与复测。"""
    if baseline_run_id and retest_run_id:
        return baseline_run_id, retest_run_id

    runs = list(
        db.scalars(
            select(MonitoringRun)
            .where(
                MonitoringRun.workspace_id == workspace_id,
                MonitoringRun.status == MonitoringRunStatus.COMPLETED,
                MonitoringRun.run_type != MonitoringRunType.CALIBRATION,
            )
            .order_by(MonitoringRun.created_at.asc())
        ).all()
    )
    if not runs:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="当前工作区暂无已完成的实测批次，无法生成《月度考核报告》",
            http_status=400,
        )
    resolved_base = baseline_run_id or runs[0].id
    resolved_retest = retest_run_id or runs[-1].id
    return resolved_base, resolved_retest


def _compute_inquiry_business_evidence(db: Session, workspace_id: str) -> dict[str, Any]:
    """统计工作区脱敏询盘的 AI 渠道占比、平均首次响应时长与转化率。"""
    rows = list(db.scalars(select(Inquiry).where(Inquiry.workspace_id == workspace_id)).all())
    total = len(rows)
    if total == 0:
        return {
            "total_inquiries": 0,
            "ai_source_inquiries": 0,
            "ai_source_share": 0.0,
            "avg_first_response_mins": None,
            "conversion_rate": 0.0,
        }
    ai_cnt = sum(1 for r in rows if (r.source_ai or "").strip())
    conv_cnt = sum(1 for r in rows if r.is_converted)
    resp_vals = [r.first_response_mins for r in rows if r.first_response_mins is not None]
    avg_resp = round(sum(resp_vals) / len(resp_vals), 1) if resp_vals else None
    return {
        "total_inquiries": total,
        "ai_source_inquiries": ai_cnt,
        "ai_source_share": round(ai_cnt / total, 4),
        "avg_first_response_mins": avg_resp,
        "conversion_rate": round(conv_cnt / total, 4),
    }


def _build_next_month_recommendations(
    *,
    diff: dict[str, Any],
    overview: dict[str, Any],
    action_hit_summary: dict[str, Any],
    ready_assets_count: int,
    unsubmitted_index_count: int,
) -> list[str]:
    recs: list[str] = []
    if diff.get("baseline_invalidated"):
        recs.append("检测到考核期内 AI 通道模型或搜索参数升级（指纹漂移），建议下月首先基于当前通道重建正式考核基线。")
    if ready_assets_count > 0:
        recs.append(f"当前仍有 {ready_assets_count} 份已过合规闸门的 ready 交付资产待上线，建议优先发布至高权重行业平台并回填台账 URL。")
    if unsubmitted_index_count > 0:
        recs.append(f"执行台账中有 {unsubmitted_index_count} 条已发布链接尚未提交搜索引擎站长平台，建议尽快完成索引提交以缩短收录周期。")
    if int(overview.get("hallucination_count") or 0) > 0:
        recs.append(f"最新批次检测到 {overview['hallucination_count']} 条 AI 幻觉冲突或负面风险，建议对照误导信源清单优先完成百科与 B2B 平台参数纠错。")
    if action_hit_summary.get("total_actions", 0) > 0 and action_hit_summary.get("action_url_hit_rate", 0.0) < 0.3:
        recs.append("当前发布 URL 引用命中率偏低，建议强化 L1 档案页结构化参数密度并在高权重第三方行业媒体补充带实测数据的选型科普。")
    if not recs:
        recs.append("本周期核心考核指标运行平稳，建议保持每两周一次冻结题库复测与每月一次 C 端人工校准，并持续从蓝海机会卡补充探索题。")
    return recs


def generate_monthly_assessment_report(
    db: Session,
    workspace_id: str,
    *,
    baseline_run_id: str | None = None,
    retest_run_id: str | None = None,
    period_label: str | None = None,
    export_pdf: bool = False,
) -> dict[str, Any]:
    """生成《月度考核报告》（HTML + 可选 WeasyPrint PDF）并归档至 generated_assets。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]

    base_id, retest_id = _resolve_default_run_pair(db, ws.id, baseline_run_id, retest_run_id)
    diff = metrics_service.get_workspace_metrics_diff(
        db,
        workspace_id=ws.id,
        baseline_run_id=base_id,
        retest_run_id=retest_id,
    )
    overview = metrics_service.get_workspace_metrics_overview(
        db,
        workspace_id=ws.id,
        run_id=retest_id,
    )
    action_hit_summary = action_service.compute_workspace_action_hit_summary(db, ws.id)
    inquiry_stats = _compute_inquiry_business_evidence(db, ws.id)

    ready_assets_count = len(
        list(
            db.scalars(
                select(GeneratedAsset.id).where(
                    GeneratedAsset.workspace_id == ws.id,
                    GeneratedAsset.status == AssetStatus.READY,
                )
            ).all()
        )
    )
    unsubmitted_index_count = len(
        list(
            db.scalars(
                select(ActionLog.id).where(
                    ActionLog.workspace_id == ws.id,
                    ActionLog.index_submitted.is_(False),
                )
            ).all()
        )
    )

    recommendations = _build_next_month_recommendations(
        diff=diff,
        overview=overview,
        action_hit_summary=action_hit_summary,
        ready_assets_count=ready_assets_count,
        unsubmitted_index_count=unsubmitted_index_count,
    )

    resolved_period = (period_label or "").strip() or datetime.now(timezone.utc).strftime("%Y年%m月")
    top_comparisons = (diff.get("question_comparisons") or [])[:8]

    templates_dir = REPO_ROOT / "backend" / "app" / "templates"
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("monthly_assessment_report.html.j2")
    rendered_html = template.render(
        workspace=ws,
        industry_name=pack.name,
        period_label=resolved_period,
        generated_at=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        diff=diff,
        overview=overview,
        action_hit_summary=action_hit_summary,
        inquiry_stats=inquiry_stats,
        top_comparisons=top_comparisons,
        next_month_recommendations=recommendations,
        aigc_disclosure_text=bundle.compliance_rules.aigc_disclosure_text,
    )

    if "{{" in rendered_html or "}}" in rendered_html:
        raise AppError(
            code=ErrorCode.COMPLIANCE_BLOCKED,
            message="月度考核报告编译异常：检测到未替换的模板占位符，已拦截导出",
            http_status=500,
        )

    exports_base = resolve_project_path(bundle.settings.paths.exports_dir, base_root=REPO_ROOT)
    ws_export_dir = (exports_base / ws.id).resolve()
    ws_export_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    html_filename = f"monthly_assessment_{ts}.html"
    html_path = (ws_export_dir / html_filename).resolve()
    html_path.write_text(rendered_html, encoding="utf-8")

    pdf_generated = False
    pdf_path_str: str | None = None
    if export_pdf:
        try:
            import weasyprint  # type: ignore[import-not-found]

            pdf_path = html_path.with_suffix(".pdf")
            weasyprint.HTML(string=rendered_html, base_url=str(ws_export_dir)).write_pdf(
                str(pdf_path)
            )
            pdf_generated = True
            pdf_path_str = str(pdf_path)
        except (ImportError, OSError):
            pdf_generated = False

    final_output_path = pdf_path_str or str(html_path)
    asset = GeneratedAsset(
        workspace_id=ws.id,
        asset_type=AssetType.MONTHLY_REPORT,
        template_version="v1.0.0",
        fact_card_ids=[],
        has_unconfirmed_placeholder=False,
        compliance_report={
            "title": f"{ws.name} 月度考核报告（{resolved_period}）",
            "content_format": "html",
            "passed": True,
            "aigc_labeled": True,
            "placeholder_clean": True,
            "period_label": resolved_period,
            "baseline_run_id": base_id,
            "retest_run_id": retest_id,
            "baseline_invalidated": bool(diff["baseline_invalidated"]),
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
        "period_label": resolved_period,
        "baseline_run_id": base_id,
        "retest_run_id": retest_id,
        "baseline_invalidated": bool(diff["baseline_invalidated"]),
        "filename": Path(final_output_path).name,
        "output_path": final_output_path,
        "pdf_generated": pdf_generated,
        "fallback_mode": None if pdf_generated else "browser_print_html",
        "html_content": rendered_html,
    }
