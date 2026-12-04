"""同题换问法测稳定度服务（利用 questions.cluster_id 实现真实父级词 + 3 种 AI 同义口语问法扩写与稳定度判定）。

规则：
- 基于已入库的真实父级词（非 AI 改写候选），调用真实大模型生成 3 种同义口语问法候选，强绑定父级真实词 ID（source_evidence="ai_rewrite_of:<parent_id>"）与共享 cluster_id；
- Fail-Closed 铁律：未配置大模型 API Key、额度不足或调用超时/失败时直接报错中止，严禁静默降级为固定模板句；
- 统计同题多种问法的实测结果：
  - 进入前排（排名 <= 3 或被推荐）>= 2 次 → 标为 "stable"（稳定上榜）
  - 仅 1 次 → 标为 "fluctuating"（排名波动待巩固）
  - 0 次 → 标为 "absent"（暂未上榜）
  - 尚无实测记录 → 标为 "untested"（待实测）
"""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from typing import Any, Callable

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Entity,
    EntityRole,
    Question,
    QuestionSourceType,
)
from app.providers.ai.probe_client import get_real_api_key, load_dotenv_into_environ
from app.services import workspace_service

STABILITY_LABELS: dict[str, str] = {
    "stable": "稳定上榜",
    "fluctuating": "排名波动待巩固",
    "absent": "暂未上榜",
    "untested": "待实测",
}

_LLM_PROVIDER_ENDPOINTS: tuple[tuple[str, str, str], ...] = (
    ("DASHSCOPE_API_KEY", "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions", "qwen-plus"),
    ("DEEPSEEK_API_KEY", "https://api.deepseek.com/chat/completions", "deepseek-chat"),
    ("KIMI_API_KEY", "https://api.moonshot.cn/v1/chat/completions", "moonshot-v1-8k"),
    ("ZHIPU_API_KEY", "https://open.bigmodel.cn/api/paas/v4/chat/completions", "glm-4-flash"),
)


def rewrite_synonym_variants_with_llm(base_text: str, count: int = 3) -> list[str]:
    """调用真实大模型基于已入库真实词生成 3 种同义口语问法（Fail-Closed，严禁静默降级模板）。"""
    clean = (base_text or "").strip()
    if not clean:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="原始问题文本为空，无法生成同义口语问法",
            http_status=400,
        )

    load_dotenv_into_environ(REPO_ROOT / ".env")
    chosen: tuple[str, str, str] | None = None
    for env_key, url, model in _LLM_PROVIDER_ENDPOINTS:
        api_key = get_real_api_key(env_key)
        if api_key:
            chosen = (api_key, url, model)
            break

    if chosen is None:
        raise AppError(
            code=ErrorCode.EXTERNAL_SERVICE_ERROR,
            message="未配置可用的大模型 API Key（DASHSCOPE/DEEPSEEK/KIMI/ZHIPU），无法执行真实同义口语改写（严禁降级为离线模板）。",
            http_status=503,
        )

    api_key, endpoint_url, model_name = chosen
    prompt = (
        f"你是工业 B2B 采购用户语义研究员。请将下面这条真实买家问题改写为 {count} 种不同口吻的中文口语同义问法，"
        "保持完全相同的采购意图与产品对象，不要编造品牌名，不要加序号前缀。\n"
        f"原始真实问题：{clean}\n"
        '严格返回 JSON：{"variants": ["问法1", "问法2", "问法3"]}'
    )
    try:
        with httpx.Client(timeout=20.0, trust_env=False) as client:
            resp = client.post(
                endpoint_url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model_name,
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.4,
                },
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            parsed = json.loads(content)
            raw_list = parsed.get("variants") if isinstance(parsed, dict) else None
    except Exception as exc:
        raise AppError(
            code=ErrorCode.EXTERNAL_SERVICE_ERROR,
            message=f"大模型同义口语改写调用失败（{exc}），已按 Fail-Closed 原则中止，严禁降级为离线模板。",
            http_status=502,
        ) from exc

    if not isinstance(raw_list, list):
        raise AppError(
            code=ErrorCode.EXTERNAL_SERVICE_ERROR,
            message="大模型返回的同义口语改写格式无效，已中止入库。",
            http_status=502,
        )

    variants: list[str] = []
    seen = {clean}
    for item in raw_list:
        text = str(item or "").strip()
        if len(text) >= 6 and text not in seen:
            seen.add(text)
            variants.append(text)
        if len(variants) >= count:
            break

    if not variants:
        raise AppError(
            code=ErrorCode.EXTERNAL_SERVICE_ERROR,
            message="大模型未返回有效的同义口语问法，已中止入库。",
            http_status=502,
        )
    return variants


def generate_synonym_variants(
    db: Session,
    workspace_id: str,
    question_id: str,
    *,
    llm_rewriter: Callable[[str, int], list[str]] | None = None,
) -> dict[str, Any]:
    """基于已入库真实父级词调用大模型生成 3 种同义口语问法候选，强绑定父级真实词 ID。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    origin = db.scalar(
        select(Question).where(
            Question.id == question_id,
            Question.workspace_id == ws.id,
        )
    )
    if origin is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在问题 '{question_id}'",
            http_status=404,
        )
    if origin.source_type == QuestionSourceType.LLM_EXPAND:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="不能基于 AI 改写候选词再次扩写，请选择已入库的真实父级词。",
            http_status=400,
        )

    cluster_id = origin.cluster_id or str(uuid.uuid4())
    origin.cluster_id = cluster_id

    existing_in_cluster = list(
        db.scalars(
            select(Question).where(
                Question.workspace_id == ws.id,
                Question.cluster_id == cluster_id,
            )
        ).all()
    )
    existing_texts = {q.text.strip() for q in existing_in_cluster}
    existing_rewrites = [
        q for q in existing_in_cluster if q.source_evidence == f"ai_rewrite_of:{origin.id}"
    ]

    created: list[Question] = []
    target_rewrites = 3
    if len(existing_rewrites) < target_rewrites:
        needed = target_rewrites - len(existing_rewrites)
        rewriter = llm_rewriter or rewrite_synonym_variants_with_llm
        generated_texts = rewriter(origin.text, needed)
        for v_text in generated_texts:
            if len(created) >= needed:
                break
            cleaned_v = v_text.strip()
            if not cleaned_v or cleaned_v in existing_texts:
                continue
            row = Question(
                workspace_id=ws.id,
                text=cleaned_v,
                cluster_id=cluster_id,
                intent=origin.intent,
                buyer_role=origin.buyer_role,
                region=origin.region,
                condition=origin.condition,
                is_branded=origin.is_branded,
                quadrant=origin.quadrant,
                source_type=QuestionSourceType.LLM_EXPAND,
                source_evidence=f"ai_rewrite_of:{origin.id}",
                opportunity_card_id=origin.opportunity_card_id,
            )
            db.add(row)
            existing_texts.add(cleaned_v)
            created.append(row)

    db.commit()
    for row in created:
        db.refresh(row)

    all_members = list(
        db.scalars(
            select(Question)
            .where(Question.workspace_id == ws.id, Question.cluster_id == cluster_id)
            .order_by(Question.created_at.asc())
        ).all()
    )
    return {
        "cluster_id": cluster_id,
        "origin_question_id": origin.id,
        "created_count": len(created),
        "total_variants": len(all_members),
        "variants": [
            {
                "id": q.id,
                "text": q.text,
                "intent": q.intent.value,
                "buyer_role": q.buyer_role.value,
                "source_type": q.source_type.value,
                "source_evidence": q.source_evidence,
                "is_origin": q.id == origin.id,
                "is_ai_rewrite_candidate": q.source_type == QuestionSourceType.LLM_EXPAND,
                "parent_question_id": (
                    q.source_evidence.removeprefix("ai_rewrite_of:")
                    if (q.source_evidence or "").startswith("ai_rewrite_of:")
                    else None
                ),
            }
            for q in all_members
        ],
    }


def evaluate_cluster_stability(variant_outcomes: list[dict[str, Any]]) -> dict[str, Any]:
    """纯函数：根据同题 3 问各自是否进入前排，判定稳定度等级。"""
    tested = [v for v in variant_outcomes if v.get("tested")]
    top_hits = sum(1 for v in tested if v.get("is_top_ranked"))
    if not tested:
        status = "untested"
    elif top_hits >= 2:
        status = "stable"
    elif top_hits == 1:
        status = "fluctuating"
    else:
        status = "absent"
    return {
        "stability_status": status,
        "stability_label": STABILITY_LABELS[status],
        "variant_count": len(variant_outcomes),
        "tested_count": len(tested),
        "top_ranked_count": top_hits,
    }


def compute_workspace_question_stability(
    db: Session,
    workspace_id: str,
) -> dict[str, Any]:
    """统计工作区所有已绑定同义换问（cluster_id 非空且成员 >= 2）的稳定度表现。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    clustered_qs = list(
        db.scalars(
            select(Question)
            .where(
                Question.workspace_id == ws.id,
                Question.cluster_id.is_not(None),
                Question.is_branded.is_(False),
            )
            .order_by(Question.created_at.asc())
        ).all()
    )
    by_cluster: dict[str, list[Question]] = defaultdict(list)
    for q in clustered_qs:
        if q.cluster_id:
            by_cluster[q.cluster_id].append(q)

    multi_clusters = {cid: qs for cid, qs in by_cluster.items() if len(qs) >= 2}
    if not multi_clusters:
        return {
            "workspace_id": ws.id,
            "total_clusters": 0,
            "stable_count": 0,
            "fluctuating_count": 0,
            "absent_count": 0,
            "untested_count": 0,
            "clusters": [],
        }

    self_ids = set(
        db.scalars(
            select(Entity.id).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.SELF)
        ).all()
    )
    q_ids = [q.id for qs in multi_clusters.values() for q in qs]
    latest_rec_by_q: dict[str, AnswerRecord] = {}
    for rec in db.scalars(
        select(AnswerRecord)
        .where(
            AnswerRecord.workspace_id == ws.id,
            AnswerRecord.question_id.in_(q_ids),
            AnswerRecord.is_valid.is_(True),
        )
        .order_by(AnswerRecord.created_at.desc())
    ).all():
        if rec.question_id not in latest_rec_by_q:
            latest_rec_by_q[rec.question_id] = rec

    rec_ids = [r.id for r in latest_rec_by_q.values()]
    self_mentions_by_rec: dict[str, list[AnswerMention]] = defaultdict(list)
    if rec_ids and self_ids:
        for m in db.scalars(
            select(AnswerMention).where(
                AnswerMention.workspace_id == ws.id,
                AnswerMention.answer_record_id.in_(rec_ids),
                AnswerMention.entity_id.in_(self_ids),
            )
        ).all():
            self_mentions_by_rec[m.answer_record_id].append(m)

    cluster_items: list[dict[str, Any]] = []
    counts = {"stable": 0, "fluctuating": 0, "absent": 0, "untested": 0}
    for cid, qs in multi_clusters.items():
        outcomes: list[dict[str, Any]] = []
        for q in qs:
            rec = latest_rec_by_q.get(q.id)
            if rec is None:
                outcomes.append(
                    {
                        "question_id": q.id,
                        "text": q.text,
                        "tested": False,
                        "is_mentioned": False,
                        "is_top_ranked": False,
                        "rank_position": None,
                    }
                )
                continue
            ms = self_mentions_by_rec.get(rec.id, [])
            mentioned = any(m.is_mentioned for m in ms)
            ranks = [m.rank_position for m in ms if m.is_mentioned and m.rank_position]
            best_rank = min(ranks) if ranks else None
            is_top = any(m.is_recommended for m in ms) or (best_rank is not None and best_rank <= 3)
            outcomes.append(
                {
                    "question_id": q.id,
                    "text": q.text,
                    "tested": True,
                    "is_mentioned": mentioned,
                    "is_top_ranked": is_top,
                    "rank_position": best_rank,
                }
            )

        summary = evaluate_cluster_stability(outcomes)
        counts[summary["stability_status"]] += 1
        cluster_items.append(
            {
                "cluster_id": cid,
                "primary_question": qs[0].text,
                **summary,
                "variants": outcomes,
            }
        )

    order_rank = {"fluctuating": 0, "absent": 1, "stable": 2, "untested": 3}
    cluster_items.sort(key=lambda x: (order_rank.get(x["stability_status"], 9), x["primary_question"]))
    return {
        "workspace_id": ws.id,
        "total_clusters": len(cluster_items),
        "stable_count": counts["stable"],
        "fluctuating_count": counts["fluctuating"],
        "absent_count": counts["absent"],
        "untested_count": counts["untested"],
        "clusters": cluster_items,
    }
