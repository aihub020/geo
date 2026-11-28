"""问题挖掘、同义聚类、商机四象限与不可变考核题库冻结 REST API 路由。"""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.db.models import BuyerRole, QuestionIntent, QuestionQuadrant, QuestionSourceType
from app.services import question_service

router = APIRouter(tags=["问题库与四象限"])


# ==============================================================================
# Pydantic v2 请求 / 响应契约
# ==============================================================================


class QuestionCreate(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    intent: QuestionIntent | None = None
    buyer_role: BuyerRole | None = None
    region: str | None = Field(default=None, max_length=64)
    condition: str | None = Field(default=None, max_length=128)
    is_branded: bool | None = None
    quadrant: QuestionQuadrant | None = None
    source_type: QuestionSourceType | None = None
    cluster_id: str | None = None


class QuestionUpdate(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=1000)
    intent: QuestionIntent | None = None
    buyer_role: BuyerRole | None = None
    region: str | None = Field(default=None, max_length=64)
    condition: str | None = Field(default=None, max_length=128)
    is_branded: bool | None = None
    quadrant: QuestionQuadrant | None = None
    cluster_id: str | None = None


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    text: str
    cluster_id: str | None
    intent: QuestionIntent
    buyer_role: BuyerRole
    region: str | None
    condition: str | None
    is_branded: bool
    quadrant: QuestionQuadrant
    source_type: QuestionSourceType
    opportunity_card_id: str | None
    created_at: datetime
    updated_at: datetime


class QuestionMineRequest(BaseModel):
    include_inquiries: bool = True
    sales_form_texts: list[str] = Field(default_factory=list)
    expand_from_pack: bool = False
    intents: list[QuestionIntent] | None = None
    products: list[str] | None = None
    applications: list[str] | None = None
    region: str | None = Field(default=None, max_length=64)
    condition: str | None = Field(default=None, max_length=128)
    max_expand: int | None = Field(default=None, ge=1, le=500)


class QuestionMineOut(BaseModel):
    created_count: int
    skipped_duplicate_count: int
    masking_stats: dict[str, int]
    items: list[QuestionOut]


class QuestionClusterRequest(BaseModel):
    similarity_threshold: float | None = Field(default=None, gt=0.0, le=1.0)


class ClusterMergeRequest(BaseModel):
    question_ids: list[str] = Field(min_length=2)


class QuadrantOverrideItem(BaseModel):
    question_id: str
    demand_score: float = Field(ge=0.0, le=1.0)
    self_visibility: float = Field(ge=0.0, le=1.0)
    competitor_visibility: float = Field(ge=0.0, le=1.0)
    hhi: float = Field(ge=0.0, le=1.0)
    avg_brands_mentioned: float = Field(ge=0.0, le=50.0)


class ClassifyQuadrantsRequest(BaseModel):
    overrides: list[QuadrantOverrideItem] = Field(default_factory=list)


class QuestionSetItemInput(BaseModel):
    question_id: str
    group: Literal["treatment", "control", "explore"]


class QuestionSetValidateRequest(BaseModel):
    items: list[QuestionSetItemInput] = Field(default_factory=list)


class QuestionSetFreezeRequest(BaseModel):
    version_tag: str = Field(min_length=1, max_length=32)
    items: list[QuestionSetItemInput] = Field(min_length=1)


class QuestionSetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    version_tag: str
    frozen_at: datetime | None
    is_frozen: bool
    items_snapshot: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime


# ==============================================================================
# 问题 CRUD、挖掘、聚类与四象限接口
# ==============================================================================


@router.get(
    "/workspaces/{workspace_id}/questions",
    response_model=ApiResponse[list[QuestionOut]],
)
def list_questions(
    workspace_id: str,
    intent: QuestionIntent | None = Query(default=None),
    quadrant: QuestionQuadrant | None = Query(default=None),
    source_type: QuestionSourceType | None = Query(default=None),
    is_branded: bool | None = Query(default=None),
    search: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[list[QuestionOut]]:
    rows = question_service.list_questions(
        db=db,
        workspace_id=workspace_id,
        intent=intent,
        quadrant=quadrant,
        source_type=source_type,
        is_branded=is_branded,
        search=search,
    )
    return ApiResponse(data=[QuestionOut.model_validate(r) for r in rows])


@router.post(
    "/workspaces/{workspace_id}/questions",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[QuestionOut],
)
def create_question(
    workspace_id: str,
    payload: QuestionCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[QuestionOut]:
    q = question_service.create_question(db, workspace_id, payload.model_dump())
    return ApiResponse(data=QuestionOut.model_validate(q))


@router.patch(
    "/workspaces/{workspace_id}/questions/{question_id}",
    response_model=ApiResponse[QuestionOut],
)
def update_question(
    workspace_id: str,
    question_id: str,
    payload: QuestionUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[QuestionOut]:
    q = question_service.update_question(
        db, workspace_id, question_id, payload.model_dump(exclude_unset=True)
    )
    return ApiResponse(data=QuestionOut.model_validate(q))


@router.delete(
    "/workspaces/{workspace_id}/questions/{question_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_question(
    workspace_id: str,
    question_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    question_service.delete_question(db, workspace_id, question_id)
    return ApiResponse(data={"deleted_id": question_id})


@router.post(
    "/workspaces/{workspace_id}/questions/mine",
    response_model=ApiResponse[QuestionMineOut],
)
def mine_questions(
    workspace_id: str,
    payload: QuestionMineRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[QuestionMineOut]:
    result = question_service.mine_questions(db, workspace_id, payload.model_dump())
    return ApiResponse(
        data=QuestionMineOut(
            created_count=result["created_count"],
            skipped_duplicate_count=result["skipped_duplicate_count"],
            masking_stats=result["masking_stats"],
            items=[QuestionOut.model_validate(item) for item in result["items"]],
        )
    )


@router.post(
    "/workspaces/{workspace_id}/questions/cluster",
    response_model=ApiResponse[dict[str, Any]],
)
def cluster_questions(
    workspace_id: str,
    payload: QuestionClusterRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    result = question_service.cluster_questions(
        db, workspace_id, similarity_threshold=payload.similarity_threshold
    )
    return ApiResponse(data=result)


@router.post(
    "/workspaces/{workspace_id}/questions/clusters/merge",
    response_model=ApiResponse[dict[str, Any]],
)
def merge_question_cluster(
    workspace_id: str,
    payload: ClusterMergeRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    result = question_service.merge_question_cluster(db, workspace_id, payload.question_ids)
    return ApiResponse(data=result)


@router.post(
    "/workspaces/{workspace_id}/questions/classify-quadrants",
    response_model=ApiResponse[dict[str, Any]],
)
def classify_quadrants(
    workspace_id: str,
    payload: ClassifyQuadrantsRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    result = question_service.classify_workspace_quadrants(
        db,
        workspace_id,
        overrides=[item.model_dump() for item in payload.overrides],
    )
    return ApiResponse(data=result)


# ==============================================================================
# 不可变考核题库校验与冻结接口
# ==============================================================================


@router.get(
    "/workspaces/{workspace_id}/question-sets",
    response_model=ApiResponse[list[QuestionSetOut]],
)
def list_question_sets(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[QuestionSetOut]]:
    rows = question_service.list_question_sets(db, workspace_id)
    return ApiResponse(data=[QuestionSetOut.model_validate(r) for r in rows])


@router.post(
    "/workspaces/{workspace_id}/question-sets/validate",
    response_model=ApiResponse[dict[str, Any]],
)
def validate_question_set(
    workspace_id: str,
    payload: QuestionSetValidateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    result = question_service.validate_question_set_items(
        db, workspace_id, [item.model_dump() for item in payload.items]
    )
    return ApiResponse(data=result)


@router.post(
    "/workspaces/{workspace_id}/question-sets/freeze",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[QuestionSetOut],
)
def freeze_question_set(
    workspace_id: str,
    payload: QuestionSetFreezeRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[QuestionSetOut]:
    qs = question_service.freeze_question_set(
        db,
        workspace_id,
        version_tag=payload.version_tag,
        raw_items=[item.model_dump() for item in payload.items],
    )
    return ApiResponse(data=QuestionSetOut.model_validate(qs))


@router.delete(
    "/workspaces/{workspace_id}/question-sets/{question_set_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_question_set(
    workspace_id: str,
    question_set_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    question_service.delete_question_set(db, workspace_id, question_set_id)
    return ApiResponse(data={"deleted_id": question_set_id})


@router.get(
    "/workspaces/{workspace_id}/questions/intent-funnel",
    response_model=ApiResponse[dict[str, Any]],
)
def get_question_intent_funnel(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """按「采购意向三级漏斗」自动对当前工作区全部问题分级排序（一级黄金/二级白银/三级废词）。"""
    from app.metrics.quadrant import score_purchase_intent_funnel

    questions = question_service.list_questions(db, workspace_id)
    scored_items: list[dict[str, Any]] = []
    counts = {"tier1_gold": 0, "tier2_silver": 0, "tier3_waste": 0}
    for q in questions:
        funnel = score_purchase_intent_funnel(q.text)
        tier = funnel["tier"]
        counts[tier] = counts.get(tier, 0) + 1
        scored_items.append(
            {
                "question_id": q.id,
                "text": q.text,
                "quadrant": q.quadrant.value,
                "is_branded": q.is_branded,
                **funnel,
            }
        )
    scored_items.sort(key=lambda x: (-float(x["intent_score"]), x["text"]))
    return ApiResponse(
        data={
            "workspace_id": workspace_id,
            "total": len(scored_items),
            "summary": counts,
            "items": scored_items,
        }
    )
