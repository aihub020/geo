"""通道管理、月度预算监控、MDE 预估与 AI 批量实测采集 REST API 路由。"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.db.models import MonitoringRunType
from app.services import run_service

router = APIRouter(tags=["实测采集与预算闸门"])


class RunEstimateRequest(BaseModel):
    question_set_id: str = Field(min_length=1)
    channel_key: str = Field(min_length=1)
    repeats: int | None = Field(default=None, ge=1, le=100)
    baseline_rate: float = Field(default=0.20, gt=0.0, lt=1.0)


class RunCreateRequest(BaseModel):
    question_set_id: str = Field(min_length=1)
    channel_key: str = Field(min_length=1)
    run_type: MonitoringRunType = MonitoringRunType.BASELINE
    repeats: int | None = Field(default=None, ge=1, le=100)
    baseline_rate: float = Field(default=0.20, gt=0.0, lt=1.0)
    execution_mode: Literal["mock", "live"] = "mock"
    confirm_live_cost: bool = False
    simulate_outage: bool = False


@router.get("/channels", response_model=ApiResponse[list[dict[str, Any]]])
def list_channels(db: Session = Depends(get_db)) -> ApiResponse[list[dict[str, Any]]]:
    """同步并列出所有 AI 采集通道、指纹与密钥就绪状态。"""
    data = run_service.sync_channels_from_config(db)
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/budget-summary",
    response_model=ApiResponse[dict[str, Any]],
)
def get_budget_summary(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """查询客户工作区本月预算额度、已花费用与剩余余额。"""
    return ApiResponse(data=run_service.get_budget_summary(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/runs/estimate",
    response_model=ApiResponse[dict[str, Any]],
)
def estimate_run(
    workspace_id: str,
    payload: RunEstimateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """发起批量采集前计算预估费用、预算校验与 MDE 最小可检测变化。"""
    data = run_service.estimate_run(
        db=db,
        workspace_id=workspace_id,
        question_set_id=payload.question_set_id,
        channel_key=payload.channel_key,
        repeats=payload.repeats,
        baseline_rate=payload.baseline_rate,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/runs",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def create_run(
    workspace_id: str,
    payload: RunCreateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """执行 AI 批量实测（默认 mock 离线演练，live 需二次确认），入库不可变回答与引用。"""
    run = run_service.create_and_execute_run(db, workspace_id, payload.model_dump())
    return ApiResponse(
        data={
            "id": run.id,
            "workspace_id": run.workspace_id,
            "question_set_id": run.question_set_id,
            "run_type": run.run_type.value,
            "channel_id": run.channel_id,
            "repeats": run.repeats,
            "status": run.status.value,
            "estimated_cost_cny": float(run.estimated_cost_cny),
            "actual_cost_cny": float(run.actual_cost_cny),
            "mde_snapshot": run.mde_snapshot,
            "health_metrics": run.health_metrics,
            "channel_fingerprint": run.channel_fingerprint,
            "created_at": run.created_at,
        }
    )


@router.get(
    "/workspaces/{workspace_id}/runs",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_runs(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """查询工作区历史采集批次列表。"""
    return ApiResponse(data=run_service.list_runs(db, workspace_id))


@router.get(
    "/workspaces/{workspace_id}/runs/{run_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def get_run_detail(
    workspace_id: str,
    run_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取单次批次的原始回答存证与真实引用 URL 明细。"""
    return ApiResponse(data=run_service.get_run_detail(db, workspace_id, run_id))
