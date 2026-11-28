"""工作区管理、硅藻土行业包查询、实体管理与排他冲突检测 REST API 路由。"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.db.models import EntityRole, WorkspaceTier
from app.services import workspace_service

router = APIRouter(tags=["工作区与行业包"])


# ==============================================================================
# Pydantic v2 请求 / 响应契约
# ==============================================================================


class ExclusiveScopeSchema(BaseModel):
    products: list[str] = Field(default_factory=list, description="排他覆盖的核心品类词列表")
    regions: list[str] = Field(default_factory=list, description="排他覆盖的地域列表（空代表全国）")


class ContactHookSchema(BaseModel):
    contact_name: str = ""
    phone: str = ""
    wechat: str = ""
    email: str = ""
    website: str = ""
    cta_text: str = ""
    sample_code: str = ""
    condition_codes: dict[str, str] = Field(default_factory=dict)


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    industry_pack: str = Field(min_length=1, max_length=64)
    tier: WorkspaceTier = WorkspaceTier.AUDIT
    is_exclusive: bool = False
    exclusive_scope: ExclusiveScopeSchema = Field(default_factory=ExclusiveScopeSchema)
    monthly_budget_cny: Decimal | None = Field(default=None, gt=0)
    contact_hook: ContactHookSchema = Field(default_factory=ContactHookSchema)
    whitelabel_config: dict[str, Any] = Field(default_factory=dict)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    industry_pack: str | None = Field(default=None, min_length=1, max_length=64)
    tier: WorkspaceTier | None = None
    is_exclusive: bool | None = None
    exclusive_scope: ExclusiveScopeSchema | None = None
    monthly_budget_cny: Decimal | None = Field(default=None, gt=0)
    contact_hook: ContactHookSchema | None = None
    whitelabel_config: dict[str, Any] | None = None


class WorkspaceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    industry_pack: str
    tier: WorkspaceTier
    is_exclusive: bool
    exclusive_scope: dict[str, Any]
    monthly_budget_cny: Decimal
    contact_hook: dict[str, Any]
    whitelabel_config: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ConflictItemOut(BaseModel):
    other_workspace_id: str
    other_workspace_name: str
    other_is_exclusive: bool
    overlapping_products: list[str]
    overlapping_regions: list[str]
    reason: str


class ConflictCheckOut(BaseModel):
    workspace_id: str
    workspace_name: str
    industry_pack: str
    is_exclusive: bool
    has_conflict: bool
    conflicts: list[ConflictItemOut]


class EntityCreate(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    role: EntityRole
    aliases: list[str] = Field(default_factory=list)
    negative_aliases: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    anchors: dict[str, Any] = Field(default_factory=dict)


class EntityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=128)
    role: EntityRole | None = None
    aliases: list[str] | None = None
    negative_aliases: list[str] | None = None
    domains: list[str] | None = None
    anchors: dict[str, Any] | None = None


class EntityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    name: str
    role: EntityRole
    aliases: list[str]
    negative_aliases: list[str]
    domains: list[str]
    anchors: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class BootstrapBenchmarkOut(BaseModel):
    workspace_id: str
    industry_pack: str
    benchmark_brand: str
    created_count: int
    skipped_count: int
    entities: list[EntityOut]


class WorkspaceChannelsUpdate(BaseModel):
    enabled_channels: list[str] = Field(min_length=1)


# ==============================================================================
# 1. 行业包只读查询接口
# ==============================================================================


@router.get("/industry-packs", response_model=ApiResponse[list[dict[str, Any]]])
def list_industry_packs_endpoint() -> ApiResponse[list[dict[str, Any]]]:
    """获取全部已加载的行业包配置列表。"""
    return ApiResponse(data=workspace_service.list_industry_packs())


@router.get("/industry-packs/{pack_id}", response_model=ApiResponse[dict[str, Any]])
def get_industry_pack_endpoint(pack_id: str) -> ApiResponse[dict[str, Any]]:
    """获取指定行业包详细配置（含标杆企业、种子词、单位规则与平台清单）。"""
    return ApiResponse(data=workspace_service.get_industry_pack(pack_id))


# ==============================================================================
# 2. 工作区 CRUD 与排他冲突检测接口
# ==============================================================================


@router.get("/workspaces", response_model=ApiResponse[list[WorkspaceOut]])
def list_workspaces_endpoint(db: Session = Depends(get_db)) -> ApiResponse[list[WorkspaceOut]]:
    """列出全部客户工作区。"""
    items = workspace_service.list_workspaces(db)
    return ApiResponse(data=[WorkspaceOut.model_validate(item) for item in items])


@router.post(
    "/workspaces",
    response_model=ApiResponse[WorkspaceOut],
    status_code=status.HTTP_201_CREATED,
)
def create_workspace_endpoint(
    body: WorkspaceCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceOut]:
    """新建客户工作区。"""
    created = workspace_service.create_workspace(db, body.model_dump())
    return ApiResponse(data=WorkspaceOut.model_validate(created))


@router.get("/workspaces/{workspace_id}", response_model=ApiResponse[WorkspaceOut])
def get_workspace_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceOut]:
    """获取单个客户工作区详情。"""
    item = workspace_service.get_workspace(db, workspace_id)
    return ApiResponse(data=WorkspaceOut.model_validate(item))


@router.patch("/workspaces/{workspace_id}", response_model=ApiResponse[WorkspaceOut])
def update_workspace_endpoint(
    workspace_id: str,
    body: WorkspaceUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceOut]:
    """更新客户工作区信息、排他配置与联系钩子。"""
    updated = workspace_service.update_workspace(
        db, workspace_id, body.model_dump(exclude_unset=True)
    )
    return ApiResponse(data=WorkspaceOut.model_validate(updated))


@router.delete("/workspaces/{workspace_id}", response_model=ApiResponse[dict[str, str]])
def delete_workspace_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """删除客户工作区。"""
    workspace_service.delete_workspace(db, workspace_id)
    return ApiResponse(data={"deleted_id": workspace_id})


@router.get("/workspaces/{workspace_id}/conflict-check", response_model=ApiResponse[ConflictCheckOut])
def conflict_check_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[ConflictCheckOut]:
    """检测同一行业下与其他客户工作区的排他冲突。"""
    result = workspace_service.check_exclusive_conflicts(db, workspace_id)
    return ApiResponse(data=ConflictCheckOut.model_validate(result))


# ==============================================================================
# 3. 实体管理与标杆一键初始化接口（强制 workspace_id 隔离）
# ==============================================================================


@router.get("/workspaces/{workspace_id}/entities", response_model=ApiResponse[list[EntityOut]])
def list_entities_endpoint(
    workspace_id: str,
    role: EntityRole | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[list[EntityOut]]:
    """查询指定工作区内的我方与竞品实体列表。"""
    items = workspace_service.list_entities(db, workspace_id, role=role)
    return ApiResponse(data=[EntityOut.model_validate(item) for item in items])


@router.post(
    "/workspaces/{workspace_id}/entities",
    response_model=ApiResponse[EntityOut],
    status_code=status.HTTP_201_CREATED,
)
def create_entity_endpoint(
    workspace_id: str,
    body: EntityCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[EntityOut]:
    """在指定工作区内创建实体。"""
    created = workspace_service.create_entity(db, workspace_id, body.model_dump())
    return ApiResponse(data=EntityOut.model_validate(created))


@router.patch(
    "/workspaces/{workspace_id}/entities/{entity_id}",
    response_model=ApiResponse[EntityOut],
)
def update_entity_endpoint(
    workspace_id: str,
    entity_id: str,
    body: EntityUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[EntityOut]:
    """更新当前工作区内的实体（跨工作区自动 404 拦截）。"""
    updated = workspace_service.update_entity(
        db, workspace_id, entity_id, body.model_dump(exclude_unset=True)
    )
    return ApiResponse(data=EntityOut.model_validate(updated))


@router.delete(
    "/workspaces/{workspace_id}/entities/{entity_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_entity_endpoint(
    workspace_id: str,
    entity_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """删除当前工作区内的实体（跨工作区自动 404 拦截）。"""
    workspace_service.delete_entity(db, workspace_id, entity_id)
    return ApiResponse(data={"deleted_id": entity_id})


@router.post(
    "/workspaces/{workspace_id}/entities/bootstrap-benchmark",
    response_model=ApiResponse[BootstrapBenchmarkOut],
)
def bootstrap_benchmark_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[BootstrapBenchmarkOut]:
    """一键幂等导入当前行业包默认标杆企业（如硅藻土「森大硅藻土」）及样本竞品。"""
    result = workspace_service.bootstrap_benchmark_entities(db, workspace_id)
    return ApiResponse(
        data=BootstrapBenchmarkOut(
            workspace_id=result["workspace_id"],
            industry_pack=result["industry_pack"],
            benchmark_brand=result["benchmark_brand"],
            created_count=result["created_count"],
            skipped_count=result["skipped_count"],
            entities=[EntityOut.model_validate(e) for e in result["entities"]],
        )
    )


@router.patch(
    "/workspaces/{workspace_id}/channels",
    response_model=ApiResponse[WorkspaceOut],
)
def update_workspace_channels_endpoint(
    workspace_id: str,
    body: WorkspaceChannelsUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceOut]:
    """按企业动态更新启用的弹性全渠道模块开关。"""
    updated = workspace_service.update_workspace_channels(
        db=db,
        workspace_id=workspace_id,
        enabled_channels=body.enabled_channels,
    )
    return ApiResponse(data=WorkspaceOut.model_validate(updated))


# ==============================================================================
# 4. v4.1 后台审核发布闸门 / 企业纠偏记忆 / 同行监控 / 售前一键诊断与转正
# ==============================================================================


class PublishGateUpdate(BaseModel):
    published_to_client: bool
    published_by: str = "顾问操盘手"
    audit_note: str = ""


class CorrectionMemoryCreate(BaseModel):
    category: str = Field(default="boundary", max_length=64)
    content: str = Field(min_length=1, max_length=1000)
    source: str = Field(default="人工维护", max_length=64)


class CorrectionMemoryUpdate(BaseModel):
    category: str | None = Field(default=None, max_length=64)
    content: str | None = Field(default=None, min_length=1, max_length=1000)


class CompetitorWatchCreate(BaseModel):
    entity_name: str = Field(min_length=1, max_length=128)
    url: str = Field(min_length=3, max_length=1024)
    note: str = Field(default="", max_length=256)


class CompetitorWatchSyncRequest(BaseModel):
    mode: str = Field(default="mock")


class PresalesDiagnosisCreate(BaseModel):
    company_name: str = Field(min_length=1, max_length=128)
    website_url: str = Field(default="", max_length=512)
    shop_url: str = Field(default="", max_length=512)
    industry_label: str = Field(default="", max_length=128)
    industry_pack: str | None = None
    main_products: list[str] = Field(default_factory=list)
    selling_points: list[str] = Field(default_factory=list)
    competitors: list[dict[str, str]] = Field(default_factory=list)
    offline_mock: bool = False


@router.patch(
    "/workspaces/{workspace_id}/publish-gate",
    response_model=ApiResponse[dict[str, Any]],
)
def update_publish_gate_endpoint(
    workspace_id: str,
    body: PublishGateUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """后台「草稿态 -> 审核发布到客户前台」闸门开关。"""
    return ApiResponse(
        data=workspace_service.update_publish_gate(
            db,
            workspace_id,
            published_to_client=body.published_to_client,
            published_by=body.published_by,
            audit_note=body.audit_note,
        )
    )


@router.get(
    "/workspaces/{workspace_id}/memories",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_memories_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """查询企业业务边界与人工纠偏记忆列表。"""
    return ApiResponse(data=workspace_service.list_correction_memories(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/memories",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def create_memory_endpoint(
    workspace_id: str,
    body: CorrectionMemoryCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """新增企业业务边界或人工纠偏记忆。"""
    return ApiResponse(
        data=workspace_service.add_correction_memory(
            db, workspace_id, category=body.category, content=body.content, source=body.source
        )
    )


@router.patch(
    "/workspaces/{workspace_id}/memories/{memory_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def update_memory_endpoint(
    workspace_id: str,
    memory_id: str,
    body: CorrectionMemoryUpdate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """修改指定业务边界/人工纠偏记忆。"""
    return ApiResponse(
        data=workspace_service.update_correction_memory(
            db, workspace_id, memory_id, category=body.category, content=body.content
        )
    )


@router.delete(
    "/workspaces/{workspace_id}/memories/{memory_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_memory_endpoint(
    workspace_id: str,
    memory_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """删除指定业务边界/人工纠偏记忆。"""
    deleted = workspace_service.delete_correction_memory(db, workspace_id, memory_id)
    return ApiResponse(data={"deleted_id": deleted})


@router.get(
    "/workspaces/{workspace_id}/competitor-watches",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_competitor_watches_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """查询同行关键页监控清单（changedetection.io）。"""
    return ApiResponse(data=workspace_service.list_competitor_watches(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/competitor-watches",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def create_competitor_watch_endpoint(
    workspace_id: str,
    body: CompetitorWatchCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """新增同行关键页监控 URL。"""
    return ApiResponse(
        data=workspace_service.add_competitor_watch(
            db, workspace_id, entity_name=body.entity_name, url=body.url, note=body.note
        )
    )


@router.delete(
    "/workspaces/{workspace_id}/competitor-watches/{watch_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_competitor_watch_endpoint(
    workspace_id: str,
    watch_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """删除同行关键页监控条目。"""
    deleted = workspace_service.delete_competitor_watch(db, workspace_id, watch_id)
    return ApiResponse(data={"deleted_id": deleted})


@router.post(
    "/workspaces/{workspace_id}/competitor-watches/sync",
    response_model=ApiResponse[dict[str, Any]],
)
def sync_competitor_watches_endpoint(
    workspace_id: str,
    body: CompetitorWatchSyncRequest | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """同步 changedetection.io 同行页面每周变动 Diff。"""
    req = body or CompetitorWatchSyncRequest()
    return ApiResponse(
        data=workspace_service.sync_competitor_watches(db, workspace_id, mode=req.mode)
    )


@router.post(
    "/workspaces/full-diagnosis",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def run_full_diagnosis_endpoint(
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """一键全网深度诊断（5 步真采集流水线：官网多内页深爬 -> 25+ 平台探测 -> 通用同行发现 -> 真词联想 -> 蓝海机会）。"""
    from app.services import full_diagnosis_service

    return ApiResponse(
        data=full_diagnosis_service.run_full_diagnosis(
            db,
            company_name=str(body.get("company_name") or ""),
            website_url=str(body.get("website_url") or ""),
            main_products=body.get("main_products"),
            industry_label=str(body.get("industry_label") or ""),
            industry_pack=str(body.get("industry_pack") or "general_b2b"),
            workspace_id=body.get("workspace_id"),
            enabled_platform_keys=body.get("enabled_platform_keys"),
            max_site_pages=int(body.get("max_site_pages") or 20),
        )
    )


@router.post(
    "/workspaces/{workspace_id}/deep-crawl",
    response_model=ApiResponse[dict[str, Any]],
)
def deep_crawl_workspace_endpoint(
    workspace_id: str,
    body: dict[str, Any] | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """已有企业一键重新深度采集更新（官网多内页 + 全网 25+ 平台 + 同行 + 真采购词）。"""
    from app.services import full_diagnosis_service

    payload = body or {}
    return ApiResponse(
        data=full_diagnosis_service.run_full_diagnosis(
            db,
            workspace_id=workspace_id,
            website_url=str(payload.get("website_url") or ""),
            main_products=payload.get("main_products"),
            enabled_platform_keys=payload.get("enabled_platform_keys"),
            max_site_pages=int(payload.get("max_site_pages") or 20),
        )
    )


@router.post(
    "/workspaces/{workspace_id}/competitors/crawl-page",
    response_model=ApiResponse[dict[str, Any]],
)
def dissect_competitor_page_endpoint(
    workspace_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """同行高排名网页一键扒皮（剥离标题套路、字数、表格数、问答点与对手盲区）。"""
    from app.services import full_diagnosis_service

    workspace_service.get_workspace(db, workspace_id)
    url = str(body.get("url") or "").strip()
    return ApiResponse(data=full_diagnosis_service.dissect_competitor_page(url))


@router.get(
    "/workspaces/{workspace_id}/competitor-matrix",
    response_model=ApiResponse[dict[str, Any]],
)
def get_competitor_matrix_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取当前企业千企千面可编辑《同行综合实力对比表》。"""
    return ApiResponse(data=workspace_service.get_competitor_matrix(db, workspace_id))


@router.put(
    "/workspaces/{workspace_id}/competitor-dimensions",
    response_model=ApiResponse[dict[str, Any]],
)
def update_competitor_dimensions_endpoint(
    workspace_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """自由增、删、改、排序该企业的同行对比维度列。"""
    dims = list(body.get("dimensions") or [])
    return ApiResponse(data=workspace_service.update_competitor_dimensions(db, workspace_id, dims))


@router.patch(
    "/workspaces/{workspace_id}/entities/{entity_id}/matrix-values",
    response_model=ApiResponse[dict[str, Any]],
)
def update_entity_matrix_values_endpoint(
    workspace_id: str,
    entity_id: str,
    body: dict[str, Any],
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """在线修订同行对比列数值，或自动爬取同行网页抽取填充。"""
    return ApiResponse(
        data=workspace_service.update_entity_matrix_values(
            db,
            workspace_id,
            entity_id,
            dimension_values=body.get("dimension_values"),
            auto_extract=bool(body.get("auto_extract", False)),
            target_url=body.get("target_url"),
        )
    )


@router.post(
    "/workspaces/presales-diagnosis",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def create_presales_diagnosis_endpoint(
    body: PresalesDiagnosisCreate,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """兼容旧路径：统一调用 5 步真实全网深度诊断流水线。"""
    from app.services import presales_service

    return ApiResponse(
        data=presales_service.create_presales_diagnosis(
            db,
            company_name=body.company_name,
            website_url=body.website_url,
            shop_url=body.shop_url,
            industry_label=body.industry_label,
            industry_pack=body.industry_pack,
            main_products=body.main_products,
            selling_points=body.selling_points,
            competitors=body.competitors,
        )
    )


@router.get(
    "/workspaces/{workspace_id}/presales-diagnosis",
    response_model=ApiResponse[dict[str, Any]],
)
def get_presales_diagnosis_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取当前工作区最新 6 模块《企业诊断书》。"""
    from app.services import presales_service

    return ApiResponse(data=presales_service.get_presales_diagnosis(db, workspace_id))


@router.get("/workspaces/{workspace_id}/presales-diagnosis/html")
def get_presales_diagnosis_html_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
):
    """独立完整网页版《企业诊断书》（新标签页打开，支持完美 Ctrl+P 打印导出 PDF 零截断）。"""
    from fastapi.responses import HTMLResponse
    from app.services import presales_service

    book = presales_service.get_presales_diagnosis(db, workspace_id)
    html_str = presales_service._render_diagnosis_html(book)
    return HTMLResponse(content=html_str)


@router.post(
    "/workspaces/{workspace_id}/convert-official",
    response_model=ApiResponse[dict[str, Any]],
)
def convert_presales_to_official_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """售前诊断一键转正为正式客户工作区。"""
    from app.services import presales_service

    return ApiResponse(data=presales_service.convert_presales_to_official(db, workspace_id))


@router.post(
    "/workspaces/cleanup-dirty",
    response_model=ApiResponse[dict[str, Any]],
)
def cleanup_dirty_workspaces_endpoint(
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """后台一键清理测试脏工作区、分身、自嗨垃圾词与残缺假同行。"""
    return ApiResponse(data=workspace_service.cleanup_dirty_workspace_data(db))


@router.get(
    "/workspaces/{workspace_id}/citation-map",
    response_model=ApiResponse[dict[str, Any]],
)
def get_workspace_citation_map_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """实时查询当前工作区非品牌采购题 AI 联网回答的真实 Citation Map 排行榜。"""
    from app.services import full_diagnosis_service

    ws = workspace_service.get_workspace(db, workspace_id)
    website = str((ws.contact_hook or {}).get("website") or "")
    return ApiResponse(data=full_diagnosis_service.build_citation_map(db, workspace_id, official_url=website))


@router.get(
    "/workspaces/{workspace_id}/questions/{question_id}/competitor-comparison",
    response_model=ApiResponse[dict[str, Any]],
)
def get_question_competitor_comparison_endpoint(
    workspace_id: str,
    question_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """按采购问题查看各 AI 通道最新推荐同行、我方排名、推荐原话与引用网址。"""
    return ApiResponse(
        data=workspace_service.get_question_competitor_comparison(db, workspace_id, question_id)
    )
