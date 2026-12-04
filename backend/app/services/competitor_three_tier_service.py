"""竞品三层扒皮分析与引文归因服务（Task 3.1，严格 <= 400 行）。

三层闭环：
- 第一层（核心问题排名对照表）：行是核心客户问题，列是我方与主要同行，直观展示各自排第几名或未上榜；
- 第二层（引文来源占比 Citation Share）：统计我方与同行被推荐时 AI 真实引用的网站渠道分布，暴露渠道短板；
- 第三层（同行被引用原网页要素抓取与知识库差集）：抓取具体引用 URL 正文要素（参数表项、国标/认证编号、
  量化案例、独立问答），自动与我方 FactCard 知识库比对差集，输出可回溯原文的人话结论（严禁脑补）。
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any, Callable
from urllib.parse import urlparse

import httpx
from lxml import html as lxml_html
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Channel,
    Citation,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    MonitoringRun,
    Question,
)
from app.services import workspace_service

_VERIFIED_FACT_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)

_CHANNEL_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("知乎", ("zhihu.com",)),
    ("公众号", ("mp.weixin.qq.com", "weixin.qq.com")),
    ("头条/百家", ("toutiao.com", "baijiahao.baidu.com", "sohu.com", "163.com")),
    ("抖音/视频", ("douyin.com", "bilibili.com", "ixigua.com")),
    ("B2B平台", ("1688.com", "b2b.baidu.com", "made-in-china.com", "hc360.com", "huangye88.com")),
    ("权威百科", ("baike.baidu.com", "baike.sogou.com", "baike.so.com", "wikipedia.org")),
)

_STANDARD_RE = re.compile(
    r"(?:GB/T|GB|HG/T|JC/T|JB/T|ISO|ASTM|FDA|CE|RoHS|SGS|NSF|HALAL|KOSHER|IATF)[\s\-]*[0-9A-Za-z.\-]*",
    re.IGNORECASE,
)
_SPEC_LINE_RE = re.compile(
    r"([\u4e00-\u9fffA-Za-z0-9]{2,14})\s*[:：]\s*([0-9]+(?:\.[0-9]+)?(?:\s*[-~～]\s*[0-9]+(?:\.[0-9]+)?)?\s*[A-Za-z%℃°μm/目吨套小时天年]{0,8})"
)
_CASE_RE = re.compile(
    r"[^。！？!\n]{4,40}(?:客户|案例|项目|产线|工厂|提升|降低|节约|达标|稳定运行)[^。！？!\n]{4,40}"
)
_FAQ_RE = re.compile(r"[^。！？!\n]{6,60}[？?]")

HtmlFetcher = Callable[[str], str]


def classify_citation_channel(
    domain: str,
    *,
    self_domains: set[str],
    comp_domains: set[str],
) -> str:
    d = (domain or "").lower().lstrip("www.")
    if any(d == sd or d.endswith(f".{sd}") for sd in self_domains if sd):
        return "我方官网"
    if any(d == cd or d.endswith(f".{cd}") for cd in comp_domains if cd):
        return "同行官网"
    for label, hosts in _CHANNEL_RULES:
        if any(d == h or d.endswith(f".{h}") for h in hosts):
            return label
    return "行业站/其他"


def _extract_host(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _default_fetch_html(url: str) -> str:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0.0.0 Safari/537.36"}
    with httpx.Client(timeout=10.0, follow_redirects=True, headers=headers) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.text or ""


def extract_page_evidence_elements(raw_html: str) -> dict[str, Any]:
    """纯函数：从抓取到的同行网页 HTML 中提取 4 类硬核证据要素（严禁脑补）。"""
    if not raw_html or not raw_html.strip():
        return {"title": "", "word_count": 0, "table_count": 0, "spec_items": [], "standards_certs": [], "quantified_cases": [], "faq_items": []}

    try:
        tree = lxml_html.fromstring(raw_html)
        for bad in tree.xpath("//script|//style|//noscript"):
            bad.drop_tree()
        title_nodes = tree.xpath("//title/text()")
        title = re.sub(r"\s+", " ", str(title_nodes[0] if title_nodes else "")).strip()
        table_count = len(tree.xpath("//table"))
        text_content = "\n".join(
            re.sub(r"\s+", " ", t).strip()
            for t in tree.xpath("//body//text()")
            if t and t.strip()
        )
    except Exception:
        title = ""
        table_count = 0
        text_content = re.sub(r"<[^>]+>", " ", raw_html)

    specs: list[str] = []
    for k, v in _SPEC_LINE_RE.findall(text_content):
        pair = f"{k.strip()}：{v.strip()}"
        if len(pair) >= 5 and pair not in specs:
            specs.append(pair)
        if len(specs) >= 12:
            break

    standards: list[str] = []
    for m in _STANDARD_RE.findall(text_content):
        cleaned = re.sub(r"\s+", "", m).upper()
        if len(cleaned) >= 2 and cleaned not in standards:
            standards.append(cleaned)
        if len(standards) >= 10:
            break

    cases: list[str] = []
    for m in _CASE_RE.findall(text_content):
        c = re.sub(r"\s+", " ", m).strip()
        if any(ch.isdigit() for ch in c) and c not in cases:
            cases.append(c[:90])
        if len(cases) >= 6:
            break

    faqs: list[str] = []
    for m in _FAQ_RE.findall(text_content):
        q = re.sub(r"\s+", " ", m).strip()
        if q not in faqs:
            faqs.append(q[:70])
        if len(faqs) >= 8:
            break

    return {
        "title": title,
        "word_count": len(text_content),
        "table_count": table_count,
        "spec_items": specs,
        "standards_certs": standards,
        "quantified_cases": cases,
        "faq_items": faqs,
    }


def compute_evidence_diff_against_facts(
    page_elements: dict[str, Any],
    verified_facts: list[dict[str, str]],
) -> dict[str, Any]:
    """纯函数：把同行原网页提取的 4 类要素与我方 FactCard 知识库做差集比对，输出人话结论。"""
    fact_corpus = " ".join(
        f"{f.get('category', '')} {f.get('subject', '')} {f.get('attribute', '')} {f.get('raw_value', '')}"
        for f in verified_facts
    ).lower()

    has_spec_facts = any(f.get("category") == "product_spec" for f in verified_facts)
    has_cert_facts = any(f.get("category") == "certification" for f in verified_facts)
    has_case_facts = any(f.get("category") in {"case_study", "application"} for f in verified_facts)

    missing_items: list[dict[str, Any]] = []
    competitor_wins: list[str] = []

    # 1. 参数表项差集
    for sp in (page_elements.get("spec_items") or [])[:6]:
        key_part = sp.split("：")[0].strip().lower()
        if key_part and key_part not in fact_corpus:
            missing_items.append(
                {
                    "category": "product_spec",
                    "label": "缺失核心参数项",
                    "competitor_evidence": sp,
                    "suggested_attribute": sp.split("：")[0].strip(),
                    "plain_reason": f"对手页面明确列出了参数「{sp}」，但我方知识库尚未核验录入该项指标。",
                }
            )
    if (page_elements.get("spec_items") or []) and not has_spec_facts:
        competitor_wins.append(f"对手网页公开了 {len(page_elements['spec_items'])} 项具体参数数值，我方知识库暂无已核验产品参数卡")

    # 2. 国标/认证编号差集
    for cert in (page_elements.get("standards_certs") or [])[:5]:
        if cert.lower() not in fact_corpus:
            missing_items.append(
                {
                    "category": "certification",
                    "label": "缺失国标/认证编号",
                    "competitor_evidence": cert,
                    "suggested_attribute": cert,
                    "plain_reason": f"对手页面亮出了标准/认证「{cert}」，我方知识库未检索到对应核验资质。",
                }
            )
    if (page_elements.get("standards_certs") or []) and not has_cert_facts:
        competitor_wins.append(f"对手页面列出了 {'、'.join(page_elements['standards_certs'][:3])} 等资质标准编号，增强了 AI 信任度")

    # 3. 量化案例差集
    if (page_elements.get("quantified_cases") or []) and not has_case_facts:
        sample_case = page_elements["quantified_cases"][0]
        missing_items.append(
            {
                "category": "case_study",
                "label": "缺失量化应用案例",
                "competitor_evidence": sample_case,
                "suggested_attribute": "客户实测量化案例",
                "plain_reason": f"对手页面给出了带数字的工况案例（「{sample_case[:40]}...」），我方知识库缺少已核验应用案例。",
            }
        )
        competitor_wins.append("对手页面附带带量化数据的客户应用案例，AI 更容易采信推荐")

    # 4. 独立问答结构
    if len(page_elements.get("faq_items") or []) >= 2:
        competitor_wins.append(f"对手页面包含 {len(page_elements['faq_items'])} 个买家问答点，与 AI 问答检索结构高度契合")

    if not missing_items:
        summary = "我方知识库已覆盖该对手页面展示的主要参数与资质要素，可直接一键生成结构更清晰、数据更扎实的反超内容。"
    else:
        top_labels = "、".join(dict.fromkeys(m["suggested_attribute"] for m in missing_items[:3]))
        summary = f"对手凭借「{top_labels}」等 {len(missing_items)} 项具体证据占先，建议先补填我方对应真实数据，再一键生成反超稿件。"

    return {
        "missing_count": len(missing_items),
        "missing_facts": missing_items[:8],
        "competitor_wins": competitor_wins[:5],
        "plain_summary": summary,
    }


def build_three_tier_competitor_analysis(
    db: Session,
    workspace_id: str,
) -> dict[str, Any]:
    """构建竞品分析第一层（核心问题排名对照表）与第二层（引文来源占比 Citation Share）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    entities = list(
        db.scalars(
            select(Entity)
            .where(Entity.workspace_id == ws.id)
            .order_by(Entity.role.asc(), Entity.name.asc())
        ).all()
    )
    self_ents = [e for e in entities if e.role == EntityRole.SELF]
    comp_ents = [e for e in entities if e.role == EntityRole.COMPETITOR]
    self_ids = {e.id for e in self_ents}
    comp_ids = {e.id for e in comp_ents}

    self_domains = {_extract_host(d) or d.lower() for e in self_ents for d in (e.domains or []) if d}
    ws_site = str((ws.contact_hook or {}).get("website") or "")
    if ws_site:
        self_domains.add(_extract_host(ws_site) or ws_site.lower())
    comp_domains = {_extract_host(d) or d.lower() for e in comp_ents for d in (e.domains or []) if d}

    questions = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws.id, Question.is_branded.is_(False))
            .order_by(Question.created_at.desc())
            .limit(40)
        ).all()
    )
    q_ids = [q.id for q in questions]

    records: list[AnswerRecord] = []
    if q_ids:
        records = list(
            db.scalars(
                select(AnswerRecord)
                .where(
                    AnswerRecord.workspace_id == ws.id,
                    AnswerRecord.question_id.in_(q_ids),
                    AnswerRecord.is_valid.is_(True),
                )
                .order_by(AnswerRecord.created_at.desc())
            ).all()
        )
    rec_ids = [r.id for r in records]
    ch_map = {c.id: c.model_id for c in db.scalars(select(Channel)).all()}
    run_ids = list({r.run_id for r in records})
    run_ch_map: dict[str, str] = {}
    if run_ids:
        for run_row in db.scalars(
            select(MonitoringRun).where(
                MonitoringRun.workspace_id == ws.id,
                MonitoringRun.id.in_(run_ids),
            )
        ).all():
            run_ch_map[run_row.id] = ch_map.get(run_row.channel_id, run_row.channel_id)

    mentions_by_rec: dict[str, list[AnswerMention]] = defaultdict(list)
    cites_by_rec: dict[str, list[Citation]] = defaultdict(list)
    if rec_ids:
        for m in db.scalars(
            select(AnswerMention).where(
                AnswerMention.workspace_id == ws.id,
                AnswerMention.answer_record_id.in_(rec_ids),
            )
        ).all():
            mentions_by_rec[m.answer_record_id].append(m)
        for c in db.scalars(
            select(Citation).where(
                Citation.workspace_id == ws.id,
                Citation.answer_record_id.in_(rec_ids),
            )
        ).all():
            cites_by_rec[c.answer_record_id].append(c)

    # 第一层：核心问题排名对照表
    recs_by_q: dict[str, list[AnswerRecord]] = defaultdict(list)
    for r in records:
        recs_by_q[r.question_id].append(r)

    tracked_columns = [
        {"entity_id": e.id, "name": e.name, "role": e.role.value}
        for e in [*self_ents[:1], *comp_ents[:6]]
    ]
    rank_matrix_rows: list[dict[str, Any]] = []
    for q in questions:
        q_recs = recs_by_q.get(q.id, [])
        if not q_recs:
            continue
        cells: dict[str, dict[str, Any]] = {}
        top_cited_urls: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        for col in tracked_columns:
            eid = col["entity_id"]
            ranks: list[int] = []
            rec_cnt = 0
            for r in q_recs:
                for m in mentions_by_rec.get(r.id, []):
                    if m.entity_id == eid and m.is_mentioned:
                        if m.rank_position:
                            ranks.append(m.rank_position)
                        if m.is_recommended:
                            rec_cnt += 1
            best_rank = min(ranks) if ranks else None
            cells[eid] = {
                "mentioned": bool(ranks) or rec_cnt > 0,
                "best_rank": best_rank,
                "recommended_count": rec_cnt,
                "display": f"第 {best_rank} 名" if best_rank else ("已推荐" if rec_cnt > 0 else "未上榜"),
            }
        for r in q_recs[:3]:
            for c in cites_by_rec.get(r.id, []):
                if c.raw_url and c.raw_url not in seen_urls:
                    seen_urls.add(c.raw_url)
                    top_cited_urls.append(
                        {
                            "url": c.raw_url,
                            "domain": c.domain or _extract_host(c.raw_url),
                            "channel": classify_citation_channel(
                                c.domain or _extract_host(c.raw_url),
                                self_domains=self_domains,
                                comp_domains=comp_domains,
                            ),
                            "ai_model": r.returned_model_version or run_ch_map.get(r.run_id, "主流 AI"),
                        }
                    )
        rank_matrix_rows.append(
            {
                "question_id": q.id,
                "question_text": q.text,
                "sample_count": len(q_recs),
                "cells": cells,
                "cited_urls": top_cited_urls[:5],
            }
        )

    # 第二层：引文来源占比 Citation Share（区分我方被推荐时 vs 同行被推荐时）
    self_channel_counts: Counter[str] = Counter()
    comp_channel_counts: Counter[str] = Counter()
    all_channel_counts: Counter[str] = Counter()
    comp_sample_urls_by_channel: dict[str, list[str]] = defaultdict(list)

    for r in records:
        ms = mentions_by_rec.get(r.id, [])
        self_rec = any(m.entity_id in self_ids and (m.is_mentioned or m.is_recommended) for m in ms)
        comp_rec = any(m.entity_id in comp_ids and (m.is_mentioned or m.is_recommended) for m in ms)
        for c in cites_by_rec.get(r.id, []):
            dom = c.domain or _extract_host(c.raw_url or "")
            cat = classify_citation_channel(dom, self_domains=self_domains, comp_domains=comp_domains)
            all_channel_counts[cat] += 1
            if self_rec:
                self_channel_counts[cat] += 1
            if comp_rec:
                comp_channel_counts[cat] += 1
                if c.raw_url and c.raw_url not in comp_sample_urls_by_channel[cat] and len(comp_sample_urls_by_channel[cat]) < 3:
                    comp_sample_urls_by_channel[cat].append(c.raw_url)

    total_all = sum(all_channel_counts.values()) or 1
    total_self = sum(self_channel_counts.values()) or 1
    total_comp = sum(comp_channel_counts.values()) or 1

    all_cats = list(dict.fromkeys([*all_channel_counts.keys(), *comp_channel_counts.keys(), *self_channel_counts.keys()]))
    citation_share: list[dict[str, Any]] = []
    channel_gaps: list[str] = []
    for cat in all_cats:
        s_cnt = self_channel_counts.get(cat, 0)
        c_cnt = comp_channel_counts.get(cat, 0)
        s_pct = round(s_cnt / total_self * 100, 1) if self_channel_counts else 0.0
        c_pct = round(c_cnt / total_comp * 100, 1) if comp_channel_counts else 0.0
        citation_share.append(
            {
                "channel": cat,
                "total_hits": all_channel_counts.get(cat, 0),
                "total_share_pct": round(all_channel_counts.get(cat, 0) / total_all * 100, 1),
                "self_hits": s_cnt,
                "self_share_pct": s_pct,
                "competitor_hits": c_cnt,
                "competitor_share_pct": c_pct,
                "sample_urls": comp_sample_urls_by_channel.get(cat, []),
            }
        )
        if c_cnt >= 2 and s_cnt == 0 and cat != "同行官网":
            channel_gaps.append(f"同行在「{cat}」被 AI 引用 {c_cnt} 次，我方在该渠道尚无有效引文占位")

    citation_share.sort(key=lambda x: (-x["total_hits"], -x["competitor_hits"]))
    return {
        "workspace_id": ws.id,
        "tier1_rank_matrix": {
            "columns": tracked_columns,
            "rows": rank_matrix_rows[:20],
        },
        "tier2_citation_share": {
            "total_citations": sum(all_channel_counts.values()),
            "channels": citation_share,
            "channel_gaps": channel_gaps[:5],
        },
    }


def dissect_citation_url_gap(
    db: Session,
    workspace_id: str,
    *,
    url: str,
    competitor_name: str = "",
    question_text: str = "",
    html_fetcher: HtmlFetcher | None = None,
) -> dict[str, Any]:
    """第三层：抓取同行被引用原网页正文要素，自动与我方 FactCard 知识库比对差集。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    target_url = (url or "").strip()
    fetcher = html_fetcher or _default_fetch_html
    fetch_error = ""
    raw_html = ""
    try:
        raw_html = fetcher(target_url)
    except Exception as exc:
        fetch_error = f"抓取目标网页失败（{exc}），请确认链接可公开访问或用浏览器插件直接吸取该页。"

    if fetch_error:
        elements = {"spec_items": [], "standards_certs": [], "quantified_cases": [], "faq_items": [], "word_count": 0}
        diff: dict[str, Any] = {
            "missing_count": None,
            "missing_items": [],
            "covered_items": [],
            "status": "fetch_failed",
            "plain_summary": f"未能抓取到目标对手网页（{fetch_error}），无法完成差距比对，绝不盲目判定我方已覆盖。",
        }
    else:
        elements = extract_page_evidence_elements(raw_html)
        facts = list(
            db.scalars(
                select(FactCard).where(FactCard.workspace_id == ws.id, FactCard.status.in_(_VERIFIED_FACT_STATUSES))
            ).all()
        )
        fact_dicts = [{"category": f.category, "subject": f.subject, "attribute": f.attribute, "raw_value": f.raw_value} for f in facts]
        diff = compute_evidence_diff_against_facts(elements, fact_dicts)
    return {
        "workspace_id": ws.id,
        "url": target_url,
        "domain": _extract_host(target_url),
        "competitor_name": competitor_name,
        "question_text": question_text,
        "fetch_ok": not bool(fetch_error),
        "fetch_error": fetch_error,
        "page_elements": elements,
        "knowledge_gap": diff,
    }
