"""系统管理总后台在线配置 API（AI 算法规则、行业包管理、模型通道与付费总闸门）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.core.errors import ApiResponse
from app.services import system_config_service
from app.services.system_config_service import AiRulesUpdatePayload, ChannelUpdatePayload

router = APIRouter(tags=["系统管理总后台"])


class PaidAiUpdatePayload(BaseModel):
    allow_paid_ai: bool
    monthly_budget_default_cny: float | None = Field(default=None, gt=0.0)


@router.get("/system/ai-rules", response_model=ApiResponse[dict[str, Any]])
def get_ai_rules() -> ApiResponse[dict[str, Any]]:
    """读取各大 AI 平台检索偏好、评分权重、意向词库、正负判定词库与体检扣分规则。"""
    return ApiResponse(data=system_config_service.get_ai_rules_payload())


@router.put("/system/ai-rules", response_model=ApiResponse[dict[str, Any]])
def update_ai_rules(body: AiRulesUpdatePayload) -> ApiResponse[dict[str, Any]]:
    """在线更新 AI 平台偏好、评分权重、意向词库、正负判定词库与体检扣分规则。"""
    return ApiResponse(data=system_config_service.update_ai_rules_payload(body))


@router.get("/system/industry-packs", response_model=ApiResponse[list[dict[str, Any]]])
def list_system_industry_packs() -> ApiResponse[list[dict[str, Any]]]:
    """获取全部行业知识包的完整可编辑配置。"""
    return ApiResponse(data=system_config_service.list_industry_packs_full())


@router.post(
    "/system/industry-packs",
    response_model=ApiResponse[dict[str, Any]],
    status_code=status.HTTP_201_CREATED,
)
def create_system_industry_pack(body: dict[str, Any]) -> ApiResponse[dict[str, Any]]:
    """新建行业知识包并写入 config/industry_packs/<pack_id>/pack.yaml。"""
    return ApiResponse(data=system_config_service.create_industry_pack(body))


@router.put("/system/industry-packs/{pack_id}", response_model=ApiResponse[dict[str, Any]])
def update_system_industry_pack(pack_id: str, body: dict[str, Any]) -> ApiResponse[dict[str, Any]]:
    """在线更新指定行业知识包的种子词、核心技术指标、换算规则与问题母库。"""
    return ApiResponse(data=system_config_service.update_industry_pack(pack_id, body))


@router.put("/system/channels/{channel_key}", response_model=ApiResponse[dict[str, Any]])
def update_system_channel(channel_key: str, body: ChannelUpdatePayload) -> ApiResponse[dict[str, Any]]:
    """启停指定 AI 模型通道，或修改模型标识与预估单价。"""
    return ApiResponse(data=system_config_service.update_channel_config(channel_key, body))


@router.put("/system/paid-ai", response_model=ApiResponse[dict[str, Any]])
def update_system_paid_ai(body: PaidAiUpdatePayload) -> ApiResponse[dict[str, Any]]:
    """持久化全局允许调用付费 AI 总开关与默认月度预算上限。"""
    return ApiResponse(
        data=system_config_service.update_paid_ai_setting(
            allow_paid_ai=body.allow_paid_ai,
            monthly_budget_default_cny=body.monthly_budget_default_cny,
        )
    )
