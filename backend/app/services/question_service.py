"""问题挖掘、同义聚类、商机四象限分级与不可变考核题库冻结业务服务。

严格遵循 AGENTS.md 与 docs/SPEC.md 3.2 / 4.2 节：
1. 强制 workspace_id 多租户硬隔离，所有查询/变更仅作用于当前工作区；
2. 销售问卷粘贴与询盘抽取严禁落库明文 PII，必须经 inquiry_masker.mask_inquiry_text 脱敏；
3. 模板裂变 100% 离线读取行业包配置，严禁调用外部付费大模型 API；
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
    BuyerRole,
    Entity,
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
    (QuestionIntent.COMPARISON, ("区别", "差异", "对比", "替代", "哪个好", "vs", "还是", "celite")),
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


def _normalize_question_key(text: str) -> str:
    """规范化题干用于精确去重。"""
    cleaned = re.sub(r"[\s？?。，,、；;!！:：]+", "", (text or "").strip().lower())
    return cleaned


def _load_workspace_entities(db: Session, workspace_id: str) -> list[Entity]:
    stmt = select(Entity).where(Entity.workspace_id == workspace_id)
    return list(db.scalars(stmt).all())


def _detect_is_branded(text: str, entities: list[Entity]) -> bool:
    """检测问题是否包含当前工作区追踪的任意实体名称或正别名（不区分大小写）。"""
    lowered = (text or "").lower()
    if not lowered:
        return False
    for ent in entities:
        candidates = [ent.name, *(ent.aliases or [])]
        for token in candidates:
            cleaned = str(token or "").strip().lower()
            if len(cleaned) >= 2 and cleaned in lowered:
                return True
    return False


def _infer_intent(text: str, explicit: QuestionIntent | None = None) -> QuestionIntent:
    if explicit is not None:
        return explicit
    lowered = (text or "").lower()
    for intent, keywords in _INTENT_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return intent
    return QuestionIntent.SELECTION


def _infer_buyer_role(
    text: str,
    intent: QuestionIntent,
    explicit: BuyerRole | None = None,
) -> BuyerRole:
    if explicit is not None:
        return explicit
    lowered = (text or "").lower()
    for role, keywords in _ROLE_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return role
    if intent in {QuestionIntent.PRICING, QuestionIntent.SUPPLIER, QuestionIntent.COMPLIANCE}:
        return BuyerRole.PROCUREMENT
    if intent in {QuestionIntent.SELECTION, QuestionIntent.TROUBLESHOOTING, QuestionIntent.COMPARISON}:
        return BuyerRole.ENGINEER
    return BuyerRole.UNKNOWN


def _extract_region_and_condition(
    text: str,
    pack: IndustryPackConfig,
    explicit_region: str | None = None,
    explicit_condition: str | None = None,
) -> tuple[str | None, str | None]:
    region = (explicit_region or "").strip() or None
    condition = (explicit_condition or "").strip() or None
    if region is None:
        for origin in pack.entity_anchors.major_origins:
            if origin in text:
                region = origin
                break
    if condition is None:
        for app_name in [*pack.seed_keywords.applications, *pack.seed_keywords.processes]:
            if app_name in text:
                condition = app_name
                break
    return region, condition


def _tokenize_zh(text: str) -> list[str]:
    return [
        tok.strip().lower()
        for tok in jieba.lcut(text or "")
        if tok.strip() and tok.strip().lower() not in _STOP_TOKENS
    ]


def _compute_question_similarity(text_a: str, text_b: str) -> float:
    """结合 jieba 中文分词 Jaccard 与 rapidfuzz Token Set 比例计算语义近似度。"""
    tokens_a = _tokenize_zh(text_a)
    tokens_b = _tokenize_zh(text_b)
    if not tokens_a or not tokens_b:
        return fuzz.ratio(text_a, text_b) / 100.0
    set_a = set(tokens_a)
    set_b = set(tokens_b)
    union_len = len(set_a | set_b)
    jaccard = (len(set_a & set_b) / union_len) if union_len else 0.0
    rf_score = fuzz.token_set_ratio(" ".join(tokens_a), " ".join(tokens_b)) / 100.0
    return 0.45 * jaccard + 0.55 * rf_score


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
        source_type=payload.get("source_type") or QuestionSourceType.SALES_FORM,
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


def _expand_from_industry_pack(
    pack: IndustryPackConfig,
    intents_filter: list[QuestionIntent] | None,
    products_filter: list[str] | None,
    applications_filter: list[str] | None,
    region_override: str | None,
    condition_override: str | None,
    max_expand: int,
) -> list[dict[str, Any]]:
    """基于行业包模板与词库执行零成本离线裂变。"""
    products = [p.strip() for p in (products_filter or []) if p.strip()] or list(pack.seed_keywords.products)
    applications = [a.strip() for a in (applications_filter or []) if a.strip()] or list(pack.seed_keywords.applications)
    standards = list(pack.entity_anchors.standards) or ["行业标准"]
    origins = list(pack.entity_anchors.major_origins) or ["国内"]
    region_pool = [region_override.strip()] if (region_override and region_override.strip()) else origins
    condition_pool = (
        [condition_override.strip()] if (condition_override and condition_override.strip()) else applications
    )

    templates_by_intent: dict[QuestionIntent, list[str]] = {
        QuestionIntent.SELECTION: pack.question_templates.selection,
        QuestionIntent.COMPARISON: pack.question_templates.comparison,
        QuestionIntent.TROUBLESHOOTING: pack.question_templates.troubleshooting,
        QuestionIntent.SUPPLIER: pack.question_templates.supplier,
        QuestionIntent.PRICING: pack.question_templates.pricing,
        QuestionIntent.COMPLIANCE: pack.question_templates.compliance,
    }
    target_intents = intents_filter or list(templates_by_intent.keys())

    candidates: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    for intent in target_intents:
        tpl_list = templates_by_intent.get(intent, [])
        for tpl_idx, tpl in enumerate(tpl_list):
            for p_idx, product in enumerate(products):
                app = applications[(p_idx + tpl_idx) % len(applications)]
                std = standards[(p_idx + tpl_idx) % len(standards)]
                reg = region_pool[(p_idx + tpl_idx) % len(region_pool)]
                cond = condition_pool[(p_idx + tpl_idx) % len(condition_pool)]
                rendered = (
                    tpl.replace("{product}", product)
                    .replace("{application}", app)
                    .replace("{standard}", std)
                    .replace("{region}", reg)
                    .replace("{condition}", cond)
                    .strip()
                )
                norm = _normalize_question_key(rendered)
                if not norm or norm in seen_keys:
                    continue
                seen_keys.add(norm)
                candidates.append(
                    {
                        "text": rendered,
                        "intent": intent,
                        "region": reg if "{region}" in tpl else None,
                        "condition": cond if ("{condition}" in tpl or "{application}" in tpl) else None,
                        "source_type": QuestionSourceType.LLM_EXPAND,
                    }
                )
                if len(candidates) >= max_expand:
                    return candidates
    return candidates


def mine_questions(db: Session, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """多源问题挖掘：脱敏询盘抽取 + 销售问卷脱敏导入 + 行业包模板离线裂变。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]
    mining_cfg = bundle.settings.question_mining

    entities = _load_workspace_entities(db, workspace_id)
    existing_questions = list_questions(db, workspace_id)
    existing_keys = {_normalize_question_key(q.text) for q in existing_questions}

    raw_candidates: list[dict[str, Any]] = []
    masking_totals: Counter[str] = Counter()

    # 1. 从已入库脱敏询盘抽取（第一优先）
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
                    }
                )

    # 2. 销售/技术问卷常见 20 问导入（强制先过 PII 脱敏再入库）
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
                }
            )

    # 3. 行业包模板离线裂变
    if payload.get("expand_from_pack", False):
        max_expand = int(payload.get("max_expand") or mining_cfg.max_template_expand_default)
        expanded = _expand_from_industry_pack(
            pack=pack,
            intents_filter=payload.get("intents"),
            products_filter=payload.get("products"),
            applications_filter=payload.get("applications"),
            region_override=payload.get("region"),
            condition_override=payload.get("condition"),
            max_expand=max_expand,
        )
        raw_candidates.extend(expanded)

    created_items: list[Question] = []
    skipped_duplicate = 0

    for cand in raw_candidates:
        text = str(cand["text"]).strip()
        if len(text) < mining_cfg.min_question_chars:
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
            )
        )
        added += 1

    if added > 0:
        db.flush()
    return added


def cluster_questions(
    db: Session,
    workspace_id: str,
    similarity_threshold: float | None = None,
) -> dict[str, Any]:
    """对当前工作区问题执行同义聚类（2 题及以上分配统一 cluster_id）。"""
    workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    threshold = (
        float(similarity_threshold)
        if similarity_threshold is not None
        else bundle.settings.question_mining.cluster_similarity_threshold
    )

    questions = list_questions(db, workspace_id)
    n = len(questions)
    if n == 0:
        return {"total_questions": 0, "cluster_count": 0, "clustered_questions": 0, "clusters": []}

    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        for j in range(i + 1, n):
            if _compute_question_similarity(questions[i].text, questions[j].text) >= threshold:
                _union(i, j)

    groups: dict[int, list[Question]] = defaultdict(list)
    for idx, q in enumerate(questions):
        groups[_find(idx)].append(q)

    clusters_summary: list[dict[str, Any]] = []
    clustered_questions = 0

    for members in groups.values():
        if len(members) >= 2:
            existing_ids = [m.cluster_id for m in members if m.cluster_id]
            cid = Counter(existing_ids).most_common(1)[0][0] if existing_ids else str(uuid.uuid4())
            for m in members:
                m.cluster_id = cid
            clustered_questions += len(members)
            clusters_summary.append(
                {
                    "cluster_id": cid,
                    "representative_text": members[0].text,
                    "member_count": len(members),
                    "question_ids": [m.id for m in members],
                }
            )
        else:
            members[0].cluster_id = None

    db.commit()
    return {
        "total_questions": n,
        "cluster_count": len(clusters_summary),
        "clustered_questions": clustered_questions,
        "similarity_threshold": threshold,
        "clusters": clusters_summary,
    }


def merge_question_cluster(
    db: Session,
    workspace_id: str,
    question_ids: list[str],
) -> dict[str, Any]:
    """人工将选定问题合并至同一个同义问题簇。"""
    workspace_service.get_workspace(db, workspace_id)
    unique_ids = list(dict.fromkeys([qid.strip() for qid in question_ids if qid and qid.strip()]))
    if len(unique_ids) < 2:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="至少选择 2 道问题才能合并为同义问题簇",
            http_status=400,
        )

    stmt = select(Question).where(
        Question.workspace_id == workspace_id,
        Question.id.in_(unique_ids),
    )
    matched = list(db.scalars(stmt).all())
    if len(matched) != len(unique_ids):
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="部分所选问题不存在或不属于当前工作区",
            http_status=404,
        )

    cid = next((q.cluster_id for q in matched if q.cluster_id), None) or str(uuid.uuid4())
    for q in matched:
        q.cluster_id = cid
    db.commit()

    return {
        "cluster_id": cid,
        "merged_count": len(matched),
        "question_ids": [q.id for q in matched],
    }


def classify_workspace_quadrants(
    db: Session,
    workspace_id: str,
    overrides: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """调用纯函数指标引擎批量划分当前工作区非品牌商机题的四象限。"""
    workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    thresholds = bundle.settings.quadrant.thresholds
    source_scores = bundle.settings.question_mining.source_demand_scores.model_dump()

    override_map = {str(item["question_id"]): item for item in (overrides or []) if item.get("question_id")}
    questions = list_questions(db, workspace_id)

    cluster_sizes: Counter[str] = Counter(q.cluster_id for q in questions if q.cluster_id)
    counts_by_quadrant: Counter[str] = Counter()
    classified_count = 0

    for q in questions:
        if q.is_branded:
            q.quadrant = QuestionQuadrant.UNCLASSIFIED
            counts_by_quadrant[q.quadrant.value] += 1
            continue

        ov = override_map.get(q.id)
        if ov is not None:
            demand_score = float(ov["demand_score"])
            self_vis = float(ov["self_visibility"])
            comp_vis = float(ov["competitor_visibility"])
            hhi = float(ov["hhi"])
            avg_brands = float(ov["avg_brands_mentioned"])
        else:
            base_demand = float(source_scores.get(q.source_type.value, 0.50))
            c_size = cluster_sizes.get(q.cluster_id, 1) if q.cluster_id else 1
            cluster_bonus = min(0.15, max(0, c_size - 1) * 0.05)
            demand_score = min(1.0, base_demand + cluster_bonus)

            # 基线实测前初筛：无特定工况/地域且无同义复现的孤立泛化模板题视为低需求放弃区
            if (
                q.source_type == QuestionSourceType.LLM_EXPAND
                and not q.condition
                and not q.region
                and c_size == 1
            ):
                demand_score = max(0.0, demand_score - 0.10)

            self_vis = 0.0
            if q.source_type == QuestionSourceType.COMPETITOR:
                comp_vis = max(thresholds.visibility_mid + 0.25, 0.55)
                hhi = max(thresholds.hhi_mid + 0.15, 0.40)
                avg_brands = 1.2
            elif q.intent in {QuestionIntent.SUPPLIER, QuestionIntent.PRICING}:
                comp_vis = max(thresholds.visibility_mid + 0.30, 0.60)
                hhi = max(0.05, thresholds.hhi_mid - 0.10)
                avg_brands = thresholds.avg_brands_blue_ocean_max + 2.5
            elif q.intent == QuestionIntent.COMPARISON:
                comp_vis = max(thresholds.visibility_mid + 0.15, 0.45)
                hhi = max(thresholds.hhi_mid + 0.10, 0.35)
                avg_brands = 1.4
            else:
                comp_vis = max(0.0, thresholds.visibility_mid - 0.20)
                hhi = 0.0
                avg_brands = 0.4

        label = classify_question_quadrant(
            demand_score=demand_score,
            self_visibility=self_vis,
            competitor_visibility=comp_vis,
            hhi=hhi,
            avg_brands_mentioned=avg_brands,
            visibility_mid=thresholds.visibility_mid,
            demand_mid=thresholds.demand_mid,
            hhi_mid=thresholds.hhi_mid,
            avg_brands_blue_ocean_max=thresholds.avg_brands_blue_ocean_max,
        )
        q.quadrant = QuestionQuadrant(label)
        counts_by_quadrant[label] += 1
        classified_count += 1

    db.commit()
    return {
        "total_questions": len(questions),
        "classified_non_branded": classified_count,
        "counts_by_quadrant": dict(counts_by_quadrant),
    }


def _resolve_items_for_set(
    db: Session,
    workspace_id: str,
    raw_items: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """校验题库入库明细归属当前工作区并执行纯函数设计校验。"""
    workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    control_ratio_min = bundle.settings.design.control_ratio_min

    req_ids = [str(item.get("question_id") or "").strip() for item in raw_items]
    unique_ids = list(dict.fromkeys([qid for qid in req_ids if qid]))
    q_map: dict[str, Question] = {}
    if unique_ids:
        stmt = select(Question).where(
            Question.workspace_id == workspace_id,
            Question.id.in_(unique_ids),
        )
        for q in db.scalars(stmt).all():
            q_map[q.id] = q

    missing = [qid for qid in unique_ids if qid not in q_map]
    if missing:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"部分题目不存在或不属于当前工作区：{', '.join(missing[:5])}",
            http_status=404,
        )

    snapshot_items: list[dict[str, Any]] = []
    for item in raw_items:
        qid = str(item.get("question_id") or "").strip()
        q = q_map.get(qid)
        if q is None:
            snapshot_items.append({"question_id": qid, "group": item.get("group")})
            continue
        snapshot_items.append(
            {
                "question_id": q.id,
                "text": q.text,
                "group": str(item.get("group") or "").strip(),
                "is_branded": bool(q.is_branded),
                "intent": q.intent.value,
                "buyer_role": q.buyer_role.value,
                "quadrant": q.quadrant.value,
                "source_type": q.source_type.value,
                "cluster_id": q.cluster_id,
            }
        )

    validation = validate_question_set_design(
        items=snapshot_items,
        control_ratio_min=control_ratio_min,
    )
    return snapshot_items, validation


def validate_question_set_items(
    db: Session,
    workspace_id: str,
    raw_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """实时校验拟冻结题库的对照组比例、非品牌限制与意图分布。"""
    _, validation = _resolve_items_for_set(db, workspace_id, raw_items)
    return validation


def freeze_question_set(
    db: Session,
    workspace_id: str,
    version_tag: str,
    raw_items: list[dict[str, Any]],
) -> QuestionSet:
    """校验并冻结不可变考核题库快照（冻结后严禁任何修改或删除）。"""
    cleaned_tag = (version_tag or "").strip()
    if not cleaned_tag:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="题库版本标识（version_tag）不能为空",
            http_status=400,
        )

    dup_stmt = select(QuestionSet).where(
        QuestionSet.workspace_id == workspace_id,
        QuestionSet.version_tag == cleaned_tag,
    )
    if db.scalar(dup_stmt) is not None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"当前工作区已存在题库版本 '{cleaned_tag}'，请使用新版本号",
            http_status=400,
        )

    snapshot_items, validation = _resolve_items_for_set(db, workspace_id, raw_items)
    if not validation["is_valid"]:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="；".join(validation["errors"]),
            http_status=400,
            data=validation,
        )

    qs = QuestionSet(
        workspace_id=workspace_id,
        version_tag=cleaned_tag,
        is_frozen=True,
        frozen_at=datetime.now(timezone.utc),
        items_snapshot=snapshot_items,
    )
    db.add(qs)
    db.commit()
    db.refresh(qs)
    return qs


def list_question_sets(db: Session, workspace_id: str) -> list[QuestionSet]:
    """查询当前工作区全部考核题库版本。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = (
        select(QuestionSet)
        .where(QuestionSet.workspace_id == workspace_id)
        .order_by(QuestionSet.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def delete_question_set(db: Session, workspace_id: str, question_set_id: str) -> None:
    """删除考核题库（若已冻结则在 Service 层与 ORM 钩子双层阻断）。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = select(QuestionSet).where(
        QuestionSet.id == question_set_id,
        QuestionSet.workspace_id == workspace_id,
    )
    qs = db.scalar(stmt)
    if qs is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区不存在题库版本 '{question_set_id}'",
            http_status=404,
        )
    if qs.is_frozen:
        raise AppError(
            code=ErrorCode.IMMUTABLE_RECORD_VIOLATION,
            message=f"题库版本 '{qs.version_tag}' 已冻结（is_frozen=True），严禁修改或删除",
            http_status=400,
        )
    db.delete(qs)
    db.commit()
