"""块 2 企业优势双来源汇总：官网/公开网页抓取 + 企业自己填写的信息。

为什么要单独一个模块：
- 旧版优势只拿诊断入参拼句子，用户填的事实卡一条都不进优势，抓取结果也只算个页数；
- 老板的诉求是「抓取汇总也行，我自己填了帮我汇总也行」，所以两条来源都要进，
  并且每一条都要标清来源，不能把用户自述和官网抓取混成一句话。

口径：
- 只认 status in (verified, client_signed) 的事实卡，草稿不算可核验优势；
- 同一条事实只出现一次，跨来源按「属性+取值」去重；
- 一条可核验材料都没有时返回空列表并给出原因，绝不替企业编优势。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FactCard, FactCardStatus, SourceDocument

SOURCE_CRAWL = "官网抓取"
SOURCE_SELF = "你填写"
SOURCE_DOC = "上传资料"

_VERIFIABLE_STATUS = (FactCardStatus.VERIFIED, FactCardStatus.CLIENT_SIGNED)
_SELF_PARSERS = ("manual", "quick-form")

_CATEGORY_LABEL = {
    "company_profile": "企业资料",
    "product_spec": "产品规格",
    "certification": "资质认证",
    "price_term": "价格与付款",
    "capacity": "产能与交期",
    "case_reference": "典型案例",
}

_TEXT_LIMIT = 70


def _clip(text: str, limit: int = _TEXT_LIMIT) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1] + "…"


@dataclass(frozen=True)
class _Fact:
    source: str
    category: str
    attribute: str
    value: str
    origin: str


def _source_of(parser_used: str | None) -> str:
    parser = str(parser_used or "").strip()
    if parser in _SELF_PARSERS:
        return SOURCE_SELF
    if parser.startswith("crawl"):
        return SOURCE_CRAWL
    return SOURCE_DOC


def _load_facts(db: Session, ws_id: str) -> list[_Fact]:
    rows = db.execute(
        select(FactCard, SourceDocument.parser_used, SourceDocument.filename)
        .join(SourceDocument, FactCard.source_doc_id == SourceDocument.id)
        .where(
            FactCard.workspace_id == ws_id,
            FactCard.status.in_(_VERIFIABLE_STATUS),
        )
        .order_by(FactCard.created_at.desc())
    ).all()
    facts: list[_Fact] = []
    seen: set[tuple[str, str]] = set()
    for card, parser_used, filename in rows:
        value = _clip(card.raw_value)
        attribute = _clip(card.attribute, 40)
        if not value or not attribute:
            continue
        key = (attribute, value)
        if key in seen:
            continue
        seen.add(key)
        facts.append(
            _Fact(
                source=_source_of(parser_used),
                category=_CATEGORY_LABEL.get(str(card.category), str(card.category)),
                attribute=attribute,
                value=value,
                origin=_clip(filename, 40),
            )
        )
    return facts


def _group_items(facts: list[_Fact]) -> list[dict[str, Any]]:
    """同来源同类别的事实合并成一条优势，附最多 3 个例子，避免优势栏被 40 条明细刷屏。"""
    buckets: dict[tuple[str, str], list[_Fact]] = {}
    order: list[tuple[str, str]] = []
    for fact in facts:
        key = (fact.source, fact.category)
        if key not in buckets:
            buckets[key] = []
            order.append(key)
        buckets[key].append(fact)

    items: list[dict[str, Any]] = []
    for key in order:
        source, category = key
        group = buckets[key]
        examples = "；".join(f"{f.attribute}：{f.value}" for f in group[:3])
        more = len(group) - min(3, len(group))
        suffix = f"（另有 {more} 条同类事实）" if more > 0 else ""
        items.append(
            {
                "text": f"{category} {len(group)} 条：{examples}{suffix}",
                "source": source,
                "source_detail": group[0].origin,
                "count": len(group),
            }
        )
    return items


def build_strength_items(
    db: Session,
    ws_id: str,
    *,
    inputs: dict[str, Any],
    diag: dict[str, Any],
) -> dict[str, Any]:
    """汇总两条来源的企业优势，返回可直接展示的条目、来源标签与空态原因。"""
    facts = _load_facts(db, ws_id)
    crawl = dict(diag.get("site_crawl") or {})
    website = str(diag.get("website_url") or "").strip()
    intro = _clip(crawl.get("company_intro"), 90)
    certs = [str(c).strip() for c in (crawl.get("certifications") or []) if str(c).strip()]
    spec_rows = list(crawl.get("spec_rows") or [])
    crawled_pages = int((diag.get("stats") or {}).get("crawled_pages") or 0)
    products = [str(p).strip() for p in (inputs.get("main_products") or []) if str(p).strip()]
    customers = str(inputs.get("target_customers") or "").strip()

    items: list[dict[str, Any]] = []

    # 来源一：企业自己填的基础信息（诊断入参）
    if products:
        items.append(
            {
                "text": f"主推产品明确：{'、'.join(products[:3])}——AI 能识别你的品类",
                "source": SOURCE_SELF,
                "source_detail": "诊断入参",
                "count": len(products),
            }
        )
    if customers:
        items.append(
            {
                "text": f"目标客户清晰：{_clip(customers, 40)}——采购问法可围绕真实场景展开",
                "source": SOURCE_SELF,
                "source_detail": "诊断入参",
                "count": 1,
            }
        )

    # 来源二：官网/公开网页抓取（诊断时已落库的抓取结果）
    if intro:
        items.append(
            {
                "text": f"企业定位：{intro}",
                "source": SOURCE_CRAWL,
                "source_detail": _clip(website, 40) or "官网",
                "count": 1,
            }
        )
    if certs:
        items.append(
            {
                "text": f"官网列明资质 {len(certs)} 项：{'、'.join(certs[:4])}——AI 判断可信度的硬背书",
                "source": SOURCE_CRAWL,
                "source_detail": _clip(website, 40) or "官网",
                "count": len(certs),
            }
        )
    if spec_rows:
        sample = "；".join(
            f"{_clip(r.get('subject'), 20)} {_clip(r.get('attribute'), 20)}={_clip(r.get('value'), 24)}"
            for r in spec_rows[:2]
            if r.get("attribute") and r.get("value")
        )
        items.append(
            {
                "text": f"官网规格参数 {len(spec_rows)} 条{('：' + sample) if sample else ''}——属于 AI 愿意引用的结构化信息",
                "source": SOURCE_CRAWL,
                "source_detail": _clip(website, 40) or "官网",
                "count": len(spec_rows),
            }
        )
    if crawled_pages:
        items.append(
            {
                "text": f"官网可被抓取 {crawled_pages} 页，具备被 AI 检索的基础",
                "source": SOURCE_CRAWL,
                "source_detail": _clip(website, 40) or "官网",
                "count": crawled_pages,
            }
        )

    # 来源三：资料解析与事实卡（剔除上面已按抓取口径汇总过的同类来源，避免重复）
    fact_groups = _group_items(
        [f for f in facts if not (f.source == SOURCE_CRAWL and f.category == "产品规格")]
    )
    items.extend(fact_groups)

    # 跨来源去重：同一段文字只留第一条
    deduped: list[dict[str, Any]] = []
    seen_texts: set[str] = set()
    for item in items:
        key = str(item.get("text") or "")
        if not key or key in seen_texts:
            continue
        seen_texts.add(key)
        deduped.append(item)

    crawl_count = sum(int(i["count"]) for i in deduped if i["source"] == SOURCE_CRAWL)
    self_count = sum(int(i["count"]) for i in deduped if i["source"] == SOURCE_SELF)
    note = ""
    if not deduped:
        if not website:
            note = (
                "暂无可核验的企业优势信息：没有填官网，也没有填写企业资料或事实卡。"
                "补一个官网地址，或在「企业资料」里补 2~3 条产品型号、资质、产能这类事实，就能按真实材料汇总优势。"
            )
        else:
            note = (
                "暂无可核验的企业优势信息：官网未能抓到可用的简介、规格或资质，"
                "也没有自填的企业资料。可换个能公开访问的官网地址，或在「企业资料」里手工补几条事实。"
            )
    return {
        "items": deduped,
        "strengths": [str(i["text"]) for i in deduped],
        "note": note,
        "sources": {
            "crawl_items": sum(1 for i in deduped if i["source"] == SOURCE_CRAWL),
            "self_items": sum(1 for i in deduped if i["source"] == SOURCE_SELF),
            "doc_items": sum(1 for i in deduped if i["source"] == SOURCE_DOC),
            "crawl_facts": crawl_count,
            "self_facts": self_count,
        },
    }