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


def generate_wechat_icebreaker_brief(
    db: Session,
    workspace_id: str,
    *,
    run_id: str | None = None,
) -> dict[str, Any]:
    """生成「微信竖屏 1 页破冰刺痛简报」（浓缩：同行抢位 + 最痛幻觉报错 + 1 张高潜蓝海卡）。"""
    import html as html_lib
    from sqlalchemy import select
    from app.db.models import OpportunityCard
    from app.services import judge_service, metrics_service

    overview = metrics_service.get_workspace_metrics_overview(db, workspace_id, run_id=run_id)
    sm = overview.get("self_metrics") or {}
    ws_name = overview.get("workspace_name") or "目标企业"
    entity_comp = overview.get("entity_comparison") or []
    competitors = [e for e in entity_comp if e.get("role") == "competitor"]
    top_comp = max(competitors, key=lambda x: float(x.get("mention_rate") or 0.0)) if competitors else None

    hallucinations = judge_service.list_workspace_hallucinations(db, workspace_id, run_id=run_id)
    top_hall = hallucinations[0] if hallucinations else None

    top_opp = db.scalar(
        select(OpportunityCard)
        .where(OpportunityCard.workspace_id == workspace_id)
        .order_by(OpportunityCard.total_score.desc())
        .limit(1)
    )

    self_m = round(float(sm.get("mention_rate") or 0.0) * 100, 1)
    self_r = round(float(sm.get("recommendation_rate") or 0.0) * 100, 1)
    comp_name = top_comp["entity_name"] if top_comp else "行业头部竞品"
    comp_m = round(float(top_comp.get("mention_rate") or 0.0) * 100, 1) if top_comp else 0.0

    hall_summary = (
        f"AI 回答「{top_hall['question_text'][:36]}」时出现参数偏差/负面风险，疑似误导信源："
        f"{(top_hall.get('suspected_misleading_sources') or [{}])[0].get('domain', '待排查旧网页')}"
        if top_hall
        else "暂未检出明显参数冲突，建议重点补齐细分工况规格参数抢占首推位。"
    )
    opp_title = top_opp.title if top_opp else "高利润细分工况蓝海机会（待拉取最新商情）"
    opp_summary = top_opp.summary if top_opp else "建议针对细分工况与国产替代场景优先建立权威结构化信源。"

    html_content = (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'/>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'/>"
        f"<title>{html_lib.escape(ws_name)} · AI 获客破冰简报</title>"
        "<style>body{margin:0;padding:16px;background:#f4f7fb;font-family:-apple-system,'Microsoft YaHei',sans-serif;color:#14202f}"
        ".card{max-width:440px;margin:0 auto;background:#fff;border-radius:14px;overflow:hidden;box-shadow:0 8px 28px rgba(20,42,80,.10)}"
        ".hd{background:linear-gradient(135deg,#143a6c,#1b4d8f);color:#fff;padding:20px}"
        ".hd h1{margin:0;font-size:20px}.hd p{margin:6px 0 0;font-size:12px;opacity:.88}"
        ".sec{padding:16px 18px;border-bottom:1px solid #e6ebf2}.sec h2{margin:0 0 8px;font-size:15px;color:#1b4d8f}"
        ".kpi{display:flex;gap:10px}.box{flex:1;background:#f6f8fb;border-radius:8px;padding:10px;text-align:center}"
        ".box b{display:block;font-size:22px;color:#1b4d8f}.box.bad b{color:#b43427}"
        ".warn{background:#fbecea;border-left:3px solid #b43427;padding:10px 12px;border-radius:6px;font-size:13px;line-height:1.5}"
        ".blue{background:#eef3fc;border-left:3px solid #1b4d8f;padding:10px 12px;border-radius:6px;font-size:13px;line-height:1.5}"
        ".ft{padding:12px 18px;font-size:11px;color:#5f6b7e;background:#fafbfd}</style></head><body>"
        "<div class='card'>"
        f"<div class='hd'><h1>{html_lib.escape(ws_name)} · AI 搜索体检 1 页简报</h1>"
        "<p>采购商在豆包 / DeepSeek / 元宝 / 千问问厂家时，真实推荐现状速览</p></div>"
        "<div class='sec'><h2>① 同行抢位实况</h2><div class='kpi'>"
        f"<div class='box'><span>我方提及率</span><b>{self_m}%</b><span>推荐率 {self_r}%</span></div>"
        f"<div class='box bad'><span>榜首竞品：{html_lib.escape(comp_name)}</span><b>{comp_m}%</b><span>正在分流高意向询盘</span></div>"
        "</div></div>"
        f"<div class='sec'><h2>② AI 幻觉与误导排雷</h2><div class='warn'>{html_lib.escape(hall_summary)}</div></div>"
        f"<div class='sec'><h2>③ 高潜蓝海抢占窗口</h2><div class='blue'><b>{html_lib.escape(opp_title)}</b><br/>{html_lib.escape(opp_summary)}</div></div>"
        "<div class='ft'>注：以上数据源自真实 AI 采样留痕，可提供完整逐字原文与优化落地方案。</div>"
        "</div></body></html>"
    )

    return {
        "workspace_id": workspace_id,
        "workspace_name": ws_name,
        "self_mention_rate": sm.get("mention_rate", 0.0),
        "self_recommendation_rate": sm.get("recommendation_rate", 0.0),
        "top_competitor": top_comp,
        "top_hallucination": top_hall,
        "top_opportunity": {"title": opp_title, "summary": opp_summary},
        "html_content": html_content,
    }
