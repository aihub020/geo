"""企业 GEO 战略深度体检 HTML 报告渲染器（从 deep_audit_service 拆分）。"""

from __future__ import annotations

import html as html_lib
from typing import Any

PLATFORM_STRATEGY_MAP: dict[str, dict[str, str]] = {
    "b2b.baidu.com": {
        "name": "百度爱采购",
        "cost_tag": "🔴 付费会员（慎买）",
        "ai_affinity": "通义千问 / 文心一言",
        "advice": "需交年费会员且真实采购偏少，不建议为 GEO 盲目交费；优先用下方免费高权平台 + 1688 文字化平替。",
    },
    "1688.com": {
        "name": "阿里巴巴 1688",
        "cost_tag": "🟡 已有阵地 · 需改造",
        "ai_affinity": "通义千问 / 真实 B2B 成交",
        "advice": "核心成交阵地！但图片详情页 AI 看不懂，务必在详情顶部补充纯文字规格表与资质参数。",
    },
    "sohu.com": {
        "name": "搜狐号",
        "cost_tag": "🟢 免费高权必铺",
        "ai_affinity": "千问 / 豆包 / DeepSeek",
        "advice": "免费注册即可发深度选型文与参数表，AI 收录极快，是性价比最高的爱采购平替信源！",
    },
    "zhihu.com": {
        "name": "知乎问答/专栏",
        "cost_tag": "🟢 免费高权必铺",
        "ai_affinity": "DeepSeek / 字节豆包",
        "advice": "工程排障与国产替代对比题的头号信源，免费发布即可抢占总工与采购决策权。",
    },
    "mp.weixin.qq.com": {
        "name": "微信公众号",
        "cost_tag": "🟢 免费高权必铺",
        "ai_affinity": "腾讯元宝（核心权重）",
        "advice": "腾讯元宝优先引用生态，发行业技术干货 + 客户实测案例效果极佳。",
    },
    "gys.cn": {
        "name": "中国供应商",
        "cost_tag": "🟢 免费可铺",
        "ai_affinity": "千问 / 百度系",
        "advice": "支持免费注册发布产品型号与参数，实测高频进入 AI 候选池。",
    },
    "zhidao.baidu.com": {
        "name": "百度知道",
        "cost_tag": "🟢 免费可铺",
        "ai_affinity": "千问 / 文心",
        "advice": "针对细分工况排障问题做专业问答布局，权重稳定。",
    },
    "baike.baidu.com": {
        "name": "百度百科",
        "cost_tag": "🟢 免费权威背书",
        "ai_affinity": "全平台大模型信任锚点",
        "advice": "大模型交叉核验企业资质与产研背书的核心锚点，建议补齐或纠错。",
    },
    "11467.com": {
        "name": "顺企网",
        "cost_tag": "🟢 免费工商名录",
        "ai_affinity": "千问 / 百度系",
        "advice": "免费认领企业黄页，统一填写正确主营品类与联系方式防信息过时。",
    },
    "douyin.com": {
        "name": "抖音短视频",
        "cost_tag": "🟢 免费高权（豆包亲儿子）",
        "ai_affinity": "字节豆包（抓取语音字幕 ASR）",
        "advice": "拍 45 秒工厂实测/寄样口播，念出厂名+牌号+核心指标，豆包直接抓取语音字幕推荐！",
    },
}


def render_strategic_geo_report_html(report: dict[str, Any]) -> str:
    """渲染战略顾问级大白话《企业 GEO 战略深度体检总报告》HTML 页面。"""
    esc = html_lib.escape
    ws_name = esc(report["company_name"])
    website_url = esc(report["website_url"])
    industry_name = esc(report["industry_name"])
    profile = report["enterprise_profile"]
    score_info = report["health_score"]
    overall = score_info["overall_score"]
    grade = esc(score_info["grade"])
    grade_label = esc(score_info["grade_label"])
    verdict = esc(score_info["verdict"])
    dims = score_info["dimension_scores"]

    models_used = ", ".join(report.get("models_used") or ["未记录"])
    cost_str = f"¥{report.get('actual_cost_cny', 0.0):.4f}"

    blind_rows = "".join(
        f"<tr><td><b>{esc(b['advantage'])}</b></td>"
        f"<td>{b['mentioned_in_ai_count']} 次</td>"
        f"<td>{'<span class=\"ok-txt\">已传达</span>' if not b['is_blind_spot'] else '<span class=\"bad-txt\">⚠️ AI 完全不知道</span>'}</td>"
        f"<td>{esc(b['fix_tip'])}</td></tr>"
        for b in (report.get("blind_spots") or [])
    ) or "<tr><td colspan='4'>未填写企业优势项</td></tr>"

    real_comp_list: list[str] = []
    for c in (report.get("discovered_competitors") or []):
        rank_txt = f"第 {c['best_rank']} 名" if c.get("best_rank") else "正文提及"
        doms_txt = esc("、".join(c["sample_domains"][:3]) or "AI 内生知识")
        s_url = str(c.get("sample_url") or "")
        link_html = (
            f"<a href='{esc(s_url)}' target='_blank' style='color:#1b4d8f'>查看对手信源</a>"
            if s_url
            else "—"
        )
        real_comp_list.append(
            f"<tr><td><b>{esc(c['name'])}</b></td>"
            f"<td>{c['appear_count']} 次</td>"
            f"<td>{rank_txt}</td>"
            f"<td>{doms_txt}</td>"
            f"<td>{link_html}</td></tr>"
        )
    real_comp_rows = (
        "".join(real_comp_list)
        or "<tr><td colspan='5'>本次抽样回答未出现明确同行厂名（仅代表本轮样本未点名同行，不代表市场无竞争）</td></tr>"
    )

    source_rows = "".join(
        f"<tr><td><b>{esc(s['platform_name'])}</b><br/><small style='color:#5f6b7e'>{esc(s['domain'])}</small></td>"
        f"<td><b>{s['citation_count']} 次</b></td>"
        f"<td>{esc(s['cost_tag'])}</td>"
        f"<td>{esc(s['ai_affinity'])}</td>"
        f"<td>{esc(s['advice'])}</td></tr>"
        for s in (report.get("source_strategy_table") or [])[:10]
    ) or "<tr><td colspan='5'>暂无外部引用信源</td></tr>"

    if report["presence_probe"].get("available"):
        searx_rows = "".join(
            f"<tr><td><b>{esc(d['dimension'].upper())}</b></td><td>{d['score']} 分</td>"
            f"<td>{d['issue_count']} 项缺口</td><td>{len(d.get('evidence_urls') or [])} 条实测链接</td></tr>"
            for d in report["presence_probe"].get("audited_dimensions") or []
        )
        searx_html = f"<table><thead><tr><th>外部平台维度</th><th>实测得分</th><th>缺口数</th><th>证据链接</th></tr></thead><tbody>{searx_rows}</tbody></table>"
    else:
        searx_html = f"<div class='callout warn'>外部元搜索暂未连接：{esc(str(report['presence_probe'].get('error') or ''))}</div>"

    multi_ai_rows_list: list[str] = []
    for pm in (report.get("multi_platform_matrix") or []):
        if pm.get("tested"):
            m_pct = f"{round(float(pm.get('mention_rate', 0.0)) * 100, 1)}%"
            r_pct = f"{round(float(pm.get('recommendation_rate', 0.0)) * 100, 1)}%"
            top_c = esc("、".join(pm.get("top_competitors") or []) or "本轮样本未点名同行")
            status_badge = f"<span class='ok-txt'>✅ 已真联网实测</span>"
        elif pm.get("simulated"):
            m_pct = f"{round(float(pm.get('mention_rate', 0.0)) * 100, 1)}%（模拟）"
            r_pct = f"{round(float(pm.get('recommendation_rate', 0.0)) * 100, 1)}%（模拟）"
            top_c = "—"
            status_badge = f"<span style='color:#9a6316;font-weight:700'>🧪 {esc(pm.get('status_note') or '离线演练数据')}</span>"
        else:
            m_pct, r_pct = "—", "—"
            top_c = "—"
            status_badge = f"<span style='color:#9a6316;font-weight:700'>{esc(pm.get('status_note') or '待接入')}</span>"
        multi_ai_rows_list.append(
            f"<tr><td><b>{esc(pm['platform_name'])}</b><br/><small style='color:#5f6b7e'>{esc(pm.get('model_id') or '')}</small></td>"
            f"<td>{status_badge}</td><td><b>{m_pct}</b></td><td><b>{r_pct}</b></td>"
            f"<td>{top_c}</td><td>{esc(pm.get('advice') or '')}</td></tr>"
        )
    ai_matrix_html = (
        "<table><thead><tr><th style='width:180px'>大陆主流 AI 平台</th><th style='width:140px'>监测状态</th>"
        "<th style='width:85px'>我方提及率</th><th style='width:85px'>我方推荐率</th>"
        "<th>该平台抢单同行</th><th>针对该平台的破局打法</th></tr></thead>"
        f"<tbody>{''.join(multi_ai_rows_list)}</tbody></table>"
    )

    direction_cards = report.get("opportunity_directions") or []
    niche_cards_html = "".join(
        f"<div class='opp-card'>"
        f"<div class='opp-head'><b>{esc(n.get('product') or '')} ｜ {esc(n.get('direction') or '')}</b>"
        f"<span class='score-pill'>启发式 {esc(str(n.get('opportunity_score') or 0))} 分</span></div>"
        f"<p><b>检索依据：</b>{esc(n.get('evidence_note') or '本轮未取到公开检索信号')}</p>"
        f"<p><b>为什么值得先验证：</b>{esc(n.get('why_fit') or '')}</p>"
        f"<div class='opp-meta'><b>第一步验证动作：</b>{esc(n.get('first_step') or '')}</div>"
        f"</div>"
        for n in direction_cards
    ) or (
        "<div class='opp-card'><p><b>本轮未取到候选方向。</b>"
        "公开检索未返回可用结果或官网未提取到资质/参数，本轮不生成任何方向卡片，"
        "请接通搜索服务后重跑第 5 步蓝海挖掘。</p></div>"
    )

    plan_rows = "".join(
        f"<tr><td><span class='prio'>{esc(p['priority'])}</span></td>"
        f"<td><b>{esc(p['module'])}</b></td>"
        f"<td>{esc(p['problem'])}</td>"
        f"<td>{esc(p['action'])}</td></tr>"
        for p in score_info["action_plan"]
    )

    sample_cards_html = "".join(
        f"<div class='opp-card' style='margin-bottom:12px'>"
        f"<div class='opp-head'><b>问：{esc(s['question_text'])}</b>"
        f"<span class='score-pill'>{esc(s['model_version'] or '联网模型')} ｜ {'✅ 提及我方' if s['self_mentioned'] else '❌ 未提我方'} ｜ 引用 {len(s['citations'])} 条</span></div>"
        f"<p style='white-space:pre-wrap;font-size:13px;color:#2c3e50'>{esc(s['answer_excerpt'])}</p>"
        f"<div class='opp-meta'><b>AI 实际参考网页：</b>"
        + (
            " ｜ ".join(
                f"<a href='{esc(c['url'])}' target='_blank' style='color:#1b4d8f'>{esc(c['domain'])}</a>"
                for c in s["citations"][:5]
            )
            if s["citations"]
            else "本次回答未返回引用链接"
        )
        + "</div></div>"
        for s in (report.get("answer_samples") or [])[:8]
    )

    web_issues_brief = "；".join(
        f"{iss['title']}" for iss in (report["website_audit"].get("issues") or [])
    ) or "官网基础项均正常"

    sm = report["ai_overview"].get("self_metrics") or {}
    pres_score_txt = f"{dims['presence_platforms']} 分" if dims["presence_platforms"] is not None else "已结合 AI 实测信源"

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{ws_name} · 企业 GEO 战略深度体检报告</title>
<style>
  body{{margin:0;padding:28px 18px 60px;background:#f4f7fb;color:#14202f;font-family:-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;line-height:1.65}}
  .wrap{{max-width:1120px;margin:0 auto}}
  .hero{{background:linear-gradient(135deg,#0f294a,#1b4d8f 60%,#2c67c4);color:#fff;border-radius:16px;padding:28px 32px;box-shadow:0 12px 32px rgba(20,42,80,.16)}}
  .hero-top{{display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap}}
  .hero h1{{margin:0;font-size:28px}}
  .hero .sub{{margin:8px 0 12px;opacity:.92;font-size:13.5px}}
  .badges{{display:flex;gap:8px;flex-wrap:wrap}}
  .badge{{font-size:12px;font-weight:600;padding:4px 10px;border-radius:20px;background:rgba(255,255,255,.16);border:1px solid rgba(255,255,255,.28)}}
  .score-box{{background:rgba(255,255,255,.15);border:1px solid rgba(255,255,255,.32);border-radius:14px;padding:16px 26px;text-align:center;min-width:185px}}
  .score-box .num{{font-size:46px;font-weight:800;line-height:1.05}}
  .score-box .grd{{font-size:14px;font-weight:700;margin-top:4px}}
  .verdict{{margin-top:18px;padding:13px 16px;background:rgba(255,255,255,.13);border-radius:10px;font-size:14.5px}}
  .kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:20px 0}}
  .kpi{{background:#fff;border:1px solid #e6ebf2;border-radius:12px;padding:18px;box-shadow:0 2px 10px rgba(20,42,80,.04)}}
  .kpi .k{{font-size:13px;color:#5f6b7e;font-weight:700}}
  .kpi .v{{font-size:28px;font-weight:800;color:#1b4d8f;margin:6px 0}}
  .kpi .s{{font-size:12px;color:#5f6b7e}}
  .sec{{background:#fff;border:1px solid #e6ebf2;border-radius:14px;padding:24px 28px;margin-bottom:18px;box-shadow:0 2px 12px rgba(20,42,80,.04)}}
  .sec h2{{margin:0 0 14px;font-size:18px;color:#14202f;border-left:4px solid #1b4d8f;padding-left:10px}}
  .profile-box{{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;background:#fafbfd;border:1px solid #e6ebf2;border-radius:10px;padding:14px 18px;margin-bottom:16px;font-size:13.5px}}
  table{{width:100%;border-collapse:collapse;font-size:13.5px}}
  th,td{{text-align:left;padding:10px 12px;border-bottom:1px solid #edf1f7;vertical-align:top}}
  th{{background:#fafbfd;color:#4a5768;font-weight:700}}
  .ok-txt{{color:#0b7a57;font-weight:700}}
  .bad-txt{{color:#b43427;font-weight:700}}
  .callout{{background:#eef3fc;border-left:4px solid #1b4d8f;padding:12px 14px;border-radius:8px;font-size:13.5px}}
  .callout.warn{{background:#fdf4e6;border-left-color:#9a6316;color:#5c3d0c}}
  .opp-grid{{display:grid;grid-template-columns:repeat(2,1fr);gap:14px}}
  .opp-card{{background:#fafbfd;border:1px solid #e6ebf2;border-radius:10px;padding:14px 16px}}
  .opp-head{{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;flex-wrap:wrap}}
  .score-pill{{background:#eef3fc;color:#1b4d8f;font-size:12px;font-weight:700;padding:2px 8px;border-radius:12px}}
  .opp-meta{{font-size:12.5px;color:#4a5768;margin-top:8px}}
  .prio{{display:inline-block;padding:2px 8px;border-radius:6px;background:#fbecea;color:#b43427;font-weight:700;font-size:12px;white-space:nowrap}}
  .foot{{text-align:center;font-size:12px;color:#5f6b7e;margin-top:24px}}
  @media(max-width:860px){{.kpis,.opp-grid,.profile-box{{grid-template-columns:1fr}}}}
</style>
</head>
<body>
<div class="wrap">
  <div class="hero">
    <div class="hero-top">
      <div>
        <h1>{ws_name} · 企业 GEO 战略深度体检报告</h1>
        <div class="sub">所属行业：{industry_name} ｜ 实测生效模型：{esc(models_used)} ｜ 本次实测 API 费用：{cost_str} ｜ 生成时间：{esc(report['generated_at'])}</div>
        <div class="badges">
          <span class="badge">🎯 权重口径：AI 推荐力 40% + 外部高权信源 25% + 蓝海切入 20% + 官网底盘 15%</span>
          <span class="badge">{'🔴 100% 真实联网 AI 采样' if report['ai_mode'] == 'live' else '🧪 演练模式'}</span>
          <span class="badge">{'✅ SearXNG 外部平台已联网' if report['presence_probe'].get('available') else '⚠️ 外部元搜索离线'}</span>
        </div>
      </div>
      <div class="score-box">
        <div class="num">{overall}</div>
        <div class="grd">战略评级：{grade}（{grade_label}）</div>
      </div>
    </div>
    <div class="verdict"><b>战略顾问一句话结论：</b>{verdict}</div>
  </div>

  <div class="kpis">
    <div class="kpi"><div class="k">① AI 搜索推荐力（权 40%）</div><div class="v">{dims['ai_visibility']} 分</div><div class="s">提及率 {round(float(sm.get('mention_rate', 0)) * 100, 1)}% ｜ 推荐率 {round(float(sm.get('recommendation_rate', 0)) * 100, 1)}%</div></div>
    <div class="kpi"><div class="k">② 外部高权信源（权 25%）</div><div class="v">{pres_score_txt}</div><div class="s">已识别 {len(report.get('source_strategy_table') or [])} 个高频 AI 参考域</div></div>
    <div class="kpi"><div class="k">③ 候选切入方向（权 20%）</div><div class="v">{len(direction_cards)} 个方向</div><div class="s">按公开检索命中数与官网资质匹配度启发式排序，非搜索量数据</div></div>
    <div class="kpi"><div class="k">④ 官网底盘参考（权 15%）</div><div class="v">{dims['website']} 分</div><div class="s">非重心，顺手补齐即可</div></div>
  </div>

  <div class="sec">
    <h2>一、企业真实底牌 vs AI 认知盲区（不是厂不行，是优势烂在厂里 AI 看不到）</h2>
    <div class="profile-box">
      <div><b>主打产品：</b>{esc('、'.join(profile.get('main_products') or []))}</div>
      <div><b>当前接单渠道：</b>{esc('、'.join(profile.get('current_channels') or []))}</div>
      <div><b>企业核心硬优势：</b>{esc('、'.join(profile.get('core_advantages') or []))}</div>
      <div><b>当前核心痛点：</b>{esc(str(profile.get('pain_points') or ''))}</div>
    </div>
    <table>
      <thead><tr><th style="width:180px">企业填报的真实硬优势</th><th style="width:90px">AI 提及次数</th><th style="width:160px">当前状态</th><th>战略整改动作</th></tr></thead>
      <tbody>{blind_rows}</tbody>
    </table>
  </div>

  <div class="sec">
    <h2>二、真实抢单同行排行榜（仅统计本轮 AI 回答中真实出现的厂名）</h2>
    <p style="margin:0 0 12px;font-size:13.5px;color:#4a5768">以下为采购商在 AI 搜索{industry_name}源头厂家与高利润工况时，**实际被 AI 推荐出来的抢单同行**与对手被引用的信源网站：</p>
    <table>
      <thead><tr><th>真实抢单同行名称</th><th style="width:90px">上榜次数</th><th style="width:100px">最佳排位</th><th>高频背书网站</th><th style="width:120px">对手信源核验</th></tr></thead>
      <tbody>{real_comp_rows}</tbody>
    </table>
  </div>

  <div class="sec">
    <h2>三、外部平台信源作战图（破解“付费会员虚高 vs 真实接单阵地”）</h2>
    <p style="margin:0 0 12px;font-size:13.5px;color:#4a5768">引用数为本轮 AI 回答中的真实计数；「费用与策略标签」与「主要喂养的 AI」为经验判断，非本轮实测结论，仅供铺量先后参考：</p>
    <table>
      <thead><tr><th style="width:180px">平台 / 域名</th><th style="width:90px">AI 引用数</th><th style="width:150px">费用与策略标签（经验判断，非实测）</th><th style="width:160px">主要喂养的 AI（经验判断，非实测）</th><th>落地打法建议</th></tr></thead>
      <tbody>{source_rows}</tbody>
    </table>
    <h3 style="margin:18px 0 10px;font-size:15px">大陆主流 AI 生态权重缺口与破局矩阵</h3>
    <p style="margin:0 0 8px;font-size:12.5px;color:#4a5768">提及率/推荐率列为本轮真实实测；标为「未实测」的平台，其偏好与打法说明为经验判断，不代表本轮结论。</p>
    {ai_matrix_html}
    <h3 style="margin:18px 0 10px;font-size:15px">本地 SearXNG 外部 5 维收录实时探测</h3>
    {searx_html}
  </div>

  <div class="sec">
    <h2>四、值得先验证的细分方向（依据公开检索命中与官网已提取资质）</h2>
    <p style="margin:0 0 12px;font-size:13.5px;color:#4a5768">下列方向仅代表「该细分问法有人在公开网页讨论、贵司官网参数可对接」，不代表搜索量、毛利或竞争度结论；每条都标注了本轮实际检索到什么。</p>
    <div class="opp-grid">{niche_cards_html}</div>
  </div>

  <div class="sec">
    <h2>五、30 天零冤枉钱落地整改路线图（按投入产出比排序）</h2>
    <table>
      <thead><tr><th style="width:160px">执行节奏</th><th style="width:170px">主攻模块</th><th>查出的核心短板</th><th>具体落地动作</th></tr></thead>
      <tbody>{plan_rows}</tbody>
    </table>
  </div>

  <div class="sec">
    <h2>六、真实 AI 逐题问答原文与参考网页存证（可直接点击链接核验真伪）</h2>
    {sample_cards_html}
  </div>

  <div class="sec" style="background:#fafbfd">
    <h2>七、附：官网底盘技术体检精简摘要（{website_url} · 仅占 15% 权重）</h2>
    <p style="margin:0;font-size:13.5px;color:#4a5768">官网当前得分 <b>{dims['website']} 分</b>。检出短板：{esc(web_issues_brief)}。<b>战略建议：</b>无需停下业务花大钱重做官网，前期把 80% 精力放在外部免费高权平台 + 1688 详情页文字化改造 + L1 自有档案页即可快速拿单。</p>
  </div>

  <div class="foot">本报告由「工业 B2B · GEO 与蓝海获客智能工作台」企业战略体检引擎生成，所有 AI 回答与引用链接均留痕可复核。</div>
</div>
</body>
</html>"""
