"""首页行动清单指挥台（Action Center）服务（Task 3.2，独立模块化 <= 260 行）。

废除按参数条数凑数的万金油待办，直接把真实竞品排名差距与引文归因转化为可执行的三步行动卡：
1. 看差距（gap_view）：哪个客户问题上、哪个 AI 引用了哪篇具体网页（附链接）把哪家同行排在了前面；
2. 补证据（evidence_gap）：对方亮出了什么关键证据赢了你、我方知识库正好缺哪项 → 配「立即补填该证据」；
3. 去反超（counter_action）：一键带入问题与证据去写超越文章，发稿后关联下一轮复测看排名变化。
"""

from __future__ import annotations

from collections import defaultdict
import hashlib
from pathlib import Path
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT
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
    SourceDocument,
)
from app.services import workspace_service
from app.services.competitor_three_tier_service import (
    compute_evidence_diff_against_facts,
    extract_page_evidence_elements,
)

_VERIFIED_FACT_STATUSES = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)
HtmlFetcher = Callable[[str], str]


def _load_archived_or_fetched_elements(
    db: Session,
    workspace_id: str,
    cited_url: str,
    *,
    html_fetcher: HtmlFetcher | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """优先从已归档 SourceDocument 读取引文快照提取要素；若注入了 html_fetcher 则实时抓取提取（严禁编造）。"""
    clean_url = (cited_url or "").strip()
    if not clean_url or not clean_url.startswith(("http://", "https://")):
        return None, "no_cited_url"

    # 1. 查找已归档的引文正文快照（由 citation_content_service 落盘）
    url_sha = hashlib.sha256(f"citation-url:{workspace_id}:{clean_url}".encode("utf-8")).hexdigest()
    doc = db.scalar(
        select(SourceDocument).where(
            SourceDocument.workspace_id == workspace_id,
            SourceDocument.sha256 == url_sha,
        )
    )
    if doc is not None and doc.storage_path:
        p = Path(doc.storage_path)
        if not p.is_absolute():
            p = (REPO_ROOT / p).resolve()
        if p.exists() and p.is_file():
            raw_text = p.read_text(encoding="utf-8", errors="ignore")
            if raw_text.strip():
                return extract_page_evidence_elements(raw_text), "webpage_diff"

    # 2. 若外部显式提供抓取器（或按需在线提取），实时抽取要素
    if html_fetcher is not None:
        try:
            raw_html = html_fetcher(clean_url)
            if raw_html and raw_html.strip():
                return extract_page_evidence_elements(raw_html), "webpage_diff"
        except Exception:
            return None, "fetch_unavailable"

    return None, "unfetched_citation"


def build_action_cards_from_records(
    *,
    question_rows: list[dict[str, Any]],
    verified_fact_categories: set[str],
    verified_fact_count: int,
    verified_facts: list[dict[str, str]] | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """纯函数：根据逐题实测差距与竞品被引用网页实测证据差集生成三步行动卡（看差距 → 补证据 → 去反超）。"""
    cards: list[dict[str, Any]] = []
    for row in question_rows:
        q_id = str(row["question_id"])
        q_text = str(row["question_text"])
        ai_channel = str(row.get("ai_channel") or "主流 AI")
        self_rank = row.get("self_rank")
        comp_name = str(row.get("top_competitor_name") or "")
        comp_rank = row.get("top_competitor_rank")
        cited_url = str(row.get("cited_url") or "")
        cited_domain = str(row.get("cited_domain") or "")
        intent = str(row.get("intent") or "supplier")
        evidence_mode = str(row.get("evidence_mode") or ("no_cited_url" if not cited_url else "unfetched_citation"))
        page_elements = row.get("page_elements")
        evidence_diff = row.get("evidence_diff")

        # 仅对“我方未上榜”或“同行排在我方前面”的问题生成反超行动卡
        if self_rank is not None and comp_rank is not None and self_rank <= comp_rank:
            continue
        if self_rank is not None and not comp_name:
            continue

        # 若调用方传入了网页要素但尚未计算差集，使用统一纯函数与我方 VERIFIED FactCard 比对
        if evidence_diff is None and isinstance(page_elements, dict):
            evidence_diff = compute_evidence_diff_against_facts(page_elements, verified_facts or [])
            evidence_mode = "webpage_diff"

        missing_facts: list[dict[str, Any]] = []
        if isinstance(evidence_diff, dict) and evidence_mode == "webpage_diff":
            missing_facts = list(evidence_diff.get("missing_facts") or [])
            if missing_facts:
                top_miss = missing_facts[0]
                miss_cat = str(top_miss.get("category") or "product_spec")
                miss_attr = str(top_miss.get("suggested_attribute") or "核心规格参数")
                comp_ev = str(evidence_diff.get("plain_summary") or top_miss.get("plain_reason") or "")
            else:
                miss_cat = "product_spec"
                miss_attr = "结构化对比呈现"
                comp_ev = str(
                    evidence_diff.get("plain_summary")
                    or "我方已核验事实卡已覆盖对手页面公开参数，建议直接结构化发布反超稿。"
                )
        else:
            # 未抓到竞品引用正文时，按我方已核验知识库真实缺口提示，诚实标注未提取网页正文
            if intent == "compliance" or "certification" not in verified_fact_categories:
                miss_cat = "certification"
                miss_attr = "国家标准/权威资质编号"
                comp_ev = "我方尚未核验录入国标/认证编号，且该引文正文尚未抓取比对，建议先核验资质或点击扒皮原链接"
            elif intent in {"selection", "troubleshooting"} or "product_spec" not in verified_fact_categories:
                miss_cat = "product_spec"
                miss_attr = "核心规格参数对照表"
                comp_ev = "我方已核验参数卡偏少，建议先补齐同批次实测参数并抓取对手引文正文核对差集"
            elif "case_study" not in verified_fact_categories:
                miss_cat = "case_study"
                miss_attr = "量化客户应用案例"
                comp_ev = "我方缺少已核验量化客户应用案例，建议先补充真实工况案例数据"
            else:
                miss_cat = "product_spec"
                miss_attr = "差异化技术优势与交期承诺"
                comp_ev = "当前暂无竞品引用页正文差集，建议结合我方已核验参数直接产出高信息密度反超内容"

        self_status = f"我方排第 {self_rank} 名" if self_rank else "我方完全未上榜"
        if comp_name:
            gap_headline = f"在「{q_text}」上，{ai_channel} 把同行「{comp_name}」排在第 {comp_rank or 1} 位，{self_status}"
        else:
            gap_headline = f"在「{q_text}」上，{ai_channel} 尚未推荐我方（{self_status}），存在空白抢占机会"

        gap_snippets = [
            f"{m.get('label', '缺口')}:{m.get('competitor_evidence', m.get('suggested_attribute', ''))}"
            for m in missing_facts[:3]
        ]
        url_suffix = f"（参考引文：{cited_url}）" if cited_url else ""
        weakness_text = (
            f"针对同行「{comp_name or '引用信源'}」实测证据缺口：{'；'.join(gap_snippets)}{url_suffix}"
            if gap_snippets
            else f"针对同行「{comp_name or '通用回答'}」补齐{miss_attr}与可核验数据{url_suffix}"
        )

        cards.append(
            {
                "id": f"action-card-{q_id}",
                "priority": "高优反超" if comp_name else "空白抢占",
                "question_id": q_id,
                "question_text": q_text,
                "step1_gap": {
                    "headline": gap_headline,
                    "ai_channel": ai_channel,
                    "competitor_name": comp_name or "暂无稳定霸榜同行",
                    "competitor_rank": comp_rank,
                    "self_rank": self_rank,
                    "cited_url": cited_url,
                    "cited_domain": cited_domain,
                },
                "step2_evidence": {
                    "evidence_mode": evidence_mode,
                    "competitor_strength": comp_ev,
                    "missing_category": miss_cat,
                    "missing_attribute": miss_attr,
                    "missing_facts": missing_facts[:6],
                    "cited_url": cited_url,
                    "verified_fact_count": verified_fact_count,
                    "cta_label": f"点此立即补填「{miss_attr}」",
                },
                "step3_counter": {
                    "target_query": q_text,
                    "topic": q_text,
                    "weakness": weakness_text,
                    "cited_url": cited_url,
                    "cta_label": "一键带入问题与证据去写超越文章 →",
                    "video_cta_label": "一键带入拍短视频脚本 →",
                },
            }
        )
        if len(cards) >= limit:
            break
    return cards


def get_workspace_action_center(
    db: Session,
    workspace_id: str,
    *,
    limit: int = 8,
    html_fetcher: HtmlFetcher | None = None,
) -> dict[str, Any]:
    """聚合真实 AI 实测记录、引文网页正文要素与我方 VERIFIED 知识库差集，输出首页行动指挥台三步行动卡。"""
    ws = workspace_service.get_workspace(db, workspace_id)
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
    verified_cats = {f.category for f in facts}
    verified_fact_dicts = [
        {"category": f.category, "subject": f.subject, "attribute": f.attribute, "raw_value": f.raw_value}
        for f in facts
    ]

    questions = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws.id, Question.is_branded.is_(False))
            .order_by(Question.created_at.desc())
            .limit(40)
        ).all()
    )
    q_map = {q.id: q for q in questions}
    q_ids = list(q_map.keys())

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

    latest_rec_by_q: dict[str, AnswerRecord] = {}
    for r in records:
        if r.question_id not in latest_rec_by_q:
            latest_rec_by_q[r.question_id] = r

    question_rows: list[dict[str, Any]] = []
    for q_id, rec in latest_rec_by_q.items():
        q = q_map[q_id]
        ms = mentions_by_rec.get(rec.id, [])
        self_ranks = [m.rank_position for m in ms if m.entity_id in self_ids and m.is_mentioned and m.rank_position]
        self_mentioned = any(m.entity_id in self_ids and m.is_mentioned for m in ms)
        self_rank = min(self_ranks) if self_ranks else (99 if not self_mentioned else None)
        if not self_mentioned:
            self_rank = None

        top_comp_name = ""
        top_comp_rank: int | None = None
        for m in ms:
            if m.entity_id in comp_map and m.is_mentioned:
                r_pos = m.rank_position or 1
                if top_comp_rank is None or r_pos < top_comp_rank:
                    top_comp_rank = r_pos
                    top_comp_name = comp_map[m.entity_id]

        cites = cites_by_rec.get(rec.id, [])
        cited_url = cites[0].raw_url if cites else ""
        cited_domain = cites[0].domain if cites else ""
        page_elements, evidence_mode = _load_archived_or_fetched_elements(
            db, ws.id, cited_url, html_fetcher=html_fetcher
        )
        evidence_diff = (
            compute_evidence_diff_against_facts(page_elements, verified_fact_dicts)
            if page_elements is not None
            else None
        )

        question_rows.append(
            {
                "question_id": q.id,
                "question_text": q.text,
                "intent": q.intent.value,
                "ai_channel": rec.returned_model_version or run_ch_map.get(rec.run_id, "主流 AI"),
                "self_rank": self_rank,
                "top_competitor_name": top_comp_name,
                "top_competitor_rank": top_comp_rank,
                "cited_url": cited_url,
                "cited_domain": cited_domain,
                "evidence_mode": evidence_mode,
                "page_elements": page_elements,
                "evidence_diff": evidence_diff,
            }
        )

    # 优先把“有具体同行压制 + 有引用链接”的卡片排最前
    question_rows.sort(
        key=lambda x: (
            0 if x["top_competitor_name"] else 1,
            0 if x["cited_url"] else 1,
            x["self_rank"] if x["self_rank"] is not None else 0,
        )
    )
    cards = build_action_cards_from_records(
        question_rows=question_rows,
        verified_fact_categories=verified_cats,
        verified_fact_count=len(facts),
        verified_facts=verified_fact_dicts,
        limit=limit,
    )
    return {
        "workspace_id": ws.id,
        "has_probe_data": len(latest_rec_by_q) > 0,
        "total_cards": len(cards),
        "cards": cards,
    }
