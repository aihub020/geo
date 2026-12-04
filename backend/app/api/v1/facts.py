"""资料上传、解析与事实卡核验签收 REST API 路由。"""

from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.db.models import FactCard, FactCardStatus, ParseStatus, SourceDocument
from app.services import fact_service

router = APIRouter(tags=["资料解析与事实卡核验"])


# ==============================================================================
# Pydantic v2 请求 / 响应契约
# ==============================================================================


class SourceDocumentOut(BaseModel):
    id: str
    workspace_id: str
    filename: str
    storage_path: str
    sha256: str
    parser_used: str | None
    parse_status: ParseStatus
    page_count: int | None
    error_msg: str | None
    fact_count: int = 0
    chunk_count: int = 0
    created_at: datetime
    updated_at: datetime


class DocumentUploadOut(BaseModel):
    deduplicated: bool
    document: SourceDocumentOut


class DocumentParseRequest(BaseModel):
    workspace_id: str = Field(min_length=1)
    run_async: bool = False


class DocumentParseOut(BaseModel):
    document: SourceDocumentOut
    extracted_count: int
    queued: bool
    task_id: str | None = None


class FactCardCreate(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    subject: str = Field(min_length=1, max_length=128)
    attribute: str = Field(min_length=1, max_length=128)
    raw_value: str = Field(min_length=1)
    unit: str | None = Field(default=None, max_length=32)
    source_doc_id: str | None = Field(default=None)
    source_page: int | None = Field(default=None, ge=1)
    source_excerpt: str | None = None
    expires_at: date | None = None
    status: FactCardStatus | None = None


class FactCardUpdate(BaseModel):
    category: str | None = Field(default=None, min_length=1, max_length=64)
    subject: str | None = Field(default=None, min_length=1, max_length=128)
    attribute: str | None = Field(default=None, min_length=1, max_length=128)
    raw_value: str | None = Field(default=None, min_length=1)
    unit: str | None = Field(default=None, max_length=32)
    source_page: int | None = Field(default=None, ge=1)
    source_excerpt: str | None = None
    expires_at: date | None = None
    status: FactCardStatus | None = None
    signed_by: str | None = Field(default=None, max_length=64)


class FactCardOut(BaseModel):
    id: str
    workspace_id: str
    category: str
    subject: str
    attribute: str
    raw_value: str
    unit: str | None
    normalized_value: float | None
    normalized_unit: str | None
    source_doc_id: str
    source_filename: str
    source_page: int | None
    source_excerpt: str | None
    status: FactCardStatus
    expires_at: date | None
    version: int
    signed_by: str | None
    signed_at: datetime | None
    days_until_expiry: int | None = None
    is_expired: bool = False
    is_expiring_soon: bool = False
    created_at: datetime
    updated_at: datetime


class ExpiryAlertOut(BaseModel):
    workspace_id: str
    warn_days: int
    auto_expired_count: int
    expired_count: int
    expiring_soon_count: int
    items: list[FactCardOut]


class ExportSignoffRequest(BaseModel):
    format: Literal["html", "markdown"] = "html"


class ExportSignoffOut(BaseModel):
    workspace_id: str
    workspace_name: str
    format: Literal["html", "markdown"]
    filename: str
    output_path: str
    fact_count: int
    content: str


def _to_doc_out(doc: SourceDocument, fact_count: int = 0, chunk_count: int = 0) -> SourceDocumentOut:
    return SourceDocumentOut(
        id=doc.id,
        workspace_id=doc.workspace_id,
        filename=doc.filename,
        storage_path=doc.storage_path,
        sha256=doc.sha256,
        parser_used=doc.parser_used,
        parse_status=doc.parse_status,
        page_count=doc.page_count,
        error_msg=doc.error_msg,
        fact_count=fact_count,
        chunk_count=chunk_count,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _to_fact_out(item: dict[str, object]) -> FactCardOut:
    fact: FactCard = item["fact"]  # type: ignore[assignment]
    return FactCardOut(
        id=fact.id,
        workspace_id=fact.workspace_id,
        category=fact.category,
        subject=fact.subject,
        attribute=fact.attribute,
        raw_value=fact.raw_value,
        unit=fact.unit,
        normalized_value=fact.normalized_value,
        normalized_unit=fact.normalized_unit,
        source_doc_id=fact.source_doc_id,
        source_filename=str(item["source_filename"]),
        source_page=fact.source_page,
        source_excerpt=fact.source_excerpt,
        status=fact.status,
        expires_at=fact.expires_at,
        version=fact.version,
        signed_by=fact.signed_by,
        signed_at=fact.signed_at,
        days_until_expiry=item["days_until_expiry"],  # type: ignore[arg-type]
        is_expired=bool(item["is_expired"]),
        is_expiring_soon=bool(item["is_expiring_soon"]),
        created_at=fact.created_at,
        updated_at=fact.updated_at,
    )


# ==============================================================================
# 1. 资料上传与解析接口
# ==============================================================================


@router.post(
    "/workspaces/{workspace_id}/documents/upload",
    response_model=ApiResponse[DocumentUploadOut],
    status_code=status.HTTP_201_CREATED,
)
async def upload_document_endpoint(
    workspace_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> ApiResponse[DocumentUploadOut]:
    """上传客户画册/检测报告（同工作区 sha256 自动去重）。"""
    raw_bytes = await file.read()
    doc, deduplicated = fact_service.upload_document(
        db=db,
        workspace_id=workspace_id,
        filename=file.filename or "uploaded_file",
        content=raw_bytes,
    )
    return ApiResponse(
        data=DocumentUploadOut(
            deduplicated=deduplicated,
            document=_to_doc_out(doc),
        )
    )


@router.get(
    "/workspaces/{workspace_id}/documents",
    response_model=ApiResponse[list[SourceDocumentOut]],
)
def list_documents_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[SourceDocumentOut]]:
    """列出指定工作区的资料文件及解析状态。"""
    items = fact_service.list_documents(db, workspace_id)
    return ApiResponse(
        data=[_to_doc_out(item["document"], item["fact_count"], item.get("chunk_count", 0)) for item in items]
    )


@router.post(
    "/documents/{doc_id}/parse",
    response_model=ApiResponse[DocumentParseOut],
)
def parse_document_endpoint(
    doc_id: str,
    body: DocumentParseRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[DocumentParseOut]:
    """解析资料并抽取候选事实卡（支持同步或 Huey 独立队列异步）。"""
    result = fact_service.trigger_document_parse(
        db=db,
        workspace_id=body.workspace_id,
        document_id=doc_id,
        run_async=body.run_async,
    )
    return ApiResponse(
        data=DocumentParseOut(
            document=_to_doc_out(result["document"], result["extracted_count"]),
            extracted_count=result["extracted_count"],
            queued=bool(result["queued"]),
            task_id=result["task_id"],
        )
    )


# ==============================================================================
# 2. 事实卡 CRUD、核验流转、到期预警与确认单导出
# ==============================================================================


@router.get(
    "/workspaces/{workspace_id}/facts",
    response_model=ApiResponse[list[FactCardOut]],
)
def list_fact_cards_endpoint(
    workspace_id: str,
    status_filter: FactCardStatus | None = Query(default=None, alias="status"),
    category: str | None = Query(default=None),
    source_doc_id: str | None = Query(default=None),
    expiring_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> ApiResponse[list[FactCardOut]]:
    """查询指定工作区的事实卡列表（带过期同步与预警天数）。"""
    items = fact_service.list_fact_cards(
        db=db,
        workspace_id=workspace_id,
        status_filter=status_filter,
        category=category,
        source_doc_id=source_doc_id,
        expiring_only=expiring_only,
    )
    return ApiResponse(data=[_to_fact_out(item) for item in items])


@router.post(
    "/workspaces/{workspace_id}/facts",
    response_model=ApiResponse[FactCardOut],
    status_code=status.HTTP_201_CREATED,
)
def create_fact_card_endpoint(
    workspace_id: str,
    body: FactCardCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[FactCardOut]:
    """人工新增一条溯源事实卡并自动计算标准归一值。"""
    created = fact_service.create_fact_card(db, workspace_id, body.model_dump())
    return ApiResponse(data=_to_fact_out(created))


@router.patch(
    "/workspaces/{workspace_id}/facts/{fact_id}",
    response_model=ApiResponse[FactCardOut],
)
def update_fact_card_endpoint(
    workspace_id: str,
    fact_id: str,
    body: FactCardUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[FactCardOut]:
    """编辑事实卡数值或推进核验/签收/驳回状态机。"""
    updated = fact_service.update_fact_card(
        db, workspace_id, fact_id, body.model_dump(exclude_unset=True)
    )
    return ApiResponse(data=_to_fact_out(updated))


@router.delete(
    "/workspaces/{workspace_id}/facts/{fact_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_fact_card_endpoint(
    workspace_id: str,
    fact_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """物理删除指定工作区内的单条事实卡（根治 HTTP 405）。"""
    deleted_id = fact_service.delete_fact_card(db, workspace_id, fact_id)
    return ApiResponse(data={"deleted_id": deleted_id})


@router.post(
    "/workspaces/{workspace_id}/facts/purge-dirty",
    response_model=ApiResponse[dict],
)
def purge_dirty_facts_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    """一键清理该企业历史误抓的新闻日期、更多>>、面包屑与假资质等脏参数。"""
    return ApiResponse(data=fact_service.purge_dirty_fact_cards(db, workspace_id))


@router.get(
    "/workspaces/{workspace_id}/facts/expiry-alerts",
    response_model=ApiResponse[ExpiryAlertOut],
)
def expiry_alerts_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[ExpiryAlertOut]:
    """扫描并返回已过期及临近过期的资质证书预警列表。"""
    result = fact_service.scan_expiry_alerts(db, workspace_id)
    return ApiResponse(
        data=ExpiryAlertOut(
            workspace_id=result["workspace_id"],
            warn_days=result["warn_days"],
            auto_expired_count=result["auto_expired_count"],
            expired_count=result["expired_count"],
            expiring_soon_count=result["expiring_soon_count"],
            items=[_to_fact_out(item) for item in result["items"]],
        )
    )


@router.post(
    "/workspaces/{workspace_id}/facts/export-signoff",
    response_model=ApiResponse[ExportSignoffOut],
)
def export_signoff_endpoint(
    workspace_id: str,
    body: ExportSignoffRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[ExportSignoffOut]:
    """导出《客户事实确认单》（仅包含已核验与已签收事实卡）。"""
    result = fact_service.export_signoff_sheet(
        db=db,
        workspace_id=workspace_id,
        export_format=body.format,
    )
    return ApiResponse(data=ExportSignoffOut.model_validate(result))


class QuickOnboardRequest(BaseModel):
    origin_region: str | None = Field(default=None, max_length=128)
    models: list[dict | str] = Field(default_factory=list)
    applications: list[str] = Field(default_factory=list)
    certifications: list[dict | str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    auto_verify: bool = False


@router.post(
    "/workspaces/{workspace_id}/facts/quick-onboard",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict],
)
def quick_onboard_facts_endpoint(
    workspace_id: str,
    body: QuickOnboardRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    """无 PDF 手册 3 分钟快速表单建档，一键批量生成结构化事实卡。"""
    result = fact_service.quick_onboard_facts(db, workspace_id, body.model_dump())
    return ApiResponse(
        data={
            "workspace_id": result["workspace_id"],
            "source_doc_id": result["source_doc_id"],
            "created_count": result["created_count"],
            "status": result["status"],
            "items": [
                _to_fact_out(
                    {
                        "fact": item,
                        "source_filename": "快速表单建档（口头确认）.md",
                        "days_until_expiry": None,
                        "is_expired": False,
                        "is_expiring_soon": False,
                    }
                ).model_dump()
                for item in result["items"]
            ],
        }
    )


@router.get("/workspaces/{workspace_id}/documents/{document_id}/chunks", response_model=ApiResponse[dict])
def get_document_chunks_endpoint(
    workspace_id: str,
    document_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    """读取已上传解析文档的段落与参数表格原文切片。"""
    return ApiResponse(data=fact_service.get_document_chunks(db, workspace_id, document_id))


@router.get("/workspaces/{workspace_id}/facts/conflict-gap-audit", response_model=ApiResponse[dict])
def conflict_gap_audit_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    """生成《全网参数冲突与缺口提醒表》（官网 vs 文档 vs 外部平台）。"""
    return ApiResponse(data=fact_service.analyze_fact_conflicts_and_gaps(db, workspace_id))


@router.get("/workspaces/{workspace_id}/facts/export-csv", response_model=ApiResponse[dict])
def export_facts_csv_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    """导出知识库事实卡为 CSV 文本。"""
    csv_text = fact_service.export_facts_csv(db, workspace_id)
    return ApiResponse(data={"filename": f"facts_{workspace_id[:8]}.csv", "csv": csv_text})


class CsvImportRequest(BaseModel):
    csv_text: str = Field(min_length=1)


@router.post("/workspaces/{workspace_id}/facts/import-csv", response_model=ApiResponse[dict])
def import_facts_csv_endpoint(
    workspace_id: str,
    body: CsvImportRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    """批量导入 CSV 事实卡行（自动进行模糊词拦截与单位归一）。"""
    from app.services import fact_audit_service

    return ApiResponse(data=fact_audit_service.import_facts_csv(db, workspace_id, body.csv_text))


class ClientConfirmRequest(BaseModel):
    action: Literal["confirm", "reject"]
    raw_value: str | None = None
    signed_by: str = "客户在线确认"


@router.post("/workspaces/{workspace_id}/facts/{fact_id}/client-confirm", response_model=ApiResponse[dict])
def client_confirm_fact_endpoint(
    workspace_id: str,
    fact_id: str,
    body: ClientConfirmRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict]:
    """客户端免密勾对错确认：confirm 置为 client_signed；reject 修订或驳回。"""
    fact = fact_service.client_confirm_fact(
        db, workspace_id, fact_id, action=body.action, raw_value=body.raw_value, signed_by=body.signed_by
    )
    return ApiResponse(data={"id": fact.id, "status": fact.status.value, "raw_value": fact.raw_value, "signed_by": fact.signed_by})
