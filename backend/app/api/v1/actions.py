"""执行台账（action_logs）与发布 URL 引用命中追踪 REST API 路由（T-17）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.services import action_service

router = APIRouter(tags=["执行台账与引用命中追踪"])


class ActionLogCreateRequest(BaseModel):
    action_type: str = Field(min_length=1, max_length=64)
    published_url: str = Field(min_length=1)
    platform: str = Field(min_length=1, max_length=64)
    published_at: datetime | str | None = None
    question_ids: list[str] = Field(default_factory=list)
    asset_id: str | None = None
    index_submitted: bool = False


class ActionLogUpdateRequest(BaseModel):
    action_type: str | None = Field(default=None, min_length=1, max_length=64)
    published_url: str | None = Field(default=None, min_length=1)
    platform: str | None = Field(default=None, min_length=1, max_length=64)
    published_at: datetime | str | None = None
    question_ids: list[str] | None = None
    index_submitted: bool | None = None


@router.get(
    "/workspaces/{workspace_id}/action-logs/meta",
    response_model=ApiResponse[dict[str, Any]],
)
def get_action_ledger_meta(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取执行台账配置项、行业包发布平台清单、索引提交平台及待发布合规资产队列。"""
    data = action_service.get_action_ledger_meta(db=db, workspace_id=workspace_id)
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/action-logs",
    response_model=ApiResponse[dict[str, Any]],
)
def list_action_logs(
    workspace_id: str,
    action_type: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    index_submitted: bool | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """列出工作区全部执行台账及发布 URL 引用命中率统计。"""
    data = action_service.list_workspace_action_logs(
        db=db,
        workspace_id=workspace_id,
        action_type=action_type,
        platform=platform,
        index_submitted=index_submitted,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/action-logs",
    response_model=ApiResponse[dict[str, Any]],
)
def create_action_log(
    workspace_id: str,
    payload: ActionLogCreateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """登记真实发布 URL、平台与关联问题，绑定合规资产后自动流转为 published 并匹配引用命中。"""
    data = action_service.create_action_log(
        db=db,
        workspace_id=workspace_id,
        action_type=payload.action_type,
        published_url=payload.published_url,
        platform=payload.platform,
        published_at=payload.published_at,
        question_ids=payload.question_ids,
        asset_id=payload.asset_id,
        index_submitted=payload.index_submitted,
    )
    return ApiResponse(data=data)


@router.patch(
    "/workspaces/{workspace_id}/action-logs/{action_log_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def update_action_log(
    workspace_id: str,
    action_log_id: str,
    payload: ActionLogUpdateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """更新执行台账（索引提交状态、发布 URL、平台、发布时间或关联问题）。"""
    data = action_service.update_action_log(
        db=db,
        workspace_id=workspace_id,
        action_log_id=action_log_id,
        action_type=payload.action_type,
        published_url=payload.published_url,
        platform=payload.platform,
        published_at=payload.published_at,
        question_ids=payload.question_ids,
        index_submitted=payload.index_submitted,
    )
    return ApiResponse(data=data)


@router.delete(
    "/workspaces/{workspace_id}/action-logs/{action_log_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def delete_action_log(
    workspace_id: str,
    action_log_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """删除误录的执行台账并清理其关联 citations 的命中归因。"""
    data = action_service.delete_action_log(
        db=db,
        workspace_id=workspace_id,
        action_log_id=action_log_id,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/action-logs/sync-citations",
    response_model=ApiResponse[dict[str, Any]],
)
def sync_action_log_citations(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """复用 url_matcher 重新扫描工作区全部 AI 引用并更新发布台账命中统计。"""
    data = action_service.sync_workspace_citation_action_matches(
        db=db,
        workspace_id=workspace_id,
    )
    return ApiResponse(data=data)
