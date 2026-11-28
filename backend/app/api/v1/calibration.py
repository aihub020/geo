"""C 端半自动校准任务表、插件/手动统一上报与截图预览 REST API 路由。"""

from typing import Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.services import calibration_service

router = APIRouter(tags=["C 端校准与插件上报"])


class CalibrationRunCreateRequest(BaseModel):
    question_set_id: str = Field(min_length=1)
    platform: str = Field(min_length=1, max_length=64)
    questions_count: int | None = Field(default=None, ge=1, le=100)


class CalibrationCitationInput(BaseModel):
    title: str = ""
    url: str = Field(min_length=1)


class CalibrationCaptureRequest(BaseModel):
    workspace_id: str = Field(min_length=1)
    run_id: str = Field(min_length=1)
    question_id: str = Field(min_length=1)
    platform: str = Field(min_length=1, max_length=64)
    captured_at: str | None = None
    page_url: str | None = None
    answer_text: str = Field(min_length=1)
    citations: list[CalibrationCitationInput] = Field(default_factory=list)
    followup_questions: list[str] = Field(default_factory=list)
    screenshot_base64: str | None = None


@router.get(
    "/workspaces/{workspace_id}/calibration/runs",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_calibration_runs(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """列出当前工作区全部 C 端 10 题校准任务批次。"""
    return ApiResponse(data=calibration_service.list_calibration_runs(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/calibration/runs",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def create_calibration_run(
    workspace_id: str,
    payload: CalibrationRunCreateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """从冻结题库均衡抽取 10 题生成 C 端校准任务表。"""
    run = calibration_service.create_calibration_run(
        db=db,
        workspace_id=workspace_id,
        question_set_id=payload.question_set_id,
        platform=payload.platform,
        questions_count=payload.questions_count,
    )
    hm = run.health_metrics or {}
    return ApiResponse(
        data={
            "id": run.id,
            "workspace_id": run.workspace_id,
            "question_set_id": run.question_set_id,
            "platform": hm.get("platform"),
            "channel_name": hm.get("channel_name"),
            "status": run.status.value,
            "target_count": hm.get("target_count", 0),
            "captured_count": hm.get("captured_count", 0),
            "created_at": run.created_at,
        }
    )


@router.get(
    "/workspaces/{workspace_id}/calibration/runs/{run_id}/board",
    response_model=ApiResponse[dict[str, Any]],
)
def get_calibration_board(
    workspace_id: str,
    run_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取 C 端校准任务逐题打卡清单与进度。"""
    return ApiResponse(
        data=calibration_service.get_calibration_task_board(db, workspace_id, run_id)
    )


@router.post(
    "/calibration/capture",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def capture_calibration(
    payload: CalibrationCaptureRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """C 端浏览器插件与网页手动粘贴/截图统一上报接口（SPEC.md 5.5 契约）。"""
    data = calibration_service.capture_calibration_answer(db, payload.model_dump())
    return ApiResponse(data=data)


class QuickCalibrationCaptureRequest(BaseModel):
    workspace_id: str = Field(min_length=1)
    platform: str = Field(default="deepseek_web", max_length=64)
    question_text: str = Field(default="网页真机实测提问", max_length=500)
    captured_at: str | None = None
    page_url: str | None = None
    answer_text: str = Field(min_length=1)
    citations: list[CalibrationCitationInput] = Field(default_factory=list)
    followup_questions: list[str] = Field(default_factory=list)
    screenshot_base64: str | None = None


@router.post(
    "/calibration/quick-capture",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def quick_capture_calibration(
    payload: QuickCalibrationCaptureRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """v4.1 插件免填 ID 一键真机采集上报接口（自动建题、建批次、存证与自动判定）。"""
    data = calibration_service.quick_capture_calibration_answer(db, payload.model_dump())
    return ApiResponse(data=data)


class SocialB2bPageCaptureRequest(BaseModel):
    workspace_id: str = Field(min_length=1)
    platform: str = Field(default="web_page", max_length=64)
    purpose: str = Field(default="self_evidence", pattern="^(self_evidence|competitor_target|buyer_pain_points)$")
    page_url: str = Field(min_length=1, max_length=1024)
    title: str = Field(default="", max_length=300)
    author: str = Field(default="", max_length=128)
    body_text: str = Field(default="")
    pain_points: list[str] = Field(default_factory=list)


@router.post(
    "/calibration/page-capture",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def capture_social_b2b_page_endpoint(
    payload: SocialB2bPageCaptureRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """浏览器真机采集助手：自媒体/B2B 页面一键吸取（我方阵地证据 / 同行爆款靶子 / 评论痛点词）。"""
    data = calibration_service.capture_social_b2b_page(db, payload.model_dump())
    return ApiResponse(data=data)


@router.get("/workspaces/{workspace_id}/calibration/screenshots/{filename}")
def get_calibration_screenshot(workspace_id: str, filename: str) -> FileResponse:
    """安全读取归属当前工作区的 C 端校准截图。"""
    file_path = calibration_service.resolve_screenshot_file(workspace_id, filename)
    return FileResponse(path=file_path)
