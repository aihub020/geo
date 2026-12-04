"""核心可见度指标总览、双批次 DiD 对比与体检报告导出 REST API 路由。"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.generators import audit_report_generator, monthly_report_generator
from app.services import metrics_service, platform_metrics_service

router = APIRouter(tags=["指标与体检报告"])


class VisibilityReportRequest(BaseModel):
    report_tier: Literal["fast", "deep"] = "fast"
    run_id: str | None = None
    export_pdf: bool = False


class MonthlyAssessmentReportRequest(BaseModel):
    baseline_run_id: str | None = None
    retest_run_id: str | None = None
    period_label: str | None = None
    export_pdf: bool = False


@router.get(
    "/workspaces/{workspace_id}/oa-home",
    response_model=ApiResponse[dict[str, Any]],
)
def get_oa_home_summary(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取 OA 工作台首页所需的智能待办、弹性渠道健康度、同行抢单对比与进化权重。"""
    data = metrics_service.get_workspace_oa_home(db=db, workspace_id=workspace_id)
    return ApiResponse(data=data)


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
    """对比基线与复测批次的对照组 DiD 双重差分、指纹漂移、引用命中与同一问题前后原文并排对比。"""
    data = metrics_service.get_workspace_metrics_diff(
        db=db,
        workspace_id=workspace_id,
        baseline_run_id=baseline_run_id,
        retest_run_id=retest_run_id,
        judge_version=judge_version,
    )
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/metrics/platforms",
    response_model=ApiResponse[dict[str, Any]],
)
def get_metrics_platforms(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """按真实实测记录动态聚合各主流 AI 平台推荐表现（含 Wilson 95% 置信区间与高频引用域名 Top3）。"""
    data = platform_metrics_service.get_workspace_platform_performance(db=db, workspace_id=workspace_id)
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/metrics/timeline",
    response_model=ApiResponse[dict[str, Any]],
)
def get_metrics_timeline(
    workspace_id: str,
    question_set_id: str | None = Query(default=None),
    channel_id: str | None = Query(default=None),
    judge_version: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取多轮复测趋势曲线与执行动作时间轴标线叠加数据（T-18）。"""
    data = metrics_service.get_workspace_metrics_timeline(
        db=db,
        workspace_id=workspace_id,
        question_set_id=question_set_id,
        channel_id=channel_id,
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


@router.post(
    "/workspaces/{workspace_id}/reports/monthly-assessment",
    response_model=ApiResponse[dict[str, Any]],
)
def export_monthly_assessment_report(
    workspace_id: str,
    payload: MonthlyAssessmentReportRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """生成并导出《月度考核报告》（含四级效果证据、指纹校验与 AIGC 标识，T-19）。"""
    data = monthly_report_generator.generate_monthly_assessment_report(
        db=db,
        workspace_id=workspace_id,
        baseline_run_id=payload.baseline_run_id,
        retest_run_id=payload.retest_run_id,
        period_label=payload.period_label,
        export_pdf=payload.export_pdf,
    )
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/reports/grab-order",
    response_model=ApiResponse[dict[str, Any]],
)
def get_grab_order_report_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取《接地气版一键抢单诊断报告》（四块实战真相，零假分，全带 AI 原话与可点击链接）。"""
    from app.services import grab_order_report_service

    return ApiResponse(data=grab_order_report_service.build_grab_order_report(db, workspace_id))
