"""通道管理、月度预算监控、MDE 预估与 AI 批量实测采集 REST API 路由（正式 API 零 Mock）。"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.db.models import MonitoringRunType
from app.services import run_async_service, run_service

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
    confirm_live_cost: bool = False


class AutoLiveRunRequest(BaseModel):
    run_type: Literal["baseline", "retest"] = "baseline"
    channel_key: str = "dashscope_qwen_search"
    channel_keys: list[str] | None = None
    question_set_id: str | None = None
    repeats: int = Field(default=1, ge=1, le=5)
    confirm_live_cost: bool = False
    async_mode: bool = True


@router.get("/channels", response_model=ApiResponse[list[dict[str, Any]]])
def list_channels(db: Session = Depends(get_db)) -> ApiResponse[list[dict[str, Any]]]:
    """同步并清理重名通道，明确区分 API联网实测 与 插件C端真机校准。"""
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
    """执行真实在线 AI 批量实测（必须 confirm_live_cost=true），逐题入库不可变回答与引用。"""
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
    "/workspaces/{workspace_id}/runs/tasks/{task_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def get_run_task_status(
    workspace_id: str,
    task_id: str,
) -> ApiResponse[dict[str, Any]]:
    """轮询后台异步批量实测任务的真实进度与结果。"""
    return ApiResponse(data=run_async_service.get_run_task_status(workspace_id, task_id))


@router.get(
    "/workspaces/{workspace_id}/runs/{run_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def get_run_detail(
    workspace_id: str,
    run_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取单次批次的原始回答存证与真实引用 URL 归因明细。"""
    return ApiResponse(data=run_service.get_run_detail(db, workspace_id, run_id))


@router.post(
    "/workspaces/{workspace_id}/runs/auto-live-test",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def auto_live_test_run(
    workspace_id: str,
    payload: AutoLiveRunRequest | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """全自动真实在线 AI 单/多通道一键批量实测与判定（默认后台异步逐题落库并支持进度轮询）。"""
    req = payload or AutoLiveRunRequest(confirm_live_cost=True)
    target_channels = [
        ck.strip()
        for ck in (req.channel_keys if req.channel_keys else [req.channel_key or "dashscope_qwen_search"])
        if ck and ck.strip()
    ]
    if not target_channels:
        target_channels = ["dashscope_qwen_search"]

    if req.async_mode:
        task = run_async_service.start_auto_live_test_task(
            db,
            workspace_id,
            run_type=req.run_type,
            channel_keys=target_channels,
            confirm_live_cost=req.confirm_live_cost if payload is not None else True,
            question_set_id=req.question_set_id,
            repeats=req.repeats,
        )
        return ApiResponse(data=task)

    results: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    total_cost = 0.0
    for ck in target_channels:
        try:
            one = run_async_service.execute_single_channel_live_run(
                db,
                workspace_id,
                run_type=req.run_type,
                channel_key=ck,
                confirm_live_cost=req.confirm_live_cost if payload is not None else True,
                question_set_id=req.question_set_id,
                repeats=req.repeats,
            )
            results.append(one)
            total_cost += float((one.get("run") or {}).get("actual_cost_cny") or 0.0)
        except Exception as exc:  # noqa: BLE001
            errors.append({"channel_key": ck, "error": str(exc)})

    first = results[0] if results else {"run": None, "judge": None}
    return ApiResponse(
        data={
            **first,
            "multi_channel": len(target_channels) > 1,
            "completed_channels": len(results),
            "failed_channels": len(errors),
            "total_actual_cost_cny": round(total_cost, 4),
            "results": results,
            "errors": errors,
        }
    )
