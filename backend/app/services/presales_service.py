"""企业全网深度诊断书与一键开通客户专属端服务（已彻底废除死模板与 offline_mock 假数据）。

说明：
- 所有新建企业诊断均统一走 full_diagnosis_service.run_full_diagnosis 五步真采集流水线；
- 严禁未经老板书面确认调用任何在线付费大模型 API；
- 严禁返回假网址或拼词病句模板。
"""

from __future__ import annotations

from datetime import datetime, timezone
import html as html_lib
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import WorkspaceTier
from app.providers.crawl.website_auditor import PageFetcher
from app.providers.search.searxng_client import SearchTransport
from app.services import full_diagnosis_service, workspace_service


def create_presales_diagnosis(
    db: Session,
    *,
    company_name: str,
    website_url: str = "",
    shop_url: str = "",
    industry_label: str = "",
    industry_pack: str | None = None,
    main_products: list[str] | None = None,
    selling_points: list[str] | None = None,
    competitors: list[dict[str, str]] | None = None,
    fetcher: PageFetcher | None = None,
    search_client: SearchTransport | None = None,
    suggest_fetcher: Any = None,
) -> dict[str, Any]:
    """兼容入口：统一路由至 5 步真实全网深度诊断流水线（零死模板、零假 HTML、零付费 AI 自动调用）。"""
    summary = full_diagnosis_service.run_full_diagnosis(
        db,
        company_name=company_name,
        website_url=website_url,
        main_products=main_products,
        industry_label=industry_label,
        industry_pack=industry_pack or "general_b2b",
        fetcher=fetcher,
        search_client=search_client,
        suggest_fetcher=suggest_fetcher,
    )
    ws = workspace_service.get_workspace(db, summary["workspace_id"])
    cfg = dict(ws.whitelabel_config or {})
    if shop_url.strip():
        cfg["shop_url"] = shop_url.strip()
    if selling_points:
        cfg["selling_points"] = [str(s).strip() for s in selling_points if str(s).strip()]
    ws.whitelabel_config = cfg
    db.commit()
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "diagnosis": summary,
    }


def get_presales_diagnosis(db: Session, workspace_id: str) -> dict[str, Any]:
    """获取指定工作区最新全网深度诊断结果。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    latest = cfg.get("latest_full_diagnosis")
    if isinstance(latest, dict):
        return latest
    return {
        "workspace_id": ws.id,
        "company_name": ws.name,
        "website_url": str((ws.contact_hook or {}).get("website") or ""),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "core_products": list((ws.exclusive_scope or {}).get("products") or []),
        "site_crawl": {"reachable": False, "crawled_page_count": 0},
        "platform_probe": {"total_probed": 0, "covered_count": 0, "blank_count": 0, "platforms": []},
        "competitors": [],
        "keywords": [],
        "blue_ocean_cards": [],
        "stats": {},
    }


def convert_presales_to_official(db: Session, workspace_id: str) -> dict[str, Any]:
    """一键开通/升级客户专属端视图（不再设置阻碍操盘手自用的草稿拦截锁）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    ws.tier = WorkspaceTier.MANAGED
    cfg = dict(ws.whitelabel_config or {})
    cfg["is_presales"] = False
    cfg["client_portal_enabled"] = True
    cfg["client_portal_enabled_at"] = datetime.now(timezone.utc).isoformat()
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "tier": ws.tier.value,
        "client_portal_enabled": True,
    }


def _render_diagnosis_html(book: dict[str, Any]) -> str:
    """渲染独立可打印 HTML 版《企业全网获客诊断书》（全白话、零技术黑话）。"""
    esc = html_lib.escape
    name = esc(str(book.get("company_name") or "企业"))
    website = esc(str(book.get("website_url") or "未填写"))
    gen_at = esc(str(book.get("generated_at") or ""))
    stats = book.get("stats") or {}
    platforms = (book.get("platform_probe") or {}).get("platforms") or []
    competitors = book.get("competitors") or []
    blue_ocean = book.get("blue_ocean_cards") or []

    plat_rows = "".join(
        f"<tr><td><b>{esc(str(p.get('name') or ''))}</b></td>"
        f"<td>{esc(str(p.get('status_label') or ''))}</td>"
        f"<td>{int(p.get('hit_count') or 0)} 条</td>"
        f"<td>{esc(str((p.get('diag_card') or {}).get('prescription') or ''))}</td></tr>"
        for p in platforms[:20]
    ) or "<tr><td colspan='4'>暂未探测平台数据</td></tr>"

    comp_rows = "".join(
        f"<tr><td><b>{esc(str(c.get('name') or ''))}</b></td>"
        f"<td>{int(c.get('appear_count') or 0)} 次</td>"
        f"<td>{esc(str(c.get('sample_url') or '—'))}</td></tr>"
        for c in competitors[:8]
    ) or "<tr><td colspan='3'>暂未检出高频垄断同行（细分领域存在空白窗口）</td></tr>"

    bo_cards = "".join(
        f"<div class='card'><h4>{esc(str(b.get('niche') or ''))}</h4>"
        f"<p>{esc(str(b.get('why_fit') or ''))}</p>"
        f"<p><b>第一步落地动作：</b>{esc(str(b.get('first_step') or ''))}</p></div>"
        for b in blue_ocean[:4]
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>{name} · 全网 AI 获客深度诊断书</title>
<style>
  body{{margin:0;padding:28px;background:#f6f8fb;color:#14202f;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.6}}
  .wrap{{max-width:1040px;margin:0 auto}}
  .hero{{background:linear-gradient(135deg,#1b4d8f,#3b72d9);color:#fff;padding:24px 28px;border-radius:14px}}
  .sec{{background:#fff;border:1px solid #e6ebf2;border-radius:12px;padding:20px 24px;margin-top:16px}}
  table{{width:100%;border-collapse:collapse;font-size:13.5px}}
  th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid #edf1f7}}
  th{{background:#fafbfd}}
  .card{{background:#fafbfd;border:1px solid #e6ebf2;border-radius:10px;padding:12px 16px;margin-top:10px}}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <h1 style="margin:0">{name} · 全网 AI 获客深度诊断书</h1>
    <p style="margin:8px 0 0;opacity:.9">官网：{website} ｜ 生成时间：{gen_at} ｜ 官网深爬 {stats.get('crawled_pages', 0)} 页 ｜ 自动入库资料 {stats.get('facts_created', 0)} 条</p>
  </div>
  <div class="sec">
    <h2>一、全网核心阵地覆盖体检</h2>
    <table><thead><tr><th>平台</th><th>当前状态</th><th>公开检出</th><th>整改建议</th></tr></thead><tbody>{plat_rows}</tbody></table>
  </div>
  <div class="sec">
    <h2>二、真实抢单同行排行</h2>
    <table><thead><tr><th>同行企业</th><th>高频检出</th><th>参考来源网址</th></tr></thead><tbody>{comp_rows}</tbody></table>
  </div>
  <div class="sec">
    <h2>三、高潜蓝海切入方向</h2>
    {bo_cards or '<p>暂无蓝海机会卡</p>'}
  </div>
</div>
</body>
</html>"""
