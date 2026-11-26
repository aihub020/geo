"""核心可见度指标总览、双批次 DiD 对比与体检报告导出 REST API 路由。"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.generators import audit_report_generator
from app.services import metrics_service

router = APIRouter(tags=["指标与体检报告"])


class VisibilityReportRequest(BaseModel):
    report_tier: Literal["fast", "deep"] = "fast"
    run_id: str | None = None
    export_pdf: bool = False


@router.get(
    "/workspaces/{workspace_id}/metrics/overview",
    response_model=ApiResponse[dict[str, Any]],
)
def get_metrics_overview(
    workspace_id: str,
    run_id: str | None = Query(default=None),
    judge_version: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取当前工作区核心可见度指标、竞品对比、信源作战图与 API-C端一致性。"""
    data = metrics_service.get_workspace_metrics_overview(
        db=db,
        workspace_id=workspace_id,
        run_id=run_id,
        judge_version=judge_version,
    )
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/metrics/diff",
    response_model=ApiResponse[dict[str, Any]],
)
def get_metrics_diff(
    workspace_id: str,
    baseline_run_id: str = Query(..., min_length=1),
    retest_run_id: str = Query(..., min_length=1),
    judge_version: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """对比基线与复测批次的对照组 DiD 双重差分，并检测通道指纹漂移。"""
    data = metrics_service.get_workspace_metrics_diff(
        db=db,
        workspace_id=workspace_id,
        baseline_run_id=baseline_run_id,
        retest_run_id=retest_run_id,
        judge_version=judge_version,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/reports/visibility-audit",
    response_model=ApiResponse[dict[str, Any]],
)
def export_visibility_report(
    workspace_id: str,
    payload: VisibilityReportRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """生成并导出《AI 可见度体检报告》（快速版/深度版）。"""
    data = audit_report_generator.generate_visibility_audit_report(
        db=db,
        workspace_id=workspace_id,
        report_tier=payload.report_tier,
        run_id=payload.run_id,
        export_pdf=payload.export_pdf,
    )
    return ApiResponse(data=data)
