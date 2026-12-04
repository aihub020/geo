"""内容创作进阶路由：账号矩阵与养号防封、旧文章 4 步升级、短视频三分栏实拍脚本与 5 维 GEO 诊断。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.generators import asset_generator
from app.services import account_matrix_service

router = APIRouter(tags=["账号矩阵与视频GEO工坊"])


class AccountMatrixCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    platform: str = Field(default="zhihu", max_length=64)
    account_role: Literal["official", "observer"] = "observer"
    persona: Literal["official_brand", "tech_engineer", "procurement_advisor"] = "tech_engineer"
    created_date: str | None = None
    notes: str = Field(default="", max_length=300)


class AccountMatrixUpdateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    platform: str | None = Field(default=None, max_length=64)
    persona: Literal["official_brand", "tech_engineer", "procurement_advisor"] | None = None
    created_date: str | None = None
    notes: str | None = Field(default=None, max_length=300)
    add_publish_record: dict[str, Any] | None = None


class LegacyArticleRewriteRequest(BaseModel):
    source_url: str | None = Field(default=None, max_length=1024)
    raw_content: str | None = None
    target_platform: str = Field(default="wechat_mp", max_length=64)
    account_role: Literal["official", "observer"] = "official"


class VideoThreeColScriptRequest(BaseModel):
    topic_focus: str | None = Field(default=None, max_length=300)
    competitor_weakness: str | None = Field(default=None, max_length=600)
    target_channel: str = Field(default="douyin_weixin_video", max_length=64)
    fact_card_ids: list[str] | None = None
    account_id: str | None = Field(default=None, max_length=64)
    account_role: Literal["official", "observer"] = "official"
    use_llm: bool = True


class VideoGeoDiagnoseRequest(BaseModel):
    video_url: str = Field(default="", max_length=1024)
    title: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=2000)
    transcript: str = Field(default="", max_length=20000)
    pinned_comment: str = Field(default="", max_length=2000)
    visual_notes: str = Field(default="", max_length=1000)


@router.get(
    "/workspaces/{workspace_id}/account-matrix",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_workspace_account_matrix(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """查看工作区「官方号 + 行业观察号」账号矩阵及养号防封状态。"""
    return ApiResponse(data=account_matrix_service.list_account_matrix(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/account-matrix",
    response_model=ApiResponse[dict[str, Any]],
)
def add_workspace_account_matrix(
    workspace_id: str,
    payload: AccountMatrixCreateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """新增官方主体号或行业观察号（记录建号日期与视角人设）。"""
    return ApiResponse(
        data=account_matrix_service.add_account_matrix_item(
            db,
            workspace_id,
            name=payload.name,
            platform=payload.platform,
            account_role=payload.account_role,
            persona=payload.persona,
            created_date=payload.created_date,
            notes=payload.notes,
        )
    )


@router.patch(
    "/workspaces/{workspace_id}/account-matrix/{account_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def update_workspace_account_matrix(
    workspace_id: str,
    account_id: str,
    payload: AccountMatrixUpdateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """更新账号矩阵条目或登记日常发布记录。"""
    return ApiResponse(
        data=account_matrix_service.update_account_matrix_item(
            db,
            workspace_id,
            account_id,
            name=payload.name,
            platform=payload.platform,
            persona=payload.persona,
            created_date=payload.created_date,
            notes=payload.notes,
            add_publish_record=payload.add_publish_record,
        )
    )


@router.delete(
    "/workspaces/{workspace_id}/account-matrix/{account_id}",
    response_model=ApiResponse[dict[str, str]],
)
def delete_workspace_account_matrix(
    workspace_id: str,
    account_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, str]]:
    """删除指定账号矩阵条目。"""
    return ApiResponse(data=account_matrix_service.delete_account_matrix_item(db, workspace_id, account_id))


@router.post(
    "/workspaces/{workspace_id}/assets/rewrite-legacy",
    response_model=ApiResponse[dict[str, Any]],
)
def rewrite_legacy_article_endpoint(
    workspace_id: str,
    payload: LegacyArticleRewriteRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """旧文章一键 4 步改写升级（抓回官网/知乎旧文或粘贴正文，输出 GEO 升级稿并落库）。"""
    return ApiResponse(
        data=asset_generator.rewrite_legacy_article(
            db,
            workspace_id,
            source_url=payload.source_url,
            raw_content=payload.raw_content,
            target_platform=payload.target_platform,
            account_role=payload.account_role,
        )
    )


@router.post(
    "/workspaces/{workspace_id}/assets/video-script-3col",
    response_model=ApiResponse[dict[str, Any]],
)
def generate_video_three_col_script_endpoint(
    workspace_id: str,
    payload: VideoThreeColScriptRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """一键生成 30–60 秒短视频三分栏实拍脚本表（专打豆包抖音 & 元宝视频号）+ 官方标准置顶评论。"""
    return ApiResponse(
        data=asset_generator.generate_video_three_column_script(
            db,
            workspace_id,
            topic_focus=payload.topic_focus,
            competitor_weakness=payload.competitor_weakness,
            target_channel=payload.target_channel,
            fact_card_ids=payload.fact_card_ids,
            account_id=payload.account_id,
            account_role=payload.account_role,
            use_llm=payload.use_llm,
        )
    )


@router.post(
    "/workspaces/{workspace_id}/audits/video-geo-diagnose",
    response_model=ApiResponse[dict[str, Any]],
)
def diagnose_short_video_geo_endpoint(
    workspace_id: str,
    payload: VideoGeoDiagnoseRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """短视频内容 5 维 GEO 诊断 + 不合格老视频不用重拍 3 步急救包。"""
    return ApiResponse(
        data=asset_generator.diagnose_short_video_geo(
            db,
            workspace_id,
            video_url=payload.video_url,
            title=payload.title,
            description=payload.description,
            transcript=payload.transcript,
            pinned_comment=payload.pinned_comment,
            visual_notes=payload.visual_notes,
        )
    )
