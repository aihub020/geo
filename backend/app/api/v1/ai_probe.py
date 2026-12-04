"""AI 实测入口清单接口（GET /api/v1/workspaces/ai-probe/options）。

为什么单独一个路由文件：
- 免费/付费两个入口的模型、单价、预估费用、是否回传引用、Key 是否就绪，
  必须在用户点“发起实测”之前就能看到，不能等跑完才发现通道不可用；
- 这些口径归 probe_channels 一处维护，本文件只做 HTTP 透出，避免接口层写死价格。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.core.errors import ApiResponse
from app.services.probe_channels import PROBE_MODE_FREE, probe_options

router = APIRouter(tags=["probe"])


@router.get(
    "/workspaces/ai-probe/options",
    response_model=ApiResponse[dict[str, Any]],
)
def get_ai_probe_options_endpoint(
    question_count: int = Query(default=3, ge=1, le=10, description="本轮计划实测的问题数（用于预估费用）"),
) -> ApiResponse[dict[str, Any]]:
    """返回免费/付费两个实测入口的可用性与计价，未就绪时给出可定位原因。"""
    options = probe_options(question_count)
    options["default_mode"] = PROBE_MODE_FREE
    return ApiResponse(data=options)