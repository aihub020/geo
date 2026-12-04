"""系统自查接口（GET /api/v1/system/self-check）。

为什么单独一个路由文件：
- 用户要求“出了问题我能自己查得到”，所以依赖是否就绪、通道能不能用、
  最近哪一步失败过，都要有一个统一的只读入口；
- 具体判定口径在 services/self_check_service.py，本文件只做 HTTP 透出。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db.session import get_db
from app.services.self_check_service import build_self_check

router = APIRouter(tags=["system"])


@router.get("/system/self-check", response_model=ApiResponse[dict[str, Any]])
def get_self_check(db: Session = Depends(get_db)) -> ApiResponse[dict[str, Any]]:
    """一次返回依赖就绪状态、通道能力、预算、最近运行、失败原因与运行日志。"""
    return ApiResponse(data=build_self_check(db))
