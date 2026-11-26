"""无客户私有数据的《行业机会月报》HTML / 可选 PDF 生成器（T-13）。

硬隔离红线：
- 本模块严禁查询任何工作区私有表或 workspace_id 非空数据；
- 仅基于 SignalTopic（按 industry_pack）与公开 MarketSignal（workspace_id IS NULL）生成。
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import MarketSignal, SignalTopic
from app.metrics.trends import compute_trend_acceleration

_STATUS_LABEL_MAP = {
    "accelerating": "信号显示加速升温（建议优先验证）",
    "steady": "平稳演进（建议持续跟踪）",
    "cooling": "趋势降温（建议谨慎评估）",
    "insufficient_docs": "样本积累中（建议补充信号后验证）",
}

_PROVIDER_LABEL_MAP = {
    "openalex": "OpenAlex 前沿论文",
    "rsshub": "RSSHub 政策与公告",
    "changedetection": "changedetection 页面变更",
    "suggest": "公开搜索联想词",
}


def generate_industry_opportunity_report(
    db: Session,
    *,
    industry_pack: str | None = None,
    export_pdf: bool = False,
) -> dict[str, Any]:
    """生成按行业包聚合、不含任何客户私有数据的《行业机会月报》。"""
    bundle = get_config_bundle()
    pack_id = industry_pack or bundle.settings.app.default_industry_pack
    pack = bundle.industry_packs.get(pack_id)
    if pack is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"行业包 '{pack_id}' 不存在",
            http_status=404,
        )

    trend_cfg = bundle.settings.trend

    # 严格只查询公开主题与公开信号（workspace_id IS NULL）
    topic_rows = list(
        db.scalars(
            select(SignalTopic)
            .where(SignalTopic.industry_pack == pack_id)
            .order_by(SignalTopic.growth_acceleration.desc())
        ).all()
    )
    public_signal_rows = list(
        db.scalars(
            select(MarketSignal)
            .where(
                MarketSignal.industry_pack == pack_id,
                MarketSignal.workspace_id.is_(None),
            )
            .order_by(MarketSignal.fetched_at.desc())
        ).all()
    )

    topics_view: list[dict[str, Any]] = []
    for row in topic_rows:
        tm = compute_trend_acceleration(
            row.weekly_counts or [],
            window_weeks=trend_cfg.window_weeks,
            min_docs=trend_cfg.min_docs,
        )
        topics_view.append(
            {
                "topic_label": row.topic_label,
                "keywords": list(row.keywords or []),
                "trend_metrics": tm,
                "status_label": _STATUS_LABEL_MAP.get(tm["trend_status"], "持续跟踪"),
            }
        )
    topics_view.sort(
        key=lambda t: (
            bool(t["trend_metrics"]["is_qualified"]),
            float(t["trend_metrics"]["growth_acceleration"]),
            int(t["trend_metrics"]["total_docs"]),
        ),
        reverse=True,
    )

    qualified_count = sum(1 for t in topics_view if t["trend_metrics"]["is_qualified"])
    signal_type_counts = dict(Counter(row.signal_type for row in public_signal_rows))

    signals_view = [
        {
            "provider_label": _PROVIDER_LABEL_MAP.get(row.provider, row.provider),
            "title": row.title,
            "summary": str((row.raw_json or {}).get("summary") or ""),
            "published_at": str(
                (row.raw_json or {}).get("published_at")
                or (row.fetched_at.strftime("%Y-%m-%d") if row.fetched_at else "-")
            ),
            "url": row.url,
        }
        for row in public_signal_rows[:30]
    ]

    templates_dir = REPO_ROOT / "backend" / "app" / "templates"
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("industry_opportunity_report.html.j2")
    now_utc = datetime.now(timezone.utc)

    rendered_html = template.render(
        industry_name=pack.name,
        report_month=now_utc.strftime("%Y-%m"),
        generated_at=now_utc.strftime("%Y-%m-%d %H:%M UTC"),
        window_weeks=trend_cfg.window_weeks,
        public_signal_count=len(public_signal_rows),
        qualified_count=qualified_count,
        signal_type_counts=signal_type_counts,
        topics=topics_view,
        public_signals=signals_view,
        colors=bundle.theme_tokens.colors,
    )

    if "{{" in rendered_html or "}}" in rendered_html:
        raise AppError(
            code=ErrorCode.COMPLIANCE_BLOCKED,
            message="行业月报编译异常：检测到未替换的模板占位符，已拦截导出",
            http_status=500,
        )

    exports_base = resolve_project_path(bundle.settings.paths.exports_dir, base_root=REPO_ROOT)
    report_dir = (exports_base / "industry_reports" / pack_id).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)

    ts = now_utc.strftime("%Y%m%d_%H%M%S")
    html_filename = f"industry_opportunity_report_{pack_id}_{ts}.html"
    html_path = (report_dir / html_filename).resolve()
    html_path.write_text(rendered_html, encoding="utf-8")

    pdf_generated = False
    pdf_path_str: str | None = None
    if export_pdf:
        try:
            import weasyprint  # type: ignore[import-not-found]

            pdf_path = html_path.with_suffix(".pdf")
            weasyprint.HTML(string=rendered_html, base_url=str(report_dir)).write_pdf(str(pdf_path))
            pdf_generated = True
            pdf_path_str = str(pdf_path)
        except (ImportError, OSError):
            pdf_generated = False

    return {
        "industry_pack": pack_id,
        "industry_name": pack.name,
        "report_month": now_utc.strftime("%Y-%m"),
        "filename": pdf_path_str.split("/")[-1] if pdf_path_str else html_filename,
        "html_path": str(html_path),
        "pdf_generated": pdf_generated,
        "pdf_path": pdf_path_str,
        "public_signal_count": len(public_signal_rows),
        "topic_count": len(topics_view),
        "qualified_topic_count": qualified_count,
        "html_content": rendered_html,
    }
