"""工作区数据治理与定期清理 API（强制 workspace_id 隔离，绝不跨企业误删）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.v1.workspaces import WorkspaceOut
from app.core.errors import ApiResponse, AppError, ErrorCode
from app.db.session import get_db
from app.services import data_hygiene_service, workspace_service

router = APIRouter(tags=["maintenance"])


@router.get(
    "/client-portal/{workspace_id}",
    response_model=ApiResponse[WorkspaceOut],
)
def get_client_portal_workspace_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[WorkspaceOut]:
    """严格单企业隔离的客户端专属入口：仅返回指定企业，未开通时拒绝访问，绝不泄露或串台到其他企业。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    if not cfg.get("client_portal_enabled"):
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="该企业尚未开通客户专属端，请联系管理员在后台开通",
            http_status=403,
        )
    return ApiResponse(data=WorkspaceOut.model_validate(ws))


@router.post(
    "/workspaces/{workspace_id}/maintenance/cleanup",
    response_model=ApiResponse[dict[str, Any]],
)
def cleanup_workspace_data_endpoint(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """一键执行工作区数据治理：清除历史离线演练假数据、合并重复同行、本地免费重判历史 AI 回答。"""
    return ApiResponse(
        data=data_hygiene_service.run_workspace_hygiene_cleanup(db, workspace_id)
    )
