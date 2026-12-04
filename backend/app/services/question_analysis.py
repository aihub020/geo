"""问题文本归一、意图与采购角色推断、相似度聚类与四象限分类引擎。"""

from __future__ import annotations

import re
import uuid
from collections import Counter, defaultdict
from typing import Any

import jieba
from rapidfuzz import fuzz

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    BuyerRole,
    Entity,
    EntityRole,
    Question,
    QuestionIntent,
    QuestionQuadrant,
    QuestionSourceType,
)
from app.metrics.quadrant import classify_question_quadrant
from app.services import workspace_service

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

    from app.services.question_service import list_questions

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
    from app.services.question_service import list_questions

    questions = list_questions(db, workspace_id)

    cluster_sizes: Counter[str] = Counter(q.cluster_id for q in questions if q.cluster_id)
    counts_by_quadrant: Counter[str] = Counter()
    classified_count = 0
    untested_count = 0

    # 读取真实已落库的 AI 回答与实体提及，严禁无实测数据时凭题型拍脑袋编造竞品占有率
    entities_by_id = {
        e.id: e
        for e in db.scalars(select(Entity).where(Entity.workspace_id == workspace_id)).all()
    }
    valid_records = list(
        db.scalars(
            select(AnswerRecord).where(
                AnswerRecord.workspace_id == workspace_id,
                AnswerRecord.is_valid.is_(True),
            )
        ).all()
    )
    records_by_qid: dict[str, list[AnswerRecord]] = defaultdict(list)
    rec_ids: list[str] = []
    for rec in valid_records:
        records_by_qid[rec.question_id].append(rec)
        rec_ids.append(rec.id)

    mentions_by_rec: dict[str, list[AnswerMention]] = defaultdict(list)
    if rec_ids:
        for m in db.scalars(select(AnswerMention).where(AnswerMention.answer_record_id.in_(rec_ids))).all():
            mentions_by_rec[m.answer_record_id].append(m)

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
            q_recs = records_by_qid.get(q.id) or []
            if not q_recs:
                q.quadrant = QuestionQuadrant.UNCLASSIFIED
                counts_by_quadrant[q.quadrant.value] += 1
                untested_count += 1
                continue

            base_demand = float(source_scores.get(q.source_type.value, 0.50))
            c_size = cluster_sizes.get(q.cluster_id, 1) if q.cluster_id else 1
            cluster_bonus = min(0.15, max(0, c_size - 1) * 0.05)
            demand_score = min(1.0, base_demand + cluster_bonus)

            total_n = len(q_recs)
            self_hits = 0
            comp_hits = 0
            total_distinct_comp = 0
            comp_entity_counts: Counter[str] = Counter()
            for rec in q_recs:
                r_mentions = mentions_by_rec.get(rec.id) or []
                has_self = False
                comp_ids_in_rec: set[str] = set()
                for m in r_mentions:
                    ent = entities_by_id.get(m.entity_id)
                    if not ent:
                        continue
                    if ent.role == EntityRole.SELF:
                        has_self = True
                    elif ent.role == EntityRole.COMPETITOR:
                        comp_ids_in_rec.add(ent.id)
                        comp_entity_counts[ent.id] += 1
                if has_self:
                    self_hits += 1
                if comp_ids_in_rec:
                    comp_hits += 1
                    total_distinct_comp += len(comp_ids_in_rec)

            self_vis = self_hits / total_n
            comp_vis = comp_hits / total_n
            avg_brands = total_distinct_comp / total_n
            total_comp_mentions = sum(comp_entity_counts.values())
            hhi = (
                sum((cnt / total_comp_mentions) ** 2 for cnt in comp_entity_counts.values())
                if total_comp_mentions > 0
                else 0.0
            )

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
        "untested_non_branded": untested_count,
        "counts_by_quadrant": dict(counts_by_quadrant),
    }
