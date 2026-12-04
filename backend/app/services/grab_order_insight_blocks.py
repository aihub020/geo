"""一键诊断报告的数据洞察块：块 1（AI 现在怎么答你）与块 2（你的优势/不足 + 同行凭什么被推荐）。

口径：
- 只引用真实 AI 回答原话与真实引用网页；通道未回传 URL 时如实标注缺口，不拿搜索结果冒充；
- 企业优势/不足来自已采集的官网事实、平台覆盖与真实实测结果，缺数据就写缺数据。
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any
from urllib.parse import urlparse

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
from app.services import enterprise_strengths
from app.services.probe_view import probe_citation_capable, probe_note

FEATURE_PATTERNS: list[tuple[str, str]] = [
    ("价格", r"\d+(?:\.\d+)?\s*元"),
    ("标准/认证", r"(ISO|3A|DIN|FDA|GB\s?\d|CE|SGS|HACCP)"),
    ("规格型号", r"(?:\d+(?:\.\d+)?\s*(?:mm|cm|m|kg|t|MPa|℃|目|微米)|型号|规格|牌号)"),
    ("交付/起订", r"(交期|货期|现货|起订|最小采购|批量)"),
    ("规模背书", r"(年产能|厂房|员工|成立|出口|专利)"),
]


def classify_platform(domain: str) -> str:
    d = (domain or "").lower()
    if "zhihu.com" in d:
        return "知乎"
    if "mp.weixin.qq.com" in d:
        return "微信公众号"
    if "sohu.com" in d:
        return "搜狐号"
    if "baijiahao" in d:
        return "百家号"
    if "1688.com" in d:
        return "1688"
    if "b2b.baidu.com" in d:
        return "爱采购"
    if "made-in-china" in d:
        return "中国制造网"
    if "hc360.com" in d or "china.cn" in d or "11467.com" in d:
        return "B2B 行业黄页"
    if "toutiao.com" in d:
        return "今日头条"
    if "baike" in d or "qcc.com" in d or "tianyancha" in d or "aiqicha" in d:
        return "百科/工商信源"
    if "baidu.com" in d:
        return "百度系页面"
    return "行业站/同行官网"


def _sentences(text: str) -> list[str]:
    parts = re.split(r"[。！？\n]+", str(text or ""))
    return [p.strip() for p in parts if len(p.strip()) >= 6]


def _extract_features(sentence: str) -> list[str]:
    tags: list[str] = []
    for label, pattern in FEATURE_PATTERNS:
        if re.search(pattern, sentence, flags=re.IGNORECASE) and label not in tags:
            tags.append(label)
    return tags[:4]


def _quote_for_entity(answer_text: str, name: str) -> tuple[str, list[str]]:
    """从真实 AI 原话里摘出提到该同行的句子，并标出 AI 认它的依据。"""
    sentences = _sentences(answer_text)
    hits = [s for s in sentences if name and name in s]
    if not hits:
        return "", []
    # 加粗小标题会把公司名单独成句，优先取信息量最多的那句，避免证据只剩一个名字
    primary = max(hits, key=len)
    tags: list[str] = []
    for s in hits:
        for tag in _extract_features(s):
            if tag not in tags:
                tags.append(tag)
    return primary[:220], tags[:4]


def _kind_map(probe: dict[str, Any]) -> dict[str, str]:
    return {
        str(item.get("text") or ""): str(item.get("kind") or "")
        for item in (probe.get("question_kinds") or [])
    }


def build_block1_ai_recommendations(
    db: Session,
    ws_id: str,
    ws_name: str,
    diag: dict[str, Any],
) -> dict[str, Any]:
    """块 1：买家现在问 AI，AI 到底怎么答（真实原话、提到谁、有没有你）。"""
    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws_id)).all())
    self_ids = {e.id for e in entities if e.role == EntityRole.SELF}
    comp_map = {e.id: e for e in entities if e.role == EntityRole.COMPETITOR}

    probe_run_id = str((diag.get("ai_probe") or {}).get("run_id") or "").strip()

    def _load_rows(scoped_run_id: str) -> list[Any]:
        conds = [AnswerRecord.workspace_id == ws_id, AnswerRecord.is_valid.is_(True)]
        if scoped_run_id:
            conds.append(AnswerRecord.run_id == scoped_run_id)
        return db.execute(
            select(AnswerRecord, Question.text, Channel.provider, Channel.model_id, Channel.params_json)
            .join(Question, AnswerRecord.question_id == Question.id)
            .join(MonitoringRun, AnswerRecord.run_id == MonitoringRun.id)
            .join(Channel, MonitoringRun.channel_id == Channel.id)
            .where(*conds)
            .order_by(AnswerRecord.created_at.desc())
            .limit(60)
        ).all()

    # 只认本轮实测：多次复测混在一起会把「实测 N 条」算成 6/9 条，同行提及次数却各自为 1
    rows = _load_rows(probe_run_id)
    if not rows and probe_run_id:
        rows = _load_rows("")

    rec_ids = [r[0].id for r in rows]
    cites_by_rec: dict[str, list[dict[str, str]]] = {}
    if rec_ids:
        for cit in db.scalars(
            select(Citation).where(Citation.workspace_id == ws_id, Citation.answer_record_id.in_(rec_ids))
        ).all():
            url = str(cit.final_url or cit.normalized_url or cit.raw_url or "").strip()
            if not url:
                continue
            dom = str(cit.domain or urlparse(url).netloc.lower().removeprefix("www."))
            cites_by_rec.setdefault(cit.answer_record_id, []).append(
                {"url": url, "domain": dom, "platform": classify_platform(dom)}
            )

    mentions_by_rec: dict[str, list[AnswerMention]] = {}
    if rec_ids:
        for m in db.scalars(
            select(AnswerMention).where(
                AnswerMention.workspace_id == ws_id,
                AnswerMention.answer_record_id.in_(rec_ids),
            )
        ).all():
            mentions_by_rec.setdefault(m.answer_record_id, []).append(m)

    self_mentioned_count = 0
    self_recommended_count = 0
    self_quotes: list[dict[str, Any]] = []
    comp_stats: dict[str, dict[str, Any]] = {}
    kind_map = _kind_map(probe_note(diag))
    question_self: dict[str, bool] = {}

    for rec, q_text, ch_provider, ch_model, ch_params in rows:
        ch_name = str((ch_params or {}).get("name") or "").strip() or f"{ch_provider}/{ch_model}"
        ms = mentions_by_rec.get(rec.id, [])
        self_m = next((m for m in ms if m.entity_id in self_ids), None)
        is_self_mentioned = bool(self_m and self_m.is_mentioned)
        is_self_rec = bool(self_m and self_m.is_recommended)
        question_self.setdefault(q_text, is_self_mentioned)
        if is_self_mentioned:
            self_mentioned_count += 1
        if is_self_rec:
            self_recommended_count += 1

        rec_cites = cites_by_rec.get(rec.id, [])[:4]
        if len(self_quotes) < 4:
            self_quotes.append(
                {
                    "question_text": q_text,
                    "question_kind": kind_map.get(q_text, ""),
                    "channel_name": ch_name,
                    "is_self_mentioned": is_self_mentioned,
                    "is_self_recommended": is_self_rec,
                    "answer_excerpt": rec.answer_text[:280],
                    "full_answer": rec.answer_text,
                    "citations": rec_cites,
                }
            )

        for m in ms:
            if m.entity_id not in comp_map or not m.is_mentioned:
                continue
            name = comp_map[m.entity_id].name
            entry = comp_stats.setdefault(
                name,
                {
                    "name": name,
                    "mention_count": 0,
                    "recommend_count": 0,
                    "best_rank": m.rank_position,
                    "channel_name": ch_name,
                    "question_text": q_text,
                    "question_kind": kind_map.get(q_text, ""),
                    "quote_excerpt": "",
                    "full_answer": rec.answer_text,
                    "feature_tags": [],
                },
            )
            entry["mention_count"] += 1
            if m.is_recommended:
                entry["recommend_count"] += 1
            if m.rank_position is not None:
                prev = entry.get("best_rank")
                entry["best_rank"] = m.rank_position if prev is None else min(prev, m.rank_position)
            quote, tags = _quote_for_entity(rec.answer_text, name)
            if quote and not entry["quote_excerpt"]:
                entry["quote_excerpt"] = quote
                entry["feature_tags"] = tags

    ai_mentioned_competitors = sorted(
        comp_stats.values(),
        key=lambda x: (x["best_rank"] is None, x["best_rank"] or 99, -x["mention_count"]),
    )[:6]

    poison_sources = []
    probe = probe_note(diag)
    hallucinations = [
        h
        for h in _safe_hallucinations(db, ws_id)
        if probe["question_texts"] and h.get("question_text") in probe["question_texts"]
    ]
    for h in hallucinations[:5]:
        conflicts = h.get("conflicts") or []
        poison_sources.append(
            {
                "question_text": h.get("question_text") or "",
                "claim_summary": " / ".join(
                    f"{c.get('attribute') or '信息'}：AI 说「{c.get('actual') or ''}」" for c in conflicts
                )
                or ("AI 回答对本厂作出负面判断" if h.get("has_negative_risk") else "AI 回答与企业事实不符"),
                "correct_fact": " / ".join(
                    f"我方真实口径：{c.get('expected')}" for c in conflicts if c.get("expected")
                )
                or "请核对企业数字家底后补充澄清",
                "answer_excerpt": str(h.get("answer_excerpt") or "")[:220],
                "source_urls": [
                    {
                        "url": c.get("normalized_url") or c.get("raw_url") or "",
                        "platform": classify_platform(str(c.get("domain") or "")),
                    }
                    for c in (h.get("suspected_misleading_sources") or [])
                    if c.get("normalized_url") or c.get("raw_url")
                ],
            }
        )

    total_samples = len(rows)
    if not probe["ran"]:
        verdict = (
            f"本次一键诊断未运行 AI 实测，因此无法判断 AI 是否会推荐「{ws_name}」。"
            f"{probe['message']}"
        ).strip()
    elif total_samples == 0:
        verdict = (
            f"已发起真实实测（{probe['channel_name'] or '联网通道'}），但本轮没有拿到有效 AI 回答，"
            "需换通道或稍后重试。"
        )
    elif self_mentioned_count == 0:
        rival_names = [str(r.get("name") or "") for r in ai_mentioned_competitors[:3] if r.get("name")]
        if rival_names:
            verdict = (
                f"实测 {total_samples} 条真实 AI 回答，全部没有出现「{ws_name}」；"
                f"AI 把采购需求指向了 {'、'.join(rival_names)} 等 {len(ai_mentioned_competitors)} 家同行。"
            )
        else:
            verdict = (
                f"实测 {total_samples} 条真实 AI 回答，既没有出现「{ws_name}」，"
                "也没有稳定点名任何一家同行：AI 用的是通用知识作答，你连候选名单都没进。"
            )
    else:
        verdict = (
            f"实测 {total_samples} 条真实 AI 回答，提到「{ws_name}」{self_mentioned_count} 次"
            f"（其中主动推荐 {self_recommended_count} 次）。"
        )

    return {
        "has_ai_probe_data": total_samples > 0,
        "total_samples": total_samples,
        "self_mentioned_count": self_mentioned_count,
        "self_recommended_count": self_recommended_count,
        "verdict_text": verdict,
        "probe": probe,
        "ai_mentioned_competitors": ai_mentioned_competitors,
        "self_quotes": self_quotes,
        "question_self_mentioned": question_self,
        "poison_sources": poison_sources,
    }


def _safe_hallucinations(db: Session, ws_id: str) -> list[dict[str, Any]]:
    from app.services import judge_service

    try:
        return judge_service.list_workspace_hallucinations(db, ws_id)
    except Exception:  # noqa: BLE001 - 排雷失败不影响主报告
        return []


def build_block2_enterprise_and_rivals(
    db: Session,
    ws_id: str,
    diag: dict[str, Any],
    block1: dict[str, Any],
    inputs: dict[str, Any],
) -> dict[str, Any]:
    """块 2：你的优势与不足，以及 AI 为什么优先推荐那些同行。"""
    stats = dict(diag.get("stats") or {})
    crawl = dict(diag.get("site_crawl") or {})
    platform_probe = dict(diag.get("platform_probe") or {})
    website = str(diag.get("website_url") or "").strip()
    crawled_pages = int(stats.get("crawled_pages") or 0)
    covered = int(stats.get("platforms_covered") or 0)
    probed = int(stats.get("platforms_probed") or 0)
    verifiable_facts = len(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == ws_id,
                FactCard.status.in_((FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)),
            )
        ).all()
    )

    # 两条来源都要进优势栏：官网/公开网页抓取 + 企业自己填写的事实卡与诊断入参。
    # 每条都标来源，同一条材料不重复；一条可核验材料都没有时留空并给出原因。
    strength_pack = enterprise_strengths.build_strength_items(db, ws_id, inputs=inputs, diag=diag)
    strengths: list[str] = list(strength_pack["strengths"])
    strength_items: list[dict[str, Any]] = list(strength_pack["items"])
    strength_note: str = str(strength_pack.get("note") or "")
    crawl_probe = dict(diag.get("site_crawl") or {})
    strength_sources: dict[str, Any] = {
        **dict(strength_pack.get("sources") or {}),
        "website_url": website,
        "crawled_pages": crawled_pages,
        "crawl_parser_used": str(crawl_probe.get("parser_used") or ""),
    }

    gaps: list[str] = []
    if not website or crawled_pages == 0:
        gaps.append("没有可抓取的官网：AI 找不到可核验的型号、参数与资质，话语权直接让给同行")
    if verifiable_facts == 0:
        gaps.append("企业数字家底为 0 条可核验事实，AI 只能引用别处的旧信息或竞品页面")
    if probed and covered < probed:
        gaps.append(f"全网 {probed} 个公开阵地只覆盖 {covered} 个，AI 常引用的平台基本空白")
    b1 = block1
    if b1.get("has_ai_probe_data") and b1.get("self_mentioned_count", 0) == 0:
        gaps.append(f"实测 {b1.get('total_samples')} 条 AI 回答，没有一条提到你")
    if not gaps:
        gaps.append("暂未发现明显硬伤，建议按下面同行的被推荐依据逐项加固")

    edges: list[dict[str, Any]] = []
    for comp in (b1.get("ai_mentioned_competitors") or [])[:5]:
        why_bits = []
        if comp.get("feature_tags"):
            why_bits.append(f"AI 认它的{'、'.join(comp['feature_tags'])}")
        if comp.get("best_rank"):
            why_bits.append(f"排在第 {comp['best_rank']} 位")
        if comp.get("recommend_count"):
            why_bits.append(f"被主动推荐 {comp['recommend_count']} 次")
        edges.append(
            {
                "name": comp.get("name") or "",
                "why_ai_prefers": "；".join(why_bits) or "AI 在回答中直接点名了它",
                "evidence_quote": comp.get("quote_excerpt") or "",
                "source_question": comp.get("question_text") or "",
            }
        )

# 引用页只认本轮实测那一轮 run 落库的 Citation：历史轮次的引用不混进来，
    # 否则上一轮跑过的页面会被当成“这次 AI 引用的网页”，看着有数据其实对不上。
    probe = dict(diag.get("ai_probe") or {})
    probe_run_id = str(probe.get("run_id") or "").strip()
    citation_capable = probe_citation_capable(probe)
    cited_pages: list[dict[str, Any]] = []
    platform_counter: Counter[str] = Counter()
    if block1.get("has_ai_probe_data"):
        conds = [
            Citation.workspace_id == ws_id,
            Question.is_branded.is_(False),
        ]
        if probe_run_id:
            conds.append(AnswerRecord.run_id == probe_run_id)
        rows = db.execute(
            select(Citation, Question.text)
            .join(AnswerRecord, Citation.answer_record_id == AnswerRecord.id)
            .join(Question, AnswerRecord.question_id == Question.id)
            .where(*conds)
            .limit(200)
        ).all()
        seen: dict[str, dict[str, Any]] = {}
        for cit, q_text in rows:
            url = str(cit.final_url or cit.normalized_url or cit.raw_url or "").strip()
            if not url:
                continue
            dom = str(cit.domain or urlparse(url).netloc.lower().removeprefix("www."))
            platform_counter[classify_platform(dom)] += 1
            if url in seen:
                seen[url]["hit_count"] += 1
                qs = seen[url]["question_texts"]
                if q_text and q_text not in qs:
                    qs.append(q_text)
                continue
            seen[url] = {
                # 百炼只回传 URL 与域名，不保证给网页标题；这里照实写成“哪个问法引用了它”，
                # 不编一个像标题的东西冒充页面标题。
                "title": f"{dom}（AI 回答「{q_text[:20]}」时引用）" if q_text else dom,
                "url": url,
                "domain": dom,
                "platform_label": classify_platform(dom),
                "hit_count": 1,
                "question_texts": [q_text] if q_text else [],
            }
        cited_pages = sorted(seen.values(), key=lambda x: -int(x["hit_count"]))[:8]

    if not block1.get("has_ai_probe_data"):
        citation_gap = "本次未运行 AI 实测，没有可核对的引用网页。"
    elif cited_pages:
        citation_gap = ""
    elif citation_capable is False:
        citation_gap = (
            "本轮这条通道只回了回答正文与编号角标、不回传引用页网址（通常是兼容模式接口：能联网，却不交出处）；"
            "要看 AI 到底引了哪些网页，请切到能回传引用的付费实测通道再跑一次。"
        )
    elif citation_capable is True:
        citation_gap = (
            "本轮走的是能回传引用的联网通道，但这次回答没有带出可引用网页"
            "（多为模型直答未触发检索）；报告不补造引用，也不拿搜索结果冒充。"
        )
    else:
        citation_gap = (
            "本轮实测记录里没有可确认的通道信息，无法判断它是否支持回传引用页；"
            "不展示引用列表，也不拿搜索结果替代。"
        )

    return {
        "strengths": strengths,
        "strength_items": strength_items,
        "strength_note": strength_note,
        "strength_sources": strength_sources,
        "gaps": gaps,
        "competitor_edges": edges,
        "cited_pages": cited_pages,
        "platform_summary": [
            {"platform": plat, "count": cnt} for plat, cnt in platform_counter.most_common(5)
        ],
        "citation_gap_note": citation_gap,
    }