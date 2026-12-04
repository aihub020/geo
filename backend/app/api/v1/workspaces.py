"""工作区管理、行业包查询、实体管理与排他冲突检测 REST API 路由。"""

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
    """新建客户工作区；同一主体公司已建档时直接复用，杜绝重复录入。"""
    from app.services.data_hygiene_service import is_same_company_entity

    for existing in workspace_service.list_workspaces(db):
        if is_same_company_entity(existing.name, body.name):
            return ApiResponse(data=WorkspaceOut.model_validate(existing))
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


class BatchDeleteWorkspacesIn(BaseModel):
    workspace_ids: list[str] = Field(min_length=1, description="待批量删除的工作区 ID 列表")


@router.post("/workspaces/batch-delete", response_model=ApiResponse[dict[str, Any]])
def batch_delete_workspaces_endpoint(
    payload: BatchDeleteWorkspacesIn,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """批量连根删除多个客户工作区及其关联子表数据与本地存储目录。"""
    return ApiResponse(data=workspace_service.batch_delete_workspaces(db, payload.workspace_ids))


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
    """一键幂等导入当前行业包默认标杆企业及样本竞品。"""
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




from app.api.v1.workspaces_ops import router as _workspaces_ops_router  # noqa: E402

router.include_router(_workspaces_ops_router)
