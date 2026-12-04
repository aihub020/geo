"""独立可打印 HTML 版《一键诊断报告》渲染器。

口径：
- 只呈现真实 AI 原话、真实引用网页与已采集的企业事实，缺数据就写缺数据；
- 不出现百度检索链接、不出现「去某页跑实测」这类工作台操作引导；
- 报告只给诊断判断，供企业参考。
"""

from __future__ import annotations

import html as html_lib
from typing import Any


def _link(url: str, label: str, esc) -> str:
    if not url:
        return ""
    return f"<a href='{esc(str(url))}' target='_blank' rel='noreferrer'>{esc(label)}</a>"


def _bullets(items: list[str], esc, empty: str) -> str:
    if not items:
        return f"<p class='muted'>{esc(empty)}</p>"
    return "<ul>" + "".join(f"<li>{esc(str(i))}</li>" for i in items) + "</ul>"


def _probe_mode_suffix(probe: dict[str, Any], esc: Any) -> str:
    """把免费/付费入口与模型标在实测通道后面，避免用户误以为两份报告是同一口径。"""
    mode = str(probe.get("mode") or "")
    model = str(probe.get("model_id") or "")
    parts = []
    if mode == "paid":
        parts.append("付费入口（原生联网，可回传引用页）")
    elif mode == "free":
        parts.append("免费入口（未调用 AI，只读公开信息）")
    if model:
        parts.append(f"模型 {model}")
    return (" ｜ " + " ｜ ".join(esc(p) for p in parts)) if parts else ""


def _probe_note_html(probe: dict[str, Any], esc: Any) -> str:
    """通道能力缺口必须写在报告正文里，不留到最后让用户自己猜。"""
    if not probe.get("ran"):
        return ""
    note = str(probe.get("citation_note") or "").strip()
    if not note:
        return ""
    return f"<p class='muted' style='color:#b45309'>引用说明：{esc(note)}</p>"


def _strength_bullets(block2: dict[str, Any], esc) -> str:
    """优势逐条标注来源（官网抓取 / 你填写 / 上传资料），没有材料时只写原因，不给空话。"""
    items = list(block2.get("strength_items") or [])
    if not items:
        empty = str(block2.get("strength_note") or "暂无可核验的企业优势信息：没有可核验的材料。")
        return f"<p class='muted'>{esc(empty)}</p>"
    rows = []
    for item in items:
        text = str(item.get("text") or "")
        if not text:
            continue
        source = str(item.get("source") or "")
        detail = str(item.get("source_detail") or "")
        label = f"{source}｜{detail}" if detail else source
        badge = f" <span class='tag'>{esc(label)}</span>" if label else ""
        rows.append(f"<li>{esc(text)}{badge}</li>")
    if not rows:
        empty = str(block2.get("strength_note") or "暂无可核验的企业优势信息：没有可核验的材料。")
        return f"<p class='muted'>{esc(empty)}</p>"
    return "<ul>" + "".join(rows) + "</ul>"


def render_grab_order_report_html(report: dict[str, Any]) -> str:
    """渲染独立可打印 HTML 版《一键诊断报告》（Ctrl+P 导出 PDF 零截断）。"""
    esc = html_lib.escape
    name = esc(str(report.get("company_name") or "企业"))
    website = esc(str(report.get("website_url") or "未填写（无官网模式）"))
    gen_at = esc(str(report.get("generated_at") or "")[:19].replace("T", " "))
    inputs = report.get("inputs_summary") or {}
    prods = esc("、".join(inputs.get("main_products") or []) or "待补充")
    targets = esc(str(inputs.get("target_customers") or "通用 B2B 工业客户"))
    questions = inputs.get("common_questions") or []
    excluded = esc(str(inputs.get("excluded_orders") or ""))

    b1 = report.get("block1_ai_recommendations") or {}
    b2 = report.get("block2_enterprise_reality") or {}
    b3 = report.get("block3_market_opportunities") or {}
    market = b3.get("market_summary") or {}
    b3_items = b3.get("items") or []
    b4 = report.get("block4_diagnosis_conclusions") or []
    probe = b1.get("probe") or {}

    quote_rows = "".join(
        f"<tr><td>{esc(str(q.get('question_text') or ''))}"
        f"<div class='muted'>{esc(str(q.get('question_kind') or ''))} · {esc(str(q.get('channel_name') or ''))}</div></td>"
        f"<td>{'✅ 提到贵司' if q.get('is_self_mentioned') else '❌ 未提到贵司'}"
        f"{' · 主动主推' if q.get('is_self_recommended') else ''}</td>"
        f"<td class='quote'>{esc(str(q.get('answer_excerpt') or ''))}"
        + "".join(
            f"<div class='muted'>📎 {esc(str(c.get('platform') or ''))} · {_link(str(c.get('url') or ''), str(c.get('url') or ''), esc)}</div>"
            for c in (q.get("citations") or [])
        )
        + "</td></tr>"
        for q in (b1.get("self_quotes") or [])
    ) or f"<tr><td colspan='3'>{esc(str(probe.get('message') or '尚未跑出 AI 回答原话。'))}</td></tr>"

    rival_rows = "".join(
        f"<tr><td><b>{esc(str(c.get('name') or ''))}</b></td>"
        f"<td>提及 {int(c.get('mention_count') or 0)} 次"
        + (f" · 主推 {int(c.get('recommend_count') or 0)} 次" if c.get("recommend_count") else "")
        + f"<div class='muted'>问题：{esc(str(c.get('question_text') or ''))}</div></td>"
        f"<td class='quote'>{esc(str(c.get('quote_excerpt') or ''))}</td></tr>"
        for c in (b1.get("ai_mentioned_competitors") or [])
    ) or "<tr><td colspan='3' class='muted'>本轮实测没有稳定点名同行。</td></tr>"

    poison_html = "".join(
        f"<div class='card warn'><b>⚠️ {esc(str(p.get('claim_summary') or ''))}</b>"
        f"<div class='muted'>问题：{esc(str(p.get('question_text') or ''))}</div>"
        f"<div>{esc(str(p.get('correct_fact') or ''))}</div>"
        + (f"<div class='quote'>AI 原话：{esc(str(p.get('answer_excerpt') or ''))}</div>" if p.get("answer_excerpt") else "")
        + "</div>"
        for p in (b1.get("poison_sources") or [])
    )

    edge_rows = "".join(
        f"<tr><td><b>{esc(str(e.get('name') or ''))}</b></td>"
        f"<td>{esc(str(e.get('why_ai_prefers') or ''))}</td>"
        f"<td class='quote'>{esc(str(e.get('evidence_quote') or ''))}"
        f"<div class='muted'>问题：{esc(str(e.get('source_question') or ''))}</div></td></tr>"
        for e in (b2.get("competitor_edges") or [])
    ) or "<tr><td colspan='3' class='muted'>本轮没有可对照的同行被推荐依据。</td></tr>"

    page_rows = "".join(
        f"<tr><td><b>{esc(str(p.get('platform_label') or ''))}</b></td>"
        f"<td>{_link(str(p.get('url') or ''), str(p.get('title') or p.get('url') or ''), esc)}</td>"
        f"<td>{int(p.get('hit_count') or 0)} 次</td></tr>"
        for p in (b2.get("cited_pages") or [])
    )
    citation_block = (
        f"<table><thead><tr><th style='width:130px'>平台</th><th>AI 引用网页</th><th style='width:70px'>次数</th></tr></thead>"
        f"<tbody>{page_rows}</tbody></table>"
        if page_rows
        else f"<p class='muted'>{esc(str(b2.get('citation_gap_note') or '本轮没有可核对的 AI 引用网页。'))}</p>"
    )

    kw_rows = "".join(
        f"<tr><td><b>{esc(str(k.get('keyword') or ''))}</b></td>"
        f"<td>{esc(str(k.get('kind_label') or ''))}</td>"
        f"<td>{esc(str(k.get('intent_label') or ''))}</td>"
        f"<td>{esc(str(k.get('ai_coverage_label') or ''))}</td>"
        f"<td>{esc(str(k.get('why_easy') or ''))}</td></tr>"
        for k in b3_items
    ) or "<tr><td colspan='5' class='muted'>暂无可用问法，请补充客户最常问的问题。</td></tr>"

    market_html = (
        f"<p><b>{esc(str(market.get('verdict_text') or ''))}</b></p>"
        f"<p class='muted'>本轮 AI 样本 {int(market.get('ai_sample_count') or 0)} 条 ｜ "
        f"AI 点名同行 {int(market.get('rival_count') or 0)} 家"
        + (
            f"（{'、'.join(str(n) for n in (market.get('rival_names') or []))}）"
            if market.get("rival_names")
            else ""
        )
        + f" ｜ AI 在答却不提你 {int(market.get('uncovered_question_count') or 0)} 个问法 ｜ "
        f"本轮未覆盖 {int(market.get('blank_question_count') or 0)} 个问法</p>"
    )

    conclusion_html = "".join(
        f"<div class='card'><b>{esc(str(c.get('title') or ''))}</b>"
        f"<p style='margin:6px 0'>{esc(str(c.get('detail') or ''))}</p>"
        f"<div class='muted'>依据：{esc(str(c.get('basis') or ''))}</div></div>"
        for c in b4
    )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>{name} · 一键诊断报告</title>
<style>
  body{{margin:0;padding:28px;background:#f6f8fb;color:#14202f;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.6}}
  .wrap{{max-width:1040px;margin:0 auto}}
  .hero{{background:linear-gradient(135deg,#1b4d8f,#3b72d9);color:#fff;padding:24px 28px;border-radius:14px}}
  .sec{{background:#fff;border:1px solid #e6ebf2;border-radius:12px;padding:20px 24px;margin-top:16px;page-break-inside:avoid}}
  .card{{background:#fafbfd;border:1px solid #e6ebf2;border-radius:10px;padding:12px 16px;margin-top:10px}}
  .card.warn{{border-left:4px solid #d97706;background:#fffbeb}}
  .quote{{background:#fff;border-left:3px solid #3b72d9;padding:8px 12px;font-size:13px;color:#334155}}
  .muted{{font-size:12.5px;color:#64748b}}
  .tag{{display:inline-block;margin-left:6px;padding:1px 7px;border-radius:9px;background:#eef3fb;color:#1b4d8f;font-size:11.5px;white-space:nowrap}}
  table{{width:100%;border-collapse:collapse;font-size:13.5px}}
  th,td{{text-align:left;padding:9px 10px;border-bottom:1px solid #edf1f7;vertical-align:top}}
  th{{background:#fafbfd}}
  ul{{margin:6px 0;padding-left:20px}}
  a{{color:#1b4d8f;word-break:break-all}}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <h1 style="margin:0">{name} · 一键诊断报告</h1>
    <p style="margin:6px 0 0;opacity:.92">企业 GEO 现状 · 优势与短板 · 同行对照 · 市场与蓝海参考 ｜ 生成时间：{gen_at}</p>
    <p style="margin:4px 0 0;opacity:.88;font-size:13px">官网：{website} ｜ 主推产品：{prods} ｜ 目标客户：{targets}{(' ｜ 不接的单：' + excluded) if excluded else ''}</p>
    <p style="margin:4px 0 0;opacity:.88;font-size:13px">客户常问：{'、'.join(str(q) for q in questions) if questions else '未填写'}</p>
  </div>
  <div class="sec">
    <h2>一、企业现在在 AI 里是什么位置</h2>
    <p><b>实测结论：</b>{esc(str(b1.get("verdict_text") or ""))}</p>
    <p class="muted">实测通道：{esc(str(probe.get('channel_name') or '未运行'))}{_probe_mode_suffix(probe, esc)} ｜ 有效样本 {int(b1.get('total_samples') or 0)} 条 ｜ 提到你 {int(b1.get('self_mentioned_count') or 0)} 条 ｜ 真实引用网页 {int(probe.get('citation_count') or 0)} 条</p>
    {_probe_note_html(probe, esc)}
    <h3 style="margin:14px 0 4px">① 逐条问法：AI 有没有提到你（原话节选）</h3>
    <table><thead><tr><th style="width:220px">问法 / 来源</th><th style="width:140px">是否提到你</th><th>AI 回答节选</th></tr></thead><tbody>{quote_rows}</tbody></table>
    <h3 style="margin:14px 0 4px">② AI 现在推的是哪几家同行</h3>
    <table><thead><tr><th style="width:170px">同行</th><th style="width:170px">出现情况</th><th>AI 原话节选</th></tr></thead><tbody>{rival_rows}</tbody></table>
    {poison_html}
  </div>
  <div class="sec">
    <h2>二、企业优势与短板，以及同行凭什么被 AI 选中</h2>
    <h3 style="margin:6px 0 4px">企业优势（来自已采集的真实信息）</h3>
    {_strength_bullets(b2, esc)}
    <h3 style="margin:12px 0 4px">企业短板（AI 判断你时缺什么）</h3>
    {_bullets(list(b2.get("gaps") or []), esc, "暂未发现明显短板。")}
    <h3 style="margin:12px 0 4px">同行被 AI 优先推荐的依据</h3>
    <table><thead><tr><th style="width:170px">同行</th><th style="width:220px">AI 认它的依据</th><th>AI 原话节选</th></tr></thead><tbody>{edge_rows}</tbody></table>
    <h3 style="margin:12px 0 4px">AI 引用网页</h3>
    {citation_block}
  </div>
  <div class="sec">
    <h2>三、市场格局与蓝海参考（客户会怎么问 AI）</h2>
    {market_html}
    <table style="margin-top:10px"><thead><tr><th>问法</th><th style="width:110px">来源</th><th style="width:110px">采购意图</th><th style="width:120px">AI 覆盖</th><th>说明</th></tr></thead><tbody>{kw_rows}</tbody></table>
  </div>
  <div class="sec">
    <h2>四、三条诊断判断（供企业参考）</h2>
    {conclusion_html}
  </div>
  <p class="muted" style="margin-top:14px">口径说明：AI 原话来自真实联网问答的存证留痕，逐字保留、不做改写；标注“诊断样本问法”的问题由主推产品按采购口吻生成，不是客户原话；未拿到引用网页时会直接写明，不用公开搜索结果冒充 AI 引用。本报告只做诊断判断，不代表必须立即投入优化。</p>
</div>
</body>
</html>"""