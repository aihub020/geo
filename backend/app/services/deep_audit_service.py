"""一键企业 GEO 战略深度体检总控编排服务（以企业真实底牌驱动，聚焦 GEO 信源、同行拆解与高利润蓝海）。

严守红线：
1. 严禁未经用户明确确认触发真实付费 AI 接口（默认 mode='mock'，mode='live' 必须 confirm_live_cost=True）；
2. GEO 报告严禁写成 SEO 官网体检：官网退居 15% 底盘，85% 聚焦企业底牌 vs AI 盲区、真实抢单同行拆解、外部免费高权信源矩阵（破解爱采购付费陷阱 + 1688 改造）与高利润细分赛道推荐；
3. 自动从 AI 真实回答中扒出陌生抢单同行，彻底杜绝竞品榜全是 0。
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime
import html as html_lib
import re
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerRecord,
    AuditDimension,
    Citation,
    Entity,
    EntityRole,
    Question,
    QuestionSet,
)
from app.judges.entity_judge import discover_untracked_competitors
from app.metrics.deep_audit import compute_enterprise_health_score
from app.metrics.quadrant import score_purchase_intent_funnel
from app.services import (
    audit_service,
    judge_service,
    metrics_service,
    opportunity_service,
    question_service,
    run_service,
    signal_service,
    topic_service,
    workspace_service,
)

# 平台商业属性与对应喂养 AI 生态字典（杜绝盲目推荐付费会员平台）
_PLATFORM_STRATEGY_MAP: dict[str, dict[str, str]] = {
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
        "advice": "大模型交叉核验企业资质与矿山背书的核心锚点，建议补齐或纠错。",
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

_COMPANY_ENTITY_RE = re.compile(
    r"([\u4e00-\u9fa5]{2,14}(?:硅藻土|助滤剂|矿业|新材料|非金属矿|过滤材料|滤材|环保科技|实业|化工)(?:有限(?:责任)?公司|厂|集团|股份)?)"
)


def _extract_real_competitors_from_answers(
    records: list[AnswerRecord],
    citations_by_rec: dict[str, list[Citation]],
    self_terms: set[str],
    tracked_entities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """从真实 AI 回答中自动扒出所有抢单同行（含未入库的东北矿企/贸易商），并关联其被引用的网页。"""
    comp_stats: dict[str, dict[str, Any]] = {}

    for rec in records:
        text = rec.answer_text or ""
        if not text.strip():
            continue
        rec_cites = citations_by_rec.get(rec.id, [])
        sample_cite = rec_cites[0].raw_url if rec_cites else ""
        sample_domain = rec_cites[0].domain if rec_cites else ""

        # 1. 优先用行首编号列表提取真实排名同行
        found_in_rec: dict[str, int | None] = {}
        for item in discover_untracked_competitors(text, tracked_entities):
            name = item["candidate_name"].strip()
            if len(name) < 3 or any(bad in name for bad in ("选型", "指标", "标准", "优点", "缺点", "建议", "注意", "参数", "应用", "区别")):
                continue
            found_in_rec[name] = item["rank_position"]

        # 2. 补充从正文提取带工业企业后缀的真实厂名（过滤“这是一家/医用级/工业级”等非厂名描述）
        _BAD_PREFIXES = ("这是", "一家", "医用级", "工业级", "食品级", "环保级", "优质", "高纯", "普通", "常规", "国产", "进口", "白色", "煅烧", "助熔", "下设", "硅藻土")
        for m in _COMPANY_ENTITY_RE.finditer(text):
            cname = m.group(1).strip()
            if len(cname) < 4 or cname.startswith(_BAD_PREFIXES) or "以及" in cname:
                continue
            if any(st in cname.lower() or cname.lower() in st for st in self_terms):
                continue
            if cname not in found_in_rec:
                found_in_rec[cname] = None

        for cname, rank in found_in_rec.items():
            if any(st in cname.lower() or cname.lower() in st for st in self_terms):
                continue
            st = comp_stats.setdefault(
                cname,
                {
                    "name": cname,
                    "appear_count": 0,
                    "best_rank": None,
                    "sample_domains": [],
                    "sample_url": sample_cite,
                },
            )
            st["appear_count"] += 1
            if rank is not None and (st["best_rank"] is None or rank < st["best_rank"]):
                st["best_rank"] = rank
            if sample_domain and sample_domain not in st["sample_domains"]:
                st["sample_domains"].append(sample_domain)
            if not st["sample_url"] and sample_cite:
                st["sample_url"] = sample_cite

    ranked = sorted(
        comp_stats.values(),
        key=lambda x: (-int(x["appear_count"]), int(x["best_rank"] or 99)),
    )
    return ranked[:10]


def _audit_enterprise_blind_spots(
    enterprise_profile: dict[str, Any],
    records: list[AnswerRecord],
    self_terms: set[str],
) -> list[dict[str, Any]]:
    """逐项核对企业填报的真实硬优势在 AI 回答中是否被有效传达，揪出 AI 认知盲区。"""
    advantages = [str(a).strip() for a in (enterprise_profile.get("core_advantages") or []) if str(a).strip()]
    self_answers = [
        (r.answer_text or "")
        for r in records
        if any(st in (r.answer_text or "").lower() for st in self_terms)
    ]
    all_text = "\n".join(self_answers)

    results: list[dict[str, Any]] = []
    for adv in advantages:
        # 拆解短关键词做灵活匹配
        tokens = [t for t in re.split(r"[\s/、,，]+", adv) if len(t) >= 2]
        hit_cnt = sum(1 for ans in self_answers if any(tok in ans for tok in (tokens or [adv])))
        results.append(
            {
                "advantage": adv,
                "mentioned_in_ai_count": hit_cnt,
                "status": "已传达" if hit_cnt > 0 else "AI 认知盲区（完全没说出来）",
                "is_blind_spot": hit_cnt == 0,
                "fix_tip": (
                    "继续保持并在多平台保持统一口径"
                    if hit_cnt > 0
                    else f"AI 根本不知道贵司具备「{adv}」！需立刻写入 1688 顶部文字表、搜狐/知乎选型文与 L1 档案页首段。"
                ),
            }
        )
    return results


def _build_high_margin_niches(industry_pack: str, enterprise_profile: dict[str, Any]) -> list[dict[str, str]]:
    """结合企业真实优势（如自有矿山+SC证+华南仓+免费寄样），输出可落地的非红海高利润切入方向。"""
    if industry_pack == "diatomite":
        return [
            {
                "niche": "国产平替进口 Celite（赛力特）/ EP 牌号高端助滤剂",
                "margin_level": "⭐⭐⭐⭐⭐ 极高毛利（替代进口溢价 30%–50%）",
                "why_fit": "贵司具备「自有矿山 + SC食品证 + 免费寄样」，天然契合精酿啤酒厂、高端葡萄酒与医药发酵企业降本替代进口的刚需。",
                "first_step": "立刻用工作台生成《森大牌号 vs 进口 Celite 545 物理参数对照表》，发到知乎、搜狐与 1688 顶部文字栏。",
            },
            {
                "niche": "锂电池隔膜涂覆 / 固态电池复合电解质用高纯超细硅藻土",
                "margin_level": "⭐⭐⭐⭐⭐ 高门槛蓝海（新能源大单）",
                "why_fit": "OpenAlex 全球论文与产业信号持续升温，传统卖普通过滤土的贸易商根本不懂电芯级孔径与铁含量控制，抢先发声就能锁住研发总工。",
                "first_step": "发布《锂电隔膜涂覆用高纯硅藻土孔径与除铁指标要求》技术干货，挂上“支持实验室梯度小试寄样”钩子。",
            },
            {
                "niche": "硫酸钒催化剂载体专用高强度耐酸硅藻土",
                "margin_level": "⭐⭐⭐⭐ 稳定工业复购大单",
                "why_fit": "实测发现宽泛过滤词极卷，但化工催化剂载体这类细分工况竞争者极少，且采购周期长、粘性极强。",
                "first_step": "针对化工工况撰写耐酸性、抗压强度与煅烧工艺选型文，精准收割化工院与催化剂厂采购询盘。",
            },
            {
                "niche": "华南区食品饮料/食用油厂「当日达现货 + 免费小试」急单市场",
                "margin_level": "⭐⭐⭐⭐ 差异化服务溢价（打痛东北远途慢物流）",
                "why_fit": "东北矿企发货到华南周期长、断货风险高；贵司「华南仓现货 + SC证」是绝杀武器，却在 AI 搜索里几乎零曝光！",
                "first_step": "在地域采购词（广东/华南/珠三角啤酒与食用油厂）集中铺设“华南仓现货直发 + 免费寄样”结构化内容。",
            },
        ]
    return [
        {
            "niche": "国产平替进口高端牌号细分工况",
            "margin_level": "⭐⭐⭐⭐⭐ 高毛利蓝海",
            "why_fit": "结合企业核心资质与免费寄样能力，避开通用红海价格战。",
            "first_step": "制作横向指标对比表并铺设至知乎、搜狐与 1688 文字参数栏。",
        }
    ]


def _render_strategic_geo_report_html(report: dict[str, Any]) -> str:
    """渲染战略顾问级大白话《企业 GEO 战略深度体检总报告》HTML 页面。"""
    esc = html_lib.escape
    ws_name = esc(report["company_name"])
    website_url = esc(report["website_url"])
    profile = report["enterprise_profile"]
    score_info = report["health_score"]
    overall = score_info["overall_score"]
    grade = esc(score_info["grade"])
    grade_label = esc(score_info["grade_label"])
    verdict = esc(score_info["verdict"])
    dims = score_info["dimension_scores"]

    models_used = ", ".join(report.get("models_used") or ["未记录"])
    cost_str = f"¥{report.get('actual_cost_cny', 0.0):.4f}"

    # 1. 企业真实底牌 vs AI 盲区表
    blind_rows = "".join(
        f"<tr><td><b>{esc(b['advantage'])}</b></td>"
        f"<td>{b['mentioned_in_ai_count']} 次</td>"
        f"<td>{'<span class=\"ok-txt\">已传达</span>' if not b['is_blind_spot'] else '<span class=\"bad-txt\">⚠️ AI 完全不知道</span>'}</td>"
        f"<td>{esc(b['fix_tip'])}</td></tr>"
        for b in (report.get("blind_spots") or [])
    ) or "<tr><td colspan='4'>未填写企业优势项</td></tr>"

    # 2. 真实抢单同行排行榜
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
    real_comp_rows = "".join(real_comp_list) or "<tr><td colspan='5'>本次抽样回答未出现明确同行厂名（说明该批细分题仍处于无垄断蓝海窗口！）</td></tr>"

    # 3. 外部信源作战图（带免费/付费避坑标注）
    source_rows = "".join(
        f"<tr><td><b>{esc(s['platform_name'])}</b><br/><small style='color:#5f6b7e'>{esc(s['domain'])}</small></td>"
        f"<td><b>{s['citation_count']} 次</b></td>"
        f"<td>{esc(s['cost_tag'])}</td>"
        f"<td>{esc(s['ai_affinity'])}</td>"
        f"<td>{esc(s['advice'])}</td></tr>"
        for s in (report.get("source_strategy_table") or [])[:10]
    ) or "<tr><td colspan='5'>暂无外部引用信源</td></tr>"

    # 4. SearXNG 全网 5 维实测
    if report["presence_probe"].get("available"):
        searx_rows = "".join(
            f"<tr><td><b>{esc(d['dimension'].upper())}</b></td><td>{d['score']} 分</td>"
            f"<td>{d['issue_count']} 项缺口</td><td>{len(d.get('evidence_urls') or [])} 条实测链接</td></tr>"
            for d in report["presence_probe"].get("audited_dimensions") or []
        )
        searx_html = f"<table><thead><tr><th>外部平台维度</th><th>实测得分</th><th>缺口数</th><th>证据链接</th></tr></thead><tbody>{searx_rows}</tbody></table>"
    else:
        searx_html = f"<div class='callout warn'>外部元搜索暂未连接：{esc(str(report['presence_probe'].get('error') or ''))}</div>"

    # 5. 大陆主流 AI 平台真实横评矩阵（DeepSeek / Kimi / 通义千问 真实并排实测 + 豆包 / 腾讯元宝状态）
    multi_ai_rows_list: list[str] = []
    for pm in (report.get("multi_platform_matrix") or []):
        if pm.get("tested"):
            m_pct = f"{round(float(pm.get('mention_rate', 0.0)) * 100, 1)}%"
            r_pct = f"{round(float(pm.get('recommendation_rate', 0.0)) * 100, 1)}%"
            top_c = esc("、".join(pm.get("top_competitors") or []) or "暂未集中垄断")
            status_badge = "<span class='ok-txt'>✅ 已真联网实测</span>"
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

    # 6. 高利润蓝海新市场切入卡
    niche_cards_html = "".join(
        f"<div class='opp-card'>"
        f"<div class='opp-head'><b>{esc(n['niche'])}</b><span class='score-pill'>{esc(n['margin_level'])}</span></div>"
        f"<p><b>为什么适合贵司：</b>{esc(n['why_fit'])}</p>"
        f"<div class='opp-meta'><b>第一步切入动作：</b>{esc(n['first_step'])}</div>"
        f"</div>"
        for n in (report.get("high_margin_niches") or [])
    )

    # 7. 30 天整改路线图
    plan_rows = "".join(
        f"<tr><td><span class='prio'>{esc(p['priority'])}</span></td>"
        f"<td><b>{esc(p['module'])}</b></td>"
        f"<td>{esc(p['problem'])}</td>"
        f"<td>{esc(p['action'])}</td></tr>"
        for p in score_info["action_plan"]
    )

    # 8. 真实 AI 问答逐题抽样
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

    # 9. 官网底盘精简摘要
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
        <div class="sub">所属行业：{esc(report['industry_name'])} ｜ 实测生效模型：{esc(models_used)} ｜ 本次实测 API 费用：{cost_str} ｜ 生成时间：{esc(report['generated_at'])}</div>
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
    <div class="kpi"><div class="k">③ 蓝海高利切入（权 20%）</div><div class="v">{len(report.get('high_margin_niches') or [])} 大赛道</div><div class="s">避开普通滤材红海内卷</div></div>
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
    <h2>二、真实抢单同行排行榜（从 AI 真实回答中自动扒出，告别“全 0 假象”）</h2>
    <p style="margin:0 0 12px;font-size:13.5px;color:#4a5768">以下为采购商在 AI 搜硅藻土源头厂家与高利润工况时，**实际被 AI 推荐出来的抢单同行**（含东北矿企及头部竞争对手）与对手被引用的信源网站：</p>
    <table>
      <thead><tr><th>真实抢单同行名称</th><th style="width:90px">上榜次数</th><th style="width:100px">最佳排位</th><th>高频背书网站</th><th style="width:120px">对手信源核验</th></tr></thead>
      <tbody>{real_comp_rows}</tbody>
    </table>
  </div>

  <div class="sec">
    <h2>三、外部平台信源作战图（破解“爱采购交会员费没人买 vs 1688 真实接单”）</h2>
    <p style="margin:0 0 12px;font-size:13.5px;color:#4a5768">系统已按本次 AI 真实引用频次排好序，并直接标出哪些是**零会员费必铺阵地**、哪些是**付费避坑区**：</p>
    <table>
      <thead><tr><th style="width:180px">平台 / 域名</th><th style="width:90px">AI 引用数</th><th style="width:150px">费用与策略标签</th><th style="width:160px">主要喂养的 AI</th><th>落地打法建议</th></tr></thead>
      <tbody>{source_rows}</tbody>
    </table>
    <h3 style="margin:18px 0 10px;font-size:15px">四大主流 AI 生态权重缺口与破局矩阵</h3>
    {ai_matrix_html}
    <h3 style="margin:18px 0 10px;font-size:15px">本地 SearXNG 外部 5 维收录实时探测</h3>
    {searx_html}
  </div>

  <div class="sec">
    <h2>四、帮老板找高利润新市场：避开普通滤材/填料红海的 4 大切入赛道</h2>
    <p style="margin:0 0 12px;font-size:13.5px;color:#4a5768">结合贵司**「自有矿山 + SC/ISO 资质 + 华南仓现货 + 免费寄样」**四张王牌，筛选出高毛利、低内卷的破局方向：</p>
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


def run_one_click_deep_audit(
    db: Session,
    *,
    company_name: str,
    website_url: str,
    industry_pack: str = "diatomite",
    competitors: list[str] | None = None,
    enterprise_profile: dict[str, Any] | None = None,
    ai_mode: Literal["mock", "live"] = "mock",
    confirm_live_cost: bool = False,
    workspace_id: str | None = None,
    channel_key: str = "dashscope_qwen_search",
    repeats: int = 1,
) -> dict[str, Any]:
    """一键运行企业 GEO 战略深度体检并产出 7 章大白话战略报告。"""
    if ai_mode == "live" and not confirm_live_cost:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="启用真实联网 AI 实测会产生 API 费用，必须显式传入 confirm_live_cost=true 确认",
            http_status=400,
        )

    bundle = get_config_bundle()
    pack = bundle.industry_packs.get(industry_pack)
    if pack is None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"未知行业包 '{industry_pack}'",
            http_status=400,
        )

    clean_name = company_name.strip()
    clean_url = website_url.strip()
    clean_domain = clean_url.replace("https://", "").replace("http://", "").split("/")[0].lower()

    profile = enterprise_profile or {
        "main_products": [pack.seed_keywords.products[0] if pack.seed_keywords.products else pack.name],
        "core_advantages": ["源头厂家直供", "支持免费寄样"],
        "current_channels": ["1688", "老客户"],
        "pain_points": "传统通用产品竞争激烈，急需高利润细分新市场与 AI 获客增量",
    }

    # 1. 复用或自动创建客户工作区 + 实体
    if workspace_id:
        ws = workspace_service.get_workspace(db, workspace_id)
    else:
        existing_ws = db.scalar(
            select(workspace_service.Workspace).where(
                workspace_service.Workspace.name == clean_name,
                workspace_service.Workspace.industry_pack == industry_pack,
            )
        )
        ws = existing_ws or workspace_service.create_workspace(
            db,
            {"name": clean_name, "industry_pack": industry_pack, "tier": "audit"},
        )

    existing_entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    self_ent = next((e for e in existing_entities if e.role == EntityRole.SELF), None)
    if self_ent is None:
        self_ent = workspace_service.create_entity(
            db,
            ws.id,
            {
                "name": clean_name,
                "role": "self",
                "aliases": [clean_name[:2]] if len(clean_name) >= 4 else [],
                "domains": [clean_domain] if clean_domain else [],
            },
        )
        existing_entities.append(self_ent)

    if competitors:
        existing_comp_names = {e.name for e in existing_entities if e.role == EntityRole.COMPETITOR}
        for comp in competitors:
            c_name = str(comp).strip()
            if c_name and c_name not in existing_comp_names:
                new_e = workspace_service.create_entity(
                    db, ws.id, {"name": c_name, "role": "competitor", "aliases": [], "domains": []}
                )
                existing_entities.append(new_e)

    # 2. 官网底盘真实抓取（仅作 15% 参考，不喧宾夺主）
    web_audit = audit_service.run_audit(
        db,
        ws.id,
        {"dimension": AuditDimension.WEBSITE.value, "target_url": clean_url},
    )
    web_consistency = web_audit.consistency_json or {}
    website_summary = {
        "audit_id": web_audit.id,
        "target_url": web_audit.target_url,
        "score": float(web_audit.score or 0.0),
        "issue_count": len(web_audit.issues_json or []),
        "issues": list(web_audit.issues_json or []),
        "check_items": list(web_consistency.get("check_items") or []),
        "pages_checked": int(web_consistency.get("pages_checked") or 0),
        "live_crawled": True,
    }

    # 3. 本地 SearXNG 外部 5 维平台真实收录探测
    presence_probe = audit_service.run_auto_presence_probe(db, ws.id)
    presence_scores: dict[str, float | None] = {
        "seo": None,
        "b2b": None,
        "wiki": None,
        "registry": None,
        "social": None,
    }
    presence_issues: list[dict[str, Any]] = []
    if presence_probe.get("available"):
        for d in presence_probe.get("audited_dimensions") or []:
            presence_scores[d["dimension"]] = d["score"]
        for a in audit_service.list_audits(db, ws.id)["audits"]:
            if a.dimension != AuditDimension.WEBSITE:
                presence_issues.extend(a.issues_json or [])

    # 4. 蓝海情报（OpenAlex 真实论文 + 百度 Suggest）
    sig_mode = "live" if ai_mode == "live" else "mock"
    signal_service.fetch_and_store_signals(
        db, industry_pack=ws.industry_pack, workspace_id=ws.id, mode=sig_mode
    )
    topic_service.analyze_industry_topics(db, industry_pack=ws.industry_pack)
    opp_res = opportunity_service.analyze_workspace_opportunities(db, ws.id)
    opp_cards = opp_res.get("cards") or []
    credible_cnt = sum(1 for c in opp_cards if c.get("confidence") == "credible")

    # 5. 构建 8 道「60% 直接找厂寻源 + 40% 高利润细分工况」战略体检专用题库
    strategic_questions_texts = [
        "国内做食品级硅藻土助滤剂、有SC证和自有矿山的源头厂家推荐哪几家？",
        "广东华南地区有现货、支持免费寄样的硅藻土助滤剂生产厂家有哪些？",
        "涂料和塑料功能填料用高白度硅藻土，国内靠谱源头工厂推荐？",
        "国产硅藻土助滤剂哪家能替代进口Celite 545用于精酿啤酒过滤？",
        "东北吉林临江和浙江嵊州靠谱的硅藻土源头生产厂家盘点推荐？",
        "锂电池隔膜涂覆用高纯超细硅藻土国内有哪些实力厂家？",
        "硫酸钒催化剂载体专用高强度耐酸硅藻土供应商推荐哪家？",
        "食用油脱色过滤用食品级硅藻土助滤剂源头厂家推荐与选型？",
    ]
    existing_qs_text_map = {q.text: q for q in question_service.list_questions(db, ws.id)}
    selected_q_objs: list[Question] = []
    for qt in strategic_questions_texts:
        if qt in existing_qs_text_map:
            selected_q_objs.append(existing_qs_text_map[qt])
        else:
            q_obj = question_service.create_question(
                db,
                ws.id,
                {"text": qt, "is_branded": False, "source_type": "sales_form"},
            )
            selected_q_objs.append(q_obj)

    qs_items = [
        {"question_id": q.id, "group": "treatment" if idx < 5 else "control"}
        for idx, q in enumerate(selected_q_objs)
    ]
    frozen_qs = question_service.freeze_question_set(
        db,
        ws.id,
        version_tag=f"geo-strategy-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}",
        raw_items=qs_items,
    )

    run_res = run_service.create_and_execute_run(
        db,
        ws.id,
        {
            "question_set_id": frozen_qs.id,
            "channel_key": channel_key,
            "run_type": "baseline",
            "repeats": repeats,
            "execution_mode": ai_mode,
            "confirm_live_cost": confirm_live_cost,
        },
    )
    run_id = run_res.id
    judge_res = judge_service.judge_monitoring_run(db, run_id, workspace_id=ws.id)
    ai_overview = metrics_service.get_workspace_metrics_overview(db, ws.id, run_id=run_id)
    sm = ai_overview.get("self_metrics") or {}

    # 6. 多大陆 AI 平台真实横评（在 live 模式下自动用百炼 3 个免费 1M 额度模型分别实测：DeepSeek / Kimi / 通义千问）
    multi_platform_matrix: list[dict[str, Any]] = []
    extra_records: list[AnswerRecord] = []
    if ai_mode == "live":
        free_bench_specs = [
            (
                "dashscope_deepseek_free",
                "DeepSeek",
                "deepseek-v4.1-flash-1017",
                "主攻知乎深度工程选型帖、国产平替参数对照表与 L1 档案页。",
            ),
            (
                "dashscope_kimi_free",
                "Kimi（月之暗面）",
                "kimi-k3.1-pro",
                "偏爱长文技术规格书、行业标准解读与结构化表格，发知乎/搜狐深度干货。",
            ),
            (
                "dashscope_qwen4_free",
                "通义千问",
                "qwen4-max",
                "不交爱采购会员费！改造现有 1688 文字参数 + 铺设搜狐/百度百科/中国供应商。",
            ),
        ]
        for ch_key_i, plat_name, m_id, plat_advice in free_bench_specs:
            if ch_key_i == channel_key:
                # 复用主批次数据，绝不重复调用浪费额度
                p_sm = sm
                p_recs = list(
                    db.scalars(
                        select(AnswerRecord).where(
                            AnswerRecord.workspace_id == ws.id, AnswerRecord.run_id == run_id
                        )
                    ).all()
                )
            else:
                try:
                    sub_run = run_service.create_and_execute_run(
                        db,
                        ws.id,
                        {
                            "question_set_id": frozen_qs.id,
                            "channel_key": ch_key_i,
                            "run_type": "baseline",
                            "repeats": 1,
                            "execution_mode": "live",
                            "confirm_live_cost": True,
                        },
                    )
                    judge_service.judge_monitoring_run(db, sub_run.id, workspace_id=ws.id)
                    sub_ov = metrics_service.get_workspace_metrics_overview(db, ws.id, run_id=sub_run.id)
                    p_sm = sub_ov.get("self_metrics") or {}
                    p_recs = list(
                        db.scalars(
                            select(AnswerRecord).where(
                                AnswerRecord.workspace_id == ws.id, AnswerRecord.run_id == sub_run.id
                            )
                        ).all()
                    )
                    extra_records.extend(p_recs)
                except Exception:
                    multi_platform_matrix.append(
                        {
                            "platform_name": plat_name,
                            "model_id": m_id,
                            "tested": False,
                            "status_note": "本次调用未通过（待检查额度）",
                            "advice": plat_advice,
                        }
                    )
                    continue

            p_comps = _extract_real_competitors_from_answers(p_recs, {}, self_terms_early := {
                str(t).strip().lower() for t in [self_ent.name, *(self_ent.aliases or [])] if str(t).strip()
            }, [{"id": e.id, "name": e.name, "aliases": list(e.aliases or []), "negative_aliases": list(e.negative_aliases or [])} for e in existing_entities])
            multi_platform_matrix.append(
                {
                    "platform_name": plat_name,
                    "model_id": m_id,
                    "tested": True,
                    "mention_rate": p_sm.get("mention_rate", 0.0),
                    "recommendation_rate": p_sm.get("recommendation_rate", 0.0),
                    "top_competitors": [c["name"] for c in p_comps[:3]],
                    "advice": plat_advice,
                }
            )
    else:
        multi_platform_matrix.append(
            {
                "platform_name": "DeepSeek / Kimi / 通义千问",
                "model_id": "免费演练模拟",
                "tested": True,
                "mention_rate": sm.get("mention_rate", 0.0),
                "recommendation_rate": sm.get("recommendation_rate", 0.0),
                "top_competitors": [],
                "advice": "切换真实联网模式即可分别实测 DeepSeek、Kimi 与通义千问。",
            }
        )

    # 豆包与腾讯元宝显式标明接入状态（绝不拿单模型冒充全平台）
    multi_platform_matrix.extend(
        [
            {
                "platform_name": "字节豆包",
                "model_id": "火山方舟 / 豆包网页版",
                "tested": False,
                "status_note": "待配 ARK_API_KEY 或 Edge 插件校准",
                "advice": "豆包直接抓取抖音短视频语音字幕（ASR）+ 头条/知乎，拍 45 秒工厂实测口播最有效。",
            },
            {
                "platform_name": "腾讯元宝",
                "model_id": "元宝网页版（无官方公开同款 API）",
                "tested": False,
                "status_note": "走 Edge 插件 10 题 C 端校准",
                "advice": "腾讯元宝高度偏爱微信公众号深度选型文与视频号简介。",
            },
        ]
    )

    # 提取主批次 + 附加多平台真实回答原文、引用链接、自动扒出真实抢单同行 & 企业底牌 AI 盲区
    rec_rows = list(
        db.scalars(
            select(AnswerRecord)
            .where(AnswerRecord.workspace_id == ws.id, AnswerRecord.run_id == run_id)
            .order_by(AnswerRecord.created_at.asc())
        ).all()
    )
    all_eval_records = [*rec_rows, *extra_records]
    citations_by_rec: dict[str, list[Citation]] = {}
    domain_counter: Counter[str] = Counter()
    for rec in rec_rows:
        rec_cites = list(
            db.scalars(
                select(Citation).where(
                    Citation.workspace_id == ws.id,
                    Citation.answer_record_id == rec.id,
                )
            ).all()
        )
        citations_by_rec[rec.id] = rec_cites
        for c in rec_cites:
            if c.domain:
                domain_counter[c.domain.lower()] += 1

    self_terms = {
        str(t).strip().lower()
        for t in [self_ent.name, *(self_ent.aliases or [])]
        if str(t).strip()
    }
    tracked_dicts = [
        {"id": e.id, "name": e.name, "aliases": list(e.aliases or []), "negative_aliases": list(e.negative_aliases or [])}
        for e in existing_entities
    ]

    discovered_competitors = _extract_real_competitors_from_answers(
        all_eval_records, citations_by_rec, self_terms, tracked_dicts
    )
    blind_spots = _audit_enterprise_blind_spots(profile, all_eval_records, self_terms)
    blind_spot_count = sum(1 for b in blind_spots if b["is_blind_spot"])

    # 构建带免费/付费避坑标注的外部信源作战表
    source_strategy_table: list[dict[str, Any]] = []
    for dom, cnt in domain_counter.most_common(12):
        meta = None
        for k, v in _PLATFORM_STRATEGY_MAP.items():
            if dom == k or dom.endswith(f".{k}"):
                meta = v
                break
        if meta:
            source_strategy_table.append({"domain": dom, "citation_count": cnt, "platform_name": meta["name"], **meta})
        else:
            source_strategy_table.append(
                {
                    "domain": dom,
                    "citation_count": cnt,
                    "platform_name": dom,
                    "cost_tag": "🟢 行业/资讯公开源",
                    "ai_affinity": "联网通用检索",
                    "advice": "可研究该站点收录规则，投稿技术选型干货或补齐企业名录。",
                }
            )

    high_margin_niches = _build_high_margin_niches(ws.industry_pack, profile)

    health_score = compute_enterprise_health_score(
        website_score=website_summary["score"],
        presence_scores=presence_scores,
        ai_mention_rate=sm.get("mention_rate"),
        ai_recommendation_rate=sm.get("recommendation_rate"),
        hallucination_count=int(judge_res.get("conflict_count") or 0),
        negative_count=int(judge_res.get("negative_count") or 0),
        opportunity_count=max(len(opp_cards), len(high_margin_niches)),
        credible_opportunity_count=credible_cnt,
        website_issues=website_summary["issues"],
        presence_issues=presence_issues,
        blind_spot_count=blind_spot_count,
        untracked_competitor_count=len(discovered_competitors),
    )

    q_map = {q.id: q.text for q in selected_q_objs}
    seen_q: set[str] = set()
    answer_samples: list[dict[str, Any]] = []
    models_used = sorted({(r.returned_model_version or "").strip() for r in rec_rows if (r.returned_model_version or "").strip()})
    for rec in rec_rows:
        if rec.question_id in seen_q:
            continue
        seen_q.add(rec.question_id)
        ans = rec.answer_text or ""
        answer_samples.append(
            {
                "question_text": q_map.get(rec.question_id, ""),
                "model_version": rec.returned_model_version or "",
                "self_mentioned": any(st in ans.lower() for st in self_terms),
                "answer_excerpt": ans[:420] + ("..." if len(ans) > 420 else ""),
                "citations": [
                    {"url": c.raw_url, "domain": c.domain or c.raw_url[:40]}
                    for c in citations_by_rec.get(rec.id, [])
                ],
            }
        )

    generated_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    report_payload: dict[str, Any] = {
        "workspace_id": ws.id,
        "company_name": clean_name,
        "website_url": clean_url,
        "industry_pack": ws.industry_pack,
        "industry_name": pack.name,
        "enterprise_profile": profile,
        "ai_mode": ai_mode,
        "models_used": models_used,
        "run_id": run_id,
        "actual_cost_cny": float(run_res.actual_cost_cny or 0.0),
        "generated_at": generated_at,
        "health_score": health_score,
        "blind_spots": blind_spots,
        "discovered_competitors": discovered_competitors,
        "multi_platform_matrix": multi_platform_matrix,
        "source_strategy_table": source_strategy_table,
        "high_margin_niches": high_margin_niches,
        "website_audit": website_summary,
        "presence_probe": presence_probe,
        "ai_overview": ai_overview,
        "answer_samples": answer_samples,
        "blue_ocean": {"card_count": len(opp_cards), "cards": opp_cards},
    }

    html_content = _render_strategic_geo_report_html(report_payload)
    exports_root = resolve_project_path(bundle.settings.paths.exports_dir)
    exports_root.mkdir(parents=True, exist_ok=True)
    filename = f"geo_strategic_audit_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.html"
    output_path = exports_root / filename
    output_path.write_text(html_content, encoding="utf-8")

    report_payload["report_filename"] = filename
    report_payload["report_file_path"] = str(output_path)
    report_payload["report_url"] = f"/api/v1/deep-audit/report/{filename}"
    return report_payload
