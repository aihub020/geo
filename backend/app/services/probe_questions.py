"""AI 实测的选题口径：客户亲口问 > 买家求助帖 > 诊断样本问法。

为什么要单独一个模块：
- 一键诊断的实测问题必须先清洗（合并问句拆分、地名闲聊过滤、产品词面匹配），
  这套规则与诊断执行解耦后，执行层只关心跑通道、落存证；
- 样本问法必须带 PROBE_SEED_MARK 标记，报告里要显式标注“不是客户原话”。

口径：
- 不把「产品 · 主题」这类拼接词当问法；
- 客户一口气问两件事时按引号/分号拆开分别实测，不整条丢弃。
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    BuyerRole,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSourceType,
)

PROBE_SEED_MARK = "诊断样本问法"
KIND_CUSTOMER = "客户亲口问"
KIND_FORUM = "买家求助帖"
KIND_SAMPLE = "诊断样本问法"

# 由主推产品生成的自然采购问法（不是百度下拉关键词，也不是「产品 · 主题」拼接词）
_SEED_TEMPLATES: tuple[tuple[str, QuestionIntent], ...] = (
    ("{prod} 哪家源头厂家靠谱？", QuestionIntent.SUPPLIER),
    ("{prod} 一般多少钱，怎么报价？", QuestionIntent.PRICING),
    ("{prod} 用什么材质和标准才算合格？", QuestionIntent.COMPLIANCE),
)

_JUNK_RE = re.compile(r"如何评价.*城市|天气|旅游|美食|房价|招聘|股票|怎么读|拼音")

# 客户一口气问两件事时入库文本会粘成一句（「316L 比 304 贵一倍值不值”“有没有食品级认证」），
# 直接拿去提问会让 AI 答非所问，整条丢掉又损失了最真实的客户原话——按引号/分号拆开再问。
MERGE_SPLIT_RE = re.compile(r"[“”\"；;\n]+")
_STRIP_CHARS = " \t　，,、。.?？!！~～"
_MIN_Q_CHARS = 6
# 废除 30 字自残截断，允许完整的五要素长段求助句直接进入实测
MAX_Q_CHARS = 160

# 拆出来的问法要重新判采购意图，否则「有没有食品级认证」会被沿用上一句的「找源头厂家」
_INTENT_HINTS: tuple[tuple[tuple[str, ...], QuestionIntent], ...] = (
    (("认证", "标准", "资质", "合规", "检测报告", "食品级", "材质", "牌号"), QuestionIntent.COMPLIANCE),
    (("多少钱", "价格", "报价", "贵", "便宜", "预算", "成本", "值不值"), QuestionIntent.PRICING),
    (("故障", "漏", "坏", "排查", "维修", "寿命", "不耐用"), QuestionIntent.TROUBLESHOOTING),
    (("哪家", "厂家", "供应商", "靠谱", "源头", "推荐"), QuestionIntent.SUPPLIER),
)


def guess_intent(text: str, default: QuestionIntent) -> QuestionIntent:
    for words, intent in _INTENT_HINTS:
        if any(word in text for word in words):
            return intent
    return default


def is_junk(text: str) -> bool:
    return bool(_JUNK_RE.search(text))


def split_question_texts(text: str) -> list[str]:
    parts = [p.strip(_STRIP_CHARS) for p in MERGE_SPLIT_RE.split(text)]
    return [p for p in parts if _MIN_Q_CHARS <= len(p) <= MAX_Q_CHARS]


def product_tokens(products: list[str]) -> list[str]:
    """把主推产品拆成可判定的关键词（去掉空格，保留型号与中文品类）。"""
    tokens: list[str] = []
    for prod in products:
        for raw in re.split(r"[\s,，、/]+", str(prod)):
            tok = raw.strip()
            if len(tok) >= 2:
                tokens.append(tok)
    return tokens


def _token_overlap(text: str, tokens: list[str]) -> int:
    return sum(1 for tok in tokens if tok and tok in text)


def _materialize_split_questions(
    db: Session,
    ws_id: str,
    origin: Question,
    parts: list[str],
) -> list[Question]:
    """把拆出的问法落成正常问题行，保留原问题的来源类型与意图，避免丢客户原话。"""
    out: list[Question] = []
    existing = {q.text.strip(): q for q in db.scalars(select(Question).where(Question.workspace_id == ws_id)).all()}
    for part in parts:
        row = existing.get(part)
        if row is None:
            row = Question(
                workspace_id=ws_id,
                text=part,
                intent=guess_intent(part, origin.intent),
                buyer_role=origin.buyer_role,
                condition=origin.condition,
                is_branded=False,
                quadrant=origin.quadrant,
                source_type=origin.source_type,
            )
            db.add(row)
            db.flush()
            existing[part] = row
        out.append(row)
    return out


def _ensure_seed_questions(db: Session, ws_id: str, products: list[str], limit: int) -> list[Question]:
    """按主推产品补足诊断样本问法，落库时打标，报告里必须写明是样本。"""
    if not products or limit <= 0:
        return []
    primary = str(products[0]).strip()
    if not primary:
        return []
    existing = {q.text.strip(): q for q in db.scalars(select(Question).where(Question.workspace_id == ws_id)).all()}
    picked: list[Question] = []
    for idx, (tpl, intent) in enumerate(_SEED_TEMPLATES):
        if idx >= limit:
            break
        text = tpl.format(prod=primary).strip()
        found = existing.get(text)
        if found is None:
            found = Question(
                workspace_id=ws_id,
                text=text,
                intent=intent,
                buyer_role=BuyerRole.PROCUREMENT,
                condition=PROBE_SEED_MARK,
                is_branded=False,
                quadrant=QuestionQuadrant.BLUE_OCEAN,
                source_type=QuestionSourceType.SUGGEST,
            )
            db.add(found)
            db.flush()
            existing[text] = found
        picked.append(found)
    return picked


def pick_probe_questions(db: Session, ws_id: str, products: list[str], limit: int = 3) -> list[Question]:
    """挑本轮实测问题：客户亲口问 > 买家求助帖 > 诊断样本问法，过滤地名闲聊等脏词。"""
    tokens = product_tokens(products)
    questions: list[Question] = []
    for q in db.scalars(
        select(Question)
        .where(Question.workspace_id == ws_id, Question.is_branded.is_(False))
        .order_by(Question.created_at.desc())
    ).all():
        text = q.text.strip()
        if not text or is_junk(text):
            continue
        if MERGE_SPLIT_RE.search(text):
            parts = split_question_texts(text)
            if len(parts) >= 2:
                # 一句里问了多件事：拆成独立问法后逐条实测，比整条丢掉更接近客户原话
                questions.extend(_materialize_split_questions(db, ws_id, q, parts))
                continue
            if not parts:
                continue
        if len(text) > MAX_Q_CHARS:
            continue
        questions.append(q)
    if tokens:
        # 客户亲口问的话不受产品词面匹配限制（「有没有食品级认证」本身就是真实询盘），
        # 其余来源必须与主推产品有词面交集，避免把无关行业帖带进来
        matched = [
            q
            for q in questions
            if q.source_type == QuestionSourceType.INQUIRY or _token_overlap(q.text, tokens) > 0
        ]
        questions = matched or questions

    picked: list[Question] = []
    seen: set[str] = set()
    # 优先级：客户亲口问 > 买家求助帖 > 清洗合格的搜索/销售词（不再一刀切拉黑后退化为 3 句死模板）
    for source in (
        QuestionSourceType.INQUIRY,
        QuestionSourceType.QA,
        QuestionSourceType.SALES_FORM,
        QuestionSourceType.SUGGEST,
    ):
        for q in questions:
            if q.source_type != source or q.text in seen:
                continue
            if q.condition == PROBE_SEED_MARK:
                continue
            seen.add(q.text)
            picked.append(q)
            if len(picked) >= limit:
                return picked

    for q in _ensure_seed_questions(db, ws_id, products, limit - len(picked)):
        if q.text in seen:
            continue
        seen.add(q.text)
        picked.append(q)
    db.commit()
    return picked[:limit]


def question_kind(q: Question) -> str:
    if q.condition == PROBE_SEED_MARK:
        return KIND_SAMPLE
    if q.source_type == QuestionSourceType.INQUIRY:
        return KIND_CUSTOMER
    return KIND_FORUM


__all__: list[Any] = [
    "PROBE_SEED_MARK",
    "KIND_CUSTOMER",
    "KIND_FORUM",
    "KIND_SAMPLE",
    "pick_probe_questions",
    "question_kind",
]