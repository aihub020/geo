"""判定器执行（实体/幻觉/URL 归因）与幻觉排雷清单 REST API 路由。"""

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.services import judge_service, platform_metrics_service

router = APIRouter(tags=["判定器与幻觉排雷"])


class JudgeRunRequest(BaseModel):
    judge_version: str | None = None


@router.post(
    "/runs/{run_id}/judge",
    response_model=ApiResponse[dict[str, Any]],
)
def judge_run(
    run_id: str,
    payload: JudgeRunRequest | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """对指定采集批次执行实体提及、幻觉排雷与 URL 归因判定，并校验三率防倒挂。"""
    version_override = payload.judge_version if payload else None
    data = judge_service.judge_monitoring_run(
        db=db,
        run_id=run_id,
        judge_version_override=version_override,
    )
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/hallucinations",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_hallucinations(
    workspace_id: str,
    run_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """获取当前工作区 AI 幻觉冲突、负面立场与疑似误导信源 URL 清单。"""
    items = judge_service.list_workspace_hallucinations(
        db=db, workspace_id=workspace_id, run_id=run_id
    )
    return ApiResponse(data=items)


class ConfirmDiscoveredCompetitorsRequest(BaseModel):
    names: list[str]


@router.get(
    "/workspaces/{workspace_id}/discovered-competitors",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_discovered_competitors(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """提取 AI 真实回答中被高频推荐但尚未追踪的同行名单，供确认入库。"""
    return ApiResponse(
        data=platform_metrics_service.list_workspace_discovered_competitors(db, workspace_id)
    )


@router.post(
    "/workspaces/{workspace_id}/discovered-competitors/confirm",
    response_model=ApiResponse[dict[str, Any]],
)
def confirm_discovered_competitors(
    workspace_id: str,
    payload: ConfirmDiscoveredCompetitorsRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """一键将确认的未追踪同行加入工作区竞品实体库。"""
    return ApiResponse(
        data=platform_metrics_service.confirm_discovered_competitors(db, workspace_id, payload.names)
    )


class GoldenFeedbackRequest(BaseModel):
    answer_record_id: str | None = None
    entity_name: str
    answer_excerpt: str
    expected_mentioned: bool = True
    expected_recommended: bool = False
    expected_rank: int | None = None
    expected_stance: str = "neutral"
    correction_note: str = ""


@router.post(
    "/workspaces/{workspace_id}/judges/golden-feedback",
    response_model=ApiResponse[dict[str, Any]],
)
def submit_golden_feedback(
    workspace_id: str,
    payload: GoldenFeedbackRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """一键将人工纠偏后的误判样本沉淀至工业术语金标回归飞轮。"""
    return ApiResponse(
        data=judge_service.append_golden_feedback_sample(
            db=db,
            workspace_id=workspace_id,
            payload=payload.model_dump(),
        )
    )
