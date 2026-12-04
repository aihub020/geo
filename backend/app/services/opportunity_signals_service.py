"""4 信号市场空白机会机筛服务（Task 1.3，独立模块化 <= 300 行）。

结合实测 AI 回答、引用来源质量与我方已核验知识库（FactCard），自动识别 4 个易抢信号：
1. no_competitor_mentioned：核心同行均未出现；
2. generic_ai_answer：AI 只说泛泛套话未点名厂家；
3. weak_citations：AI 引用的高权重网页少于 2 篇或全是老旧黄页；
4. fact_advantage_match：问题约束刚好命中我方知识库优势。
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Citation,
    Entity,
    EntityRole,
    FactCard,
    FactCardStatus,
    Question,
    QuestionQuadrant,
)
from app.services import workspace_service

_VERIFIED_FACT_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)

_HIGH_AUTHORITY_DOMAINS: tuple[str, ...] = (
    "zhihu.com",
    "mp.weixin.qq.com",
    "baike.baidu.com",
    "toutiao.com",
    "baijiahao.baidu.com",
    "sohu.com",
    "163.com",
    "sina.com.cn",
    "gov.cn",
    "edu.cn",
    "1688.com",
)

_YELLOWPAGE_DOMAINS: tuple[str, ...] = (
    "huangye88.com",
    "b2b168.com",
    "qiyeku.com",
    "51sole.com",
    "makepolo.com",
    "hc360.com",
    "cn.made-in-china.com",
    "china.cn",
    "company.ch",
    "qy6.com",
    "liebiao.com",
    "gongchang.com",
)

_NAMED_COMPANY_RE = re.compile(
    r"[\u4e00-\u9fff]{2,14}(?:有限公司|股份有限公司|集团|制造厂|机械厂|材料厂|科技|实业|股份)"
)

SIGNAL_LABELS: dict[str, str] = {
    "no_competitor_mentioned": "① 核心同行均未出现",
    "generic_ai_answer": "② AI 只说泛泛套话未点名厂家",
    "weak_citations": "③ 高权重参考网页不足 2 篇或全是老旧黄页",
    "fact_advantage_match": "④ 问题约束刚好命中我方知识库优势",
}


def _is_high_authority(domain: str) -> bool:
    d = (domain or "").lower()
    return any(d == h or d.endswith(f".{h}") for h in _HIGH_AUTHORITY_DOMAINS)


def _is_yellowpage(domain: str) -> bool:
    d = (domain or "").lower()
    return any(d == y or d.endswith(f".{y}") for y in _YELLOWPAGE_DOMAINS)


def _extract_tokens(text: str) -> list[str]:
    return [
        tok.strip().lower()
        for tok in re.split(r"[\s,，。？?！!、；;（）()\[\]/]+", text or "")
        if len(tok.strip()) >= 2
    ]


def evaluate_four_signals_for_question(
    *,
    question_text: str,
    answer_texts: list[str],
    competitor_mentioned_names: list[str],
    self_mentioned: bool,
    citation_domains: list[str],
    verified_facts: list[dict[str, str]],
) -> dict[str, Any]:
    """纯函数：对单个采购问题判定 4 个易抢信号并计算易抢得分。"""
    has_probe = len(answer_texts) > 0
    combined_ans = "\n".join(answer_texts)

    # 信号 1：核心同行均未出现
    sig1 = has_probe and len(competitor_mentioned_names) == 0

    # 信号 2：AI 只说泛泛套话未点名厂家
    named_in_text = _NAMED_COMPANY_RE.findall(combined_ans) if has_probe else []
    sig2 = has_probe and (not self_mentioned) and len(competitor_mentioned_names) == 0 and len(named_in_text) == 0

    # 信号 3：AI 引用的高权重网页少于 2 篇或全是老旧黄页
    unique_domains = [d for d in dict.fromkeys(d.lower() for d in citation_domains if d)]
    high_auth_cnt = sum(1 for d in unique_domains if _is_high_authority(d))
    all_yellow = bool(unique_domains) and all(_is_yellowpage(d) for d in unique_domains)
    sig3 = has_probe and (high_auth_cnt < 2 or all_yellow)

    # 信号 4：问题约束刚好命中我方知识库优势
    q_lower = (question_text or "").lower()
    matched_facts: list[str] = []
    for fact in verified_facts:
        subj = str(fact.get("subject") or "").strip()
        attr = str(fact.get("attribute") or "").strip()
        val = str(fact.get("raw_value") or "").strip()
        cat = str(fact.get("category") or "").strip()
        tokens = [t for t in _extract_tokens(f"{subj} {attr} {val}") if len(t) >= 2]
        hit = any(tok in q_lower for tok in tokens)
        if not hit and cat == "certification" and any(k in q_lower for k in ("认证", "资质", "标准", "检测", "合规")):
            hit = True
        if not hit and cat == "product_spec" and any(k in q_lower for k in ("参数", "规格", "型号", "选型", "材质")):
            hit = True
        if hit:
            label = f"{subj}-{attr}:{val}" if subj and attr else (val or subj or attr)
            if label and label not in matched_facts:
                matched_facts.append(label[:48])
    sig4 = len(matched_facts) > 0

    signals_map = {
        "no_competitor_mentioned": sig1,
        "generic_ai_answer": sig2,
        "weak_citations": sig3,
        "fact_advantage_match": sig4,
    }
    hit_keys = [k for k, v in signals_map.items() if v]
    hit_labels = [SIGNAL_LABELS[k] for k in hit_keys]

    # 易抢得分（0~100）：按信号权重加总，未实测时仅凭知识库匹配给基础分
    score = 0
    if sig1:
        score += 30
    if sig2:
        score += 25
    if sig3:
        score += 25
    if sig4:
        score += 20
    if self_mentioned:
        score = max(10, score - 25)

    return {
        "has_probe_data": has_probe,
        "signals": signals_map,
        "hit_signal_count": len(hit_keys),
        "hit_signal_labels": hit_labels,
        "easy_win_score": score,
        "high_authority_citation_count": high_auth_cnt,
        "total_citation_domains": len(unique_domains),
        "all_yellowpages": all_yellow,
        "matched_fact_advantages": matched_facts[:4],
        "competitor_mentioned_names": competitor_mentioned_names[:5],
        "self_mentioned": self_mentioned,
    }


def screen_four_signal_opportunities(
    db: Session,
    workspace_id: str,
    *,
    limit: int = 30,
) -> dict[str, Any]:
    """扫描工作区全部非品牌问题，输出按 4 信号易抢分排序的市场空白好词榜。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    questions = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws.id, Question.is_branded.is_(False))
            .order_by(Question.created_at.desc())
        ).all()
    )
    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    self_ids = {e.id for e in entities if e.role == EntityRole.SELF}
    comp_map = {e.id: e.name for e in entities if e.role == EntityRole.COMPETITOR}

    facts = list(
        db.scalars(
            select(FactCard).where(
                FactCard.workspace_id == ws.id,
                FactCard.status.in_(_VERIFIED_FACT_STATUSES),
            )
        ).all()
    )
    fact_dicts = [
        {
            "category": f.category,
            "subject": f.subject,
            "attribute": f.attribute,
            "raw_value": f.raw_value,
        }
        for f in facts
    ]

    q_ids = [q.id for q in questions]
    records_by_q: dict[str, list[AnswerRecord]] = defaultdict(list)
    record_ids: list[str] = []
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
        for rec in records:
            if len(records_by_q[rec.question_id]) < 6:
                records_by_q[rec.question_id].append(rec)
                record_ids.append(rec.id)

    mentions_by_rec: dict[str, list[AnswerMention]] = defaultdict(list)
    cites_by_rec: dict[str, list[Citation]] = defaultdict(list)
    if record_ids:
        for m in db.scalars(
            select(AnswerMention).where(
                AnswerMention.workspace_id == ws.id,
                AnswerMention.answer_record_id.in_(record_ids),
            )
        ).all():
            mentions_by_rec[m.answer_record_id].append(m)
        for c in db.scalars(
            select(Citation).where(
                Citation.workspace_id == ws.id,
                Citation.answer_record_id.in_(record_ids),
            )
        ).all():
            cites_by_rec[c.answer_record_id].append(c)

    items: list[dict[str, Any]] = []
    for q in questions:
        recs = records_by_q.get(q.id, [])
        ans_texts = [r.answer_text or "" for r in recs]
        comp_names: list[str] = []
        self_seen = False
        domains: list[str] = []
        for r in recs:
            for m in mentions_by_rec.get(r.id, []):
                if not m.is_mentioned:
                    continue
                if m.entity_id in self_ids:
                    self_seen = True
                elif m.entity_id in comp_map and comp_map[m.entity_id] not in comp_names:
                    comp_names.append(comp_map[m.entity_id])
            for c in cites_by_rec.get(r.id, []):
                if c.domain:
                    domains.append(c.domain)

        ev = evaluate_four_signals_for_question(
            question_text=q.text,
            answer_texts=ans_texts,
            competitor_mentioned_names=comp_names,
            self_mentioned=self_seen,
            citation_domains=domains,
            verified_facts=fact_dicts,
        )
        items.append(
            {
                "question_id": q.id,
                "question_text": q.text,
                "intent": q.intent.value,
                "buyer_role": q.buyer_role.value,
                "quadrant": q.quadrant.value,
                "is_blue_ocean": q.quadrant == QuestionQuadrant.BLUE_OCEAN or ev["hit_signal_count"] >= 2,
                **ev,
            }
        )

    items.sort(key=lambda x: (-int(x["hit_signal_count"]), -int(x["easy_win_score"]), x["question_text"]))
    high_potential = [it for it in items if it["hit_signal_count"] >= 2]
    return {
        "workspace_id": ws.id,
        "total_screened": len(items),
        "high_potential_count": len(high_potential),
        "signal_definitions": SIGNAL_LABELS,
        "items": items[:limit],
    }
