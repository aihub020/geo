"""问题挖掘、同义聚类、商机四象限分级与不可变考核题库冻结业务服务。

严格遵循 AGENTS.md 与 docs/SPEC.md 3.2 / 4.2 节：
1. 强制 workspace_id 多租户硬隔离，所有查询/变更仅作用于当前工作区；
2. 销售问卷粘贴与询盘抽取严禁落库明文 PII，必须经 inquiry_masker.mask_inquiry_text 脱敏；
3. 正式词库入库硬锁：只准写入有真实凭证的词（搜索下拉联想原词、带源 URL 的真实采购问答句、AI 实测相关追问、客户真实询盘/问卷），严禁按模板轮转拼词造假；
4. 四象限分级与对照组设计校验全部委托 backend/app/metrics/quadrant.py 纯函数执行；
5. 已冻结题库（is_frozen=True）在 Service 层与 ORM 事件层双层禁止修改或删除。
"""

from __future__ import annotations

import re
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

import jieba
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import IndustryPackConfig, get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    BuyerRole,
    Entity,
    EntityRole,
    Inquiry,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSet,
    QuestionSourceType,
)
from app.metrics.quadrant import classify_question_quadrant, validate_question_set_design
from app.services import inquiry_masker, workspace_service

_INTENT_KEYWORDS: list[tuple[QuestionIntent, tuple[str, ...]]] = [
    (QuestionIntent.PRICING, ("多少钱", "价格", "报价", "单价", "一吨", "成本", "费用")),
    (QuestionIntent.COMPLIANCE, ("认证", "资质", "检测报告", "标准", "gb", "jc/t", "iso", "fda", "halal", "kosher", "涉水", "出口")),
    (QuestionIntent.TROUBLESHOOTING, ("浑浊", "压差", "超标", "解决", "原因", "怎么控制", "堵塞", "破损", "故障", "问题", "偏高", "偏低")),
    (QuestionIntent.COMPARISON, ("区别", "差异", "对比", "替代", "平替", "哪个好", "vs", "还是")),
    (QuestionIntent.SUPPLIER, ("厂家", "工厂", "供应商", "公司", "品牌", "推荐", "靠谱", "生产商", "源头")),
]

_ROLE_KEYWORDS: list[tuple[BuyerRole, tuple[str, ...]]] = [
    (BuyerRole.ENGINEER, ("粒度", "白度", "渗透率", "目", "微米", "酸溶铁", "fe2o3", "sio2", "工况", "浑浊", "压差", "标准", "参数", "配方")),
    (BuyerRole.PROCUREMENT, ("多少钱", "报价", "一吨", "厂家", "工厂", "供应商", "交期", "起订", "出口", "资质", "检测报告")),
    (BuyerRole.BOSS, ("投资", "前景", "趋势", "利润", "成本", "替代进口", "品牌", "靠谱")),
]

_STOP_TOKENS: frozenset[str] = frozenset(
    {"的", "了", "吗", "呢", "啊", "和", "与", "在", "是", "有", "什么", "怎么", "哪些", "多少", "可以", "能否", "？", "?", "。", "，", ",", "、", " ", ""}
)



from app.services.question_analysis import (
    _compute_question_similarity,
    _detect_is_branded,
    _extract_region_and_condition,
    _infer_buyer_role,
    _infer_intent,
    _load_workspace_entities,
    _normalize_question_key,
    _tokenize_zh,
    classify_workspace_quadrants,
    cluster_questions,
    merge_question_cluster,
)
from app.services.question_set_service import (
    _resolve_items_for_set,
    delete_question_set,
    freeze_question_set,
    list_question_sets,
    validate_question_set_items,
)

def list_questions(
    db: Session,
    workspace_id: str,
    intent: QuestionIntent | None = None,
    quadrant: QuestionQuadrant | None = None,
    source_type: QuestionSourceType | None = None,
    is_branded: bool | None = None,
    search: str | None = None,
) -> list[Question]:
    """按工作区查询问题列表（支持意图、象限、来源、品牌词与关键字筛选）。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = select(Question).where(Question.workspace_id == workspace_id)
    if intent is not None:
        stmt = stmt.where(Question.intent == intent)
    if quadrant is not None:
        stmt = stmt.where(Question.quadrant == quadrant)
    if source_type is not None:
        stmt = stmt.where(Question.source_type == source_type)
    if is_branded is not None:
        stmt = stmt.where(Question.is_branded.is_(is_branded))
    if search and search.strip():
        stmt = stmt.where(Question.text.ilike(f"%{search.strip()}%"))
    stmt = stmt.order_by(Question.created_at.desc(), Question.id.asc())
    return list(db.scalars(stmt).all())


def get_question(db: Session, workspace_id: str, question_id: str) -> Question:
    """按工作区隔离校验并获取单条问题。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = select(Question).where(
        Question.id == question_id,
        Question.workspace_id == workspace_id,
    )
    question = db.scalar(stmt)
    if question is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在问题 '{question_id}'",
            http_status=404,
        )
    return question


def create_question(db: Session, workspace_id: str, payload: dict[str, Any]) -> Question:
    """手工创建单条问题并自动标注品牌词属性与意图角色。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]
    min_chars = bundle.settings.question_mining.min_question_chars

    text = str(payload.get("text") or "").strip()
    if len(text) < min_chars:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"问题文本长度不能少于 {min_chars} 个字符",
            http_status=400,
        )

    entities = _load_workspace_entities(db, workspace_id)
    intent = _infer_intent(text, payload.get("intent"))
    buyer_role = _infer_buyer_role(text, intent, payload.get("buyer_role"))
    region, condition = _extract_region_and_condition(
        text, pack, payload.get("region"), payload.get("condition")
    )
    explicit_branded = payload.get("is_branded")
    is_branded = bool(explicit_branded) if explicit_branded is not None else _detect_is_branded(text, entities)
    source_type = payload.get("source_type") or QuestionSourceType.SALES_FORM
    raw_evidence = str(payload.get("source_evidence") or "").strip() or None
    if source_type == QuestionSourceType.LLM_EXPAND:
        if not raw_evidence or not raw_evidence.startswith("ai_rewrite_of:"):
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="AI 改写候选词必须强绑定父级真实词 ID（source_evidence=ai_rewrite_of:<parent_id>）",
                http_status=400,
            )
    elif source_type in {QuestionSourceType.SUGGEST, QuestionSourceType.QA} and not raw_evidence:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="搜索联想词与公开问答词入库必须附带真实来源凭证（source_evidence）",
            http_status=400,
        )
    elif raw_evidence is None:
        raw_evidence = f"{source_type.value}:manual"

    q = Question(
        workspace_id=workspace_id,
        text=text,
        cluster_id=payload.get("cluster_id"),
        intent=intent,
        buyer_role=buyer_role,
        region=region,
        condition=condition,
        is_branded=is_branded,
        quadrant=payload.get("quadrant") or QuestionQuadrant.UNCLASSIFIED,
        source_type=source_type,
        source_evidence=raw_evidence,
        opportunity_card_id=payload.get("opportunity_card_id"),
    )
    db.add(q)
    db.commit()
    db.refresh(q)
    return q


def update_question(
    db: Session,
    workspace_id: str,
    question_id: str,
    payload: dict[str, Any],
) -> Question:
    """编辑问题属性（意图、角色、象限、题干或簇 ID）。"""
    q = get_question(db, workspace_id, question_id)
    if "text" in payload and payload["text"] is not None:
        cleaned = str(payload["text"]).strip()
        min_chars = get_config_bundle().settings.question_mining.min_question_chars
        if len(cleaned) < min_chars:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message=f"问题文本长度不能少于 {min_chars} 个字符",
                http_status=400,
            )
        q.text = cleaned
        if "is_branded" not in payload or payload["is_branded"] is None:
            entities = _load_workspace_entities(db, workspace_id)
            q.is_branded = _detect_is_branded(cleaned, entities)

    for field in ("intent", "buyer_role", "quadrant", "region", "condition", "cluster_id"):
        if field in payload and payload[field] is not None:
            setattr(q, field, payload[field])
    if "is_branded" in payload and payload["is_branded"] is not None:
        q.is_branded = bool(payload["is_branded"])

    db.commit()
    db.refresh(q)
    return q


def delete_question(db: Session, workspace_id: str, question_id: str) -> None:
    """删除当前工作区中的问题。"""
    q = get_question(db, workspace_id, question_id)
    db.delete(q)
    db.commit()


def mine_questions(db: Session, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """多源真实问题挖掘：脱敏询盘抽取 + 销售问卷脱敏导入 + 真实搜索下拉/问答挖掘（零模板拼词）。"""
    from app.services.buyer_question_miner import mine_real_purchase_keywords

    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]
    mining_cfg = bundle.settings.question_mining

    entities = _load_workspace_entities(db, workspace_id)
    existing_questions = list_questions(db, workspace_id)
    existing_keys = {_normalize_question_key(q.text) for q in existing_questions}

    raw_candidates: list[dict[str, Any]] = []
    masking_totals: Counter[str] = Counter()

    # 1. 从已入库脱敏询盘抽取（第一优先，附带 inquiry:<id> 真实凭证）
    if payload.get("include_inquiries", True):
        inq_stmt = (
            select(Inquiry)
            .where(Inquiry.workspace_id == workspace_id)
            .order_by(Inquiry.occurred_at.desc())
        )
        inquiries = list(db.scalars(inq_stmt).all())
        for inq in inquiries:
            extracted = list(inq.extracted_questions or [])
            if not extracted and inq.masked_text:
                extracted = inquiry_masker.extract_questions_from_masked_text(inq.masked_text)
            for q_text in extracted:
                raw_candidates.append(
                    {
                        "text": q_text,
                        "source_type": QuestionSourceType.INQUIRY,
                        "source_evidence": f"inquiry:{inq.id}",
                    }
                )

    # 2. 销售/技术问卷常见问句导入（强制先过 PII 脱敏再入库）
    sales_texts = payload.get("sales_form_texts") or []
    for raw_line in sales_texts:
        cleaned_raw = str(raw_line or "").strip()
        if not cleaned_raw:
            continue
        masked_line, stats = inquiry_masker.mask_inquiry_text(cleaned_raw)
        masking_totals.update(stats)
        extracted = inquiry_masker.extract_questions_from_masked_text(masked_line)
        items_to_add = extracted if extracted else [masked_line.strip()]
        for item_text in items_to_add:
            raw_candidates.append(
                {
                    "text": item_text,
                    "source_type": QuestionSourceType.SALES_FORM,
                    "source_evidence": "sales_form:manual",
                }
            )

    # 3. 真实公开词库挖掘（百度/搜狗/1688 下拉联想原词 + 清洗后的带源 URL 采购问答句；搜索无结果诚实返回 0 条）
    if payload.get("mine_web_signals", False) or payload.get("expand_from_pack", False):
        products = [str(p).strip() for p in (payload.get("products") or []) if str(p).strip()]
        if not products:
            products = list(pack.seed_keywords.products[:3])
        max_keywords = int(payload.get("max_expand") or mining_cfg.max_template_expand_default)
        mined = mine_real_purchase_keywords(
            company_name=ws.name,
            core_products=products,
            region=str(payload.get("region") or ""),
            max_keywords=max_keywords,
        )
        for item in mined:
            if item.get("is_rejected"):
                continue
            ev = str(item.get("source_evidence") or "").strip()
            if not ev:
                continue
            raw_candidates.append(
                {
                    "text": item["text"],
                    "intent": QuestionIntent(item["intent"]),
                    "source_type": QuestionSourceType(item["source_type"]),
                    "source_evidence": ev,
                }
            )

    created_items: list[Question] = []
    skipped_duplicate = 0

    for cand in raw_candidates:
        text = str(cand["text"]).strip()
        evidence = str(cand.get("source_evidence") or "").strip()
        if len(text) < mining_cfg.min_question_chars or not evidence:
            continue
        norm_key = _normalize_question_key(text)
        if not norm_key or norm_key in existing_keys:
            skipped_duplicate += 1
            continue
        existing_keys.add(norm_key)

        intent = _infer_intent(text, cand.get("intent"))
        buyer_role = _infer_buyer_role(text, intent)
        region, condition = _extract_region_and_condition(
            text, pack, cand.get("region"), cand.get("condition")
        )
        is_branded = _detect_is_branded(text, entities)

        q = Question(
            workspace_id=workspace_id,
            text=text,
            intent=intent,
            buyer_role=buyer_role,
            region=region,
            condition=condition,
            is_branded=is_branded,
            quadrant=QuestionQuadrant.UNCLASSIFIED,
            source_type=cand["source_type"],
            source_evidence=evidence,
        )
        db.add(q)
        created_items.append(q)

    db.commit()
    for q in created_items:
        db.refresh(q)

    return {
        "created_count": len(created_items),
        "skipped_duplicate_count": skipped_duplicate,
        "masking_stats": {
            "phone": masking_totals["phone"],
            "email": masking_totals["email"],
            "social": masking_totals["social"],
            "person": masking_totals["person"],
            "company": masking_totals["company"],
        },
        "items": created_items,
    }


def ingest_followup_questions(
    db: Session,
    workspace_id: str,
    followups: list[str],
    *,
    source_tag: str = "ai_answer_followup",
) -> int:
    """将 C 端校准捕获的 AI 推荐追问去重后反哺入问题库（source_type=ai_followup）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]
    min_chars = bundle.settings.question_mining.min_question_chars

    entities = _load_workspace_entities(db, workspace_id)
    existing_keys = {_normalize_question_key(q.text) for q in list_questions(db, workspace_id)}

    added = 0
    for raw in followups:
        cleaned = str(raw or "").strip()
        if len(cleaned) < min_chars:
            continue
        norm = _normalize_question_key(cleaned)
        if not norm or norm in existing_keys:
            continue
        existing_keys.add(norm)

        intent = _infer_intent(cleaned)
        buyer_role = _infer_buyer_role(cleaned, intent)
        region, condition = _extract_region_and_condition(cleaned, pack)
        is_branded = _detect_is_branded(cleaned, entities)

        db.add(
            Question(
                workspace_id=workspace_id,
                text=cleaned,
                intent=intent,
                buyer_role=buyer_role,
                region=region,
                condition=condition,
                is_branded=is_branded,
                quadrant=QuestionQuadrant.UNCLASSIFIED,
                source_type=QuestionSourceType.AI_FOLLOWUP,
                source_evidence=f"ai_followup:{source_tag}",
            )
        )
        added += 1

    if added > 0:
        db.flush()
    return added
