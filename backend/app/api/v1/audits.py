"""全网 6 维体检、询盘自动脱敏导入与内部获客流程诊断 REST API 路由。"""

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle, resolve_project_path
from app.core.errors import ApiResponse, AppError, ErrorCode
from app.db import get_db
from app.db.models import AuditDimension
from app.services import audit_service, deep_audit_service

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


@router.post(
    "/workspaces/{workspace_id}/audits/run-all",
    response_model=ApiResponse[dict[str, Any]],
)
def run_all_audits_endpoint(
    workspace_id: str,
    website_url: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """一键运行全网全部 6 维体检（官网、SEO、B2B、百科、工商、自媒体、流程）。"""
    data = audit_service.run_all_dimensions_audit(db, workspace_id, website_url=website_url)
    return ApiResponse(data=data)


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


@router.post(
    "/workspaces/{workspace_id}/audits/auto-probe",
    response_model=ApiResponse[dict[str, Any]],
)
def auto_probe_presence_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """通过本地 SearXNG 一键自动完成 SEO / B2B / 百科 / 工商 / 自媒体 5 维体检并入库。"""
    return ApiResponse(data=audit_service.run_auto_presence_probe(db, workspace_id))


class WhiteboxGeoAuditRequest(BaseModel):
    target_url: str = Field(min_length=3, max_length=1024)


@router.post(
    "/workspaces/{workspace_id}/audits/whitebox-geo",
    response_model=ApiResponse[dict[str, Any]],
)
def run_whitebox_geo_audit_endpoint(
    workspace_id: str,
    body: WhiteboxGeoAuditRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """GEO 白盒可读性体检打分仪（零大模型费用，100% 确定性规则，5 项硬指标明细扣分）。"""
    from app.db.models import PresenceAudit
    from app.providers.crawl.website_auditor import run_geo_whitebox_audit
    from app.services import workspace_service

    ws = workspace_service.get_workspace(db, workspace_id)
    result = run_geo_whitebox_audit(body.target_url)
    # 持久化一份记录到 presence_audits 留痕
    issues = [
        {
            "code": f"GEO_WB_{m['key'].upper()}",
            "dimension": "website",
            "severity": "high" if m["status"] == "fail" else "medium",
            "title": m["name"],
            "deduction": m["deduction"],
            "evidence": m["detail"],
            "affected_urls": [m["evidence_url"]],
        }
        for m in result["metrics"]
        if m["status"] != "pass"
    ]
    rec = PresenceAudit(
        workspace_id=ws.id,
        dimension=AuditDimension.WEBSITE,
        target_url=result["target_url"],
        issues_json=issues,
        consistency_json={"whitebox_geo": result},
        score=float(result["total_score"]),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    result["audit_id"] = rec.id
    return ApiResponse(data=result)


class ExtractPageRequest(BaseModel):
    url: str = Field(min_length=4, max_length=1024)


@router.post(
    "/workspaces/{workspace_id}/audits/extract-page",
    response_model=ApiResponse[dict[str, Any]],
)
def extract_competitor_page_endpoint(
    workspace_id: str,
    payload: ExtractPageRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """使用 Crawl4AI 一键剥离竞品霸榜网页正文、标题大纲与定量参数亮点。"""
    return ApiResponse(
        data=audit_service.extract_competitor_page_brief(db, workspace_id, payload.url)
    )


class OneClickDeepAuditRequest(BaseModel):
    company_name: str = Field(min_length=1, max_length=128)
    website_url: str = Field(min_length=3, max_length=512)
    industry_pack: str = Field(default="general_b2b", max_length=64)
    competitors: list[str] | None = None
    enterprise_profile: dict[str, Any] | None = None
    ai_mode: Literal["mock", "live"] = "mock"
    confirm_live_cost: bool = False
    workspace_id: str | None = None
    channel_key: str = Field(default="dashscope_qwen_search", max_length=64)
    repeats: int = Field(default=1, ge=1, le=10)


@router.post(
    "/deep-audit/run",
    response_model=ApiResponse[dict[str, Any]],
)
def run_one_click_deep_audit_endpoint(
    payload: OneClickDeepAuditRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """⚡ 一键企业 GEO 战略深度体检：企业底牌 + 多模型接力实测 + 自动扒抢单同行 + 免费高权信源作战图 + 高利润蓝海赛道。"""
    return ApiResponse(
        data=deep_audit_service.run_one_click_deep_audit(
            db,
            company_name=payload.company_name,
            website_url=payload.website_url,
            industry_pack=payload.industry_pack,
            competitors=payload.competitors,
            enterprise_profile=payload.enterprise_profile,
            ai_mode=payload.ai_mode,
            confirm_live_cost=payload.confirm_live_cost,
            workspace_id=payload.workspace_id,
            channel_key=payload.channel_key,
            repeats=payload.repeats,
        )
    )


@router.get("/deep-audit/report/{filename}", response_class=HTMLResponse)
def view_deep_audit_report(filename: str) -> HTMLResponse:
    """在浏览器中直接预览已生成的《企业 GEO 战略深度体检总报告》HTML 页面。"""
    safe_name = filename.replace("/", "").replace("\\", "").strip()
    if not (safe_name.startswith("deep_audit_") or safe_name.startswith("geo_strategic_audit_")) or not safe_name.endswith(".html"):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="无效的体检报告文件名",
            http_status=400,
        )
    exports_root = resolve_project_path(get_config_bundle().settings.paths.exports_dir)
    target = exports_root / safe_name
    if not target.exists():
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"未找到体检报告文件 '{safe_name}'",
            http_status=404,
        )
    return HTMLResponse(content=target.read_text(encoding="utf-8"))
