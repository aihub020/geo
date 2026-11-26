"""全网 6 维体检、询盘自动脱敏导入与内部获客流程诊断 REST API 路由。"""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.db.models import AuditDimension
from app.services import audit_service

router = APIRouter(tags=["全网体检与流程诊断"])


# ==============================================================================
# Pydantic v2 请求 / 响应契约
# ==============================================================================


class AuditRunRequest(BaseModel):
    dimension: AuditDimension
    target_url: str | None = Field(default=None, max_length=512)
    metrics: dict[str, Any] = Field(default_factory=dict)


class AuditRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    dimension: AuditDimension
    target_url: str | None
    issues_json: list[dict[str, Any]]
    consistency_json: dict[str, Any]
    score: float | None
    created_at: datetime
    updated_at: datetime


class DimensionSummaryOut(BaseModel):
    dimension: str
    dimension_label: str
    latest_score: float | None
    issue_count: int
    target_url: str | None
    audited_at: str | None


class AuditOverviewOut(BaseModel):
    overall_score: float | None
    dimension_summary: list[DimensionSummaryOut]
    audits: list[AuditRecordOut]


class InquiryRowInput(BaseModel):
    channel: str = Field(default="官网表单", max_length=64)
    occurred_at: str | None = None
    text: str = Field(min_length=1)
    contact_name: str | None = None
    company_name: str | None = None
    phone: str | None = None
    email: str | None = None
    first_response_mins: int | None = Field(default=None, ge=0)
    followup_count: int = Field(default=0, ge=0)
    is_converted: bool = False
    source_ai: str | None = Field(default=None, max_length=64)


class InquiryBatchImportRequest(BaseModel):
    rows: list[InquiryRowInput] = Field(min_length=1)


class InquiryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    channel: str
    occurred_at: datetime
    masked_text: str
    extracted_questions: list[str]
    first_response_mins: int | None
    followup_count: int
    is_converted: bool
    source_ai: str | None
    created_at: datetime


class InquiryImportOut(BaseModel):
    imported_count: int
    masking_stats: dict[str, int]
    items: list[InquiryOut]


class ProcessDiagnosisOut(BaseModel):
    workspace_id: str
    total_inquiries: int
    channel_distribution: dict[str, int]
    avg_first_response_mins: float | None
    median_first_response_mins: float | None
    sla_target_mins: int
    sla_breach_count: int
    sla_breach_rate: float
    avg_followup_count: float
    converted_count: int
    conversion_rate: float
    ai_source_count: int
    ai_source_rate: float
    ai_source_breakdown: dict[str, int]
    top_extracted_questions: list[str]
    recommendations: list[str]


class ExportChecklistRequest(BaseModel):
    format: Literal["html", "markdown"] = "html"


class ExportChecklistOut(BaseModel):
    workspace_id: str
    workspace_name: str
    format: Literal["html", "markdown"]
    filename: str
    output_path: str
    issue_count: int
    content: str


# ==============================================================================
# 1. 全网 6 维与流程体检接口
# ==============================================================================


@router.post(
    "/workspaces/{workspace_id}/audits/run",
    response_model=ApiResponse[AuditRecordOut],
    status_code=status.HTTP_201_CREATED,
)
def run_audit_endpoint(
    workspace_id: str,
    body: AuditRunRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[AuditRecordOut]:
    """运行指定维度的全网体检或内部流程诊断。"""
    record = audit_service.run_audit(db, workspace_id, body.model_dump())
    return ApiResponse(data=AuditRecordOut.model_validate(record))


@router.get(
    "/workspaces/{workspace_id}/audits",
    response_model=ApiResponse[AuditOverviewOut],
)
def list_audits_endpoint(
    workspace_id: str,
    dimension: AuditDimension | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[AuditOverviewOut]:
    """查询指定工作区的各维度最新评分汇总与体检历史。"""
    result = audit_service.list_audits(db, workspace_id, dimension=dimension)
    return ApiResponse(
        data=AuditOverviewOut(
            overall_score=result["overall_score"],
            dimension_summary=[DimensionSummaryOut.model_validate(d) for d in result["dimension_summary"]],
            audits=[AuditRecordOut.model_validate(a) for a in result["audits"]],
        )
    )


@router.post(
    "/workspaces/{workspace_id}/audits/export-checklist",
    response_model=ApiResponse[ExportChecklistOut],
)
def export_audit_checklist_endpoint(
    workspace_id: str,
    body: ExportChecklistRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[ExportChecklistOut]:
    """导出《网络营销体检与获客流程诊断清单》。"""
    result = audit_service.export_audit_checklist(db, workspace_id, export_format=body.format)
    return ApiResponse(data=ExportChecklistOut.model_validate(result))


# ==============================================================================
# 2. 询盘强制脱敏导入与流程统计接口
# ==============================================================================


@router.get("/inquiries/template-csv")
def download_inquiry_template_csv() -> Response:
    """下载 UTF-8-BOM 编码的标准询盘 CSV 模板（Excel 直接打开无乱码）。"""
    csv_bytes = audit_service.generate_inquiry_template_csv()
    return Response(
        content=csv_bytes,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="inquiry_template.csv"'},
    )


@router.post(
    "/workspaces/{workspace_id}/inquiries/import",
    response_model=ApiResponse[InquiryImportOut],
    status_code=status.HTTP_201_CREATED,
)
def import_inquiries_endpoint(
    workspace_id: str,
    body: InquiryBatchImportRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[InquiryImportOut]:
    """JSON 批量导入询盘（入库前自动执行强制 PII 脱敏）。"""
    result = audit_service.import_inquiries_batch(
        db, workspace_id, [row.model_dump() for row in body.rows]
    )
    return ApiResponse(
        data=InquiryImportOut(
            imported_count=result["imported_count"],
            masking_stats=result["masking_stats"],
            items=[InquiryOut.model_validate(item) for item in result["items"]],
        )
    )


@router.post(
    "/workspaces/{workspace_id}/inquiries/import-csv",
    response_model=ApiResponse[InquiryImportOut],
    status_code=status.HTTP_201_CREATED,
)
async def import_inquiries_csv_endpoint(
    workspace_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ApiResponse[InquiryImportOut]:
    """CSV 文件上传导入询盘（自动兼容 UTF-8/GBK 并强制脱敏入库）。"""
    raw_bytes = await file.read()
    result = audit_service.import_inquiries_csv(db, workspace_id, raw_bytes)
    return ApiResponse(
        data=InquiryImportOut(
            imported_count=result["imported_count"],
            masking_stats=result["masking_stats"],
            items=[InquiryOut.model_validate(item) for item in result["items"]],
        )
    )


@router.get(
    "/workspaces/{workspace_id}/inquiries",
    response_model=ApiResponse[list[InquiryOut]],
)
def list_inquiries_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[InquiryOut]]:
    """查询指定工作区已脱敏的询盘记录。"""
    items = audit_service.list_inquiries(db, workspace_id)
    return ApiResponse(data=[InquiryOut.model_validate(item) for item in items])


@router.get(
    "/workspaces/{workspace_id}/process-diagnosis",
    response_model=ApiResponse[ProcessDiagnosisOut],
)
def get_process_diagnosis_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[ProcessDiagnosisOut]:
    """获取基于脱敏询盘计算的响应时效、AI 渠道占比与流程诊断报告。"""
    result = audit_service.get_process_diagnosis(db, workspace_id)
    return ApiResponse(data=ProcessDiagnosisOut.model_validate(result))
