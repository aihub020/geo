"""多源商情与蓝海信号采集 REST API 路由（T-11）。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.generators import industry_report_generator
from app.services import opportunity_service, signal_service, topic_service

router = APIRouter(tags=["蓝海商情信号"])


class SignalFetchRequest(BaseModel):
    industry_pack: str | None = None
    workspace_id: str | None = None
    providers: list[str] | None = None
    # 默认走真实联网采集：mock 模式写入的是模板生成的演练数据，绝不可作为默认口径
    mode: Literal["mock", "live"] = "live"


class TopicAnalyzeRequest(BaseModel):
    industry_pack: str | None = None
    workspace_id: str | None = None
    window_weeks: int | None = Field(default=None, ge=2, le=52)
    min_docs: int | None = Field(default=None, ge=1, le=100)
    engine: Literal["auto", "tfidf_cosine", "keybert_bertopic"] = "auto"


class OpportunityStatusUpdateRequest(BaseModel):
    status: Literal["new", "accepted", "dismissed"]
    dismiss_reason: str | None = Field(default=None, max_length=500)


class IndustryReportRequest(BaseModel):
    industry_pack: str | None = None
    export_pdf: bool = False


@router.get(
    "/signals/providers",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def get_signal_providers() -> ApiResponse[list[dict[str, Any]]]:
    """获取全部已注册商情信号源插件及其配置元信息。"""
    return ApiResponse(data=signal_service.list_provider_metas())


@router.post(
    "/signals/fetch",
    response_model=ApiResponse[dict[str, Any]],
)
def fetch_signals(
    payload: SignalFetchRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """触发多源商情与蓝海信号采集、幂等去重并落库。"""
    data = signal_service.fetch_and_store_signals(
        db=db,
        industry_pack=payload.industry_pack,
        workspace_id=payload.workspace_id,
        providers=payload.providers,
        mode=payload.mode,
    )
    return ApiResponse(data=data)


@router.get(
    "/signals",
    response_model=ApiResponse[dict[str, Any]],
)
def list_signals(
    industry_pack: str | None = Query(default=None),
    workspace_id: str | None = Query(default=None),
    provider: str | None = Query(default=None),
    signal_type: str | None = Query(default=None),
    scope: Literal["all", "public", "workspace"] = Query(default="all"),
    keyword: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """按行业包与工作区多租户硬隔离规则查询商情信号。"""
    data = signal_service.list_signals(
        db=db,
        industry_pack=industry_pack,
        workspace_id=workspace_id,
        provider=provider,
        signal_type=signal_type,
        scope=scope,
        keyword=keyword,
        limit=limit,
        offset=offset,
    )
    return ApiResponse(data=data)


@router.post(
    "/signals/topics/analyze",
    response_model=ApiResponse[dict[str, Any]],
)
def analyze_signal_topics(
    payload: TopicAnalyzeRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """基于行业公开商情信号运行动态主题聚类与趋势加速度分析。"""
    data = topic_service.analyze_industry_topics(
        db=db,
        industry_pack=payload.industry_pack,
        workspace_id=payload.workspace_id,
        window_weeks=payload.window_weeks,
        min_docs=payload.min_docs,
        engine=payload.engine,
    )
    return ApiResponse(data=data)


@router.get(
    "/signals/topics",
    response_model=ApiResponse[dict[str, Any]],
)
def list_signal_topics(
    industry_pack: str | None = Query(default=None),
    workspace_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """查询当前行业包已落库的动态主题聚类与趋势加速度结果。"""
    data = topic_service.list_industry_topics(
        db=db,
        industry_pack=industry_pack,
        workspace_id=workspace_id,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/blue-ocean/analyze",
    response_model=ApiResponse[dict[str, Any]],
)
def analyze_workspace_blue_ocean(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """结合已核验事实卡与行业动态主题生成工作区专属《蓝海机会卡》。"""
    data = opportunity_service.analyze_workspace_opportunities(db=db, workspace_id=workspace_id)
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/opportunities",
    response_model=ApiResponse[dict[str, Any]],
)
def list_workspace_opportunities(
    workspace_id: str,
    confidence: Literal["credible", "hypothesis"] | None = Query(default=None),
    status: Literal["new", "accepted", "dismissed"] | None = Query(default=None),
    min_score: float | None = Query(default=None, ge=0.0, le=1.0),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """按工作区硬隔离查询《蓝海机会卡》及关联证据。"""
    data = opportunity_service.list_workspace_opportunities(
        db=db,
        workspace_id=workspace_id,
        confidence=confidence,
        status=status,
        min_score=min_score,
    )
    return ApiResponse(data=data)


@router.patch(
    "/workspaces/{workspace_id}/opportunities/{card_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def patch_opportunity_status(
    workspace_id: str,
    card_id: str,
    payload: OpportunityStatusUpdateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """更新机会卡采纳或暂缓状态。"""
    data = opportunity_service.update_opportunity_status(
        db=db,
        workspace_id=workspace_id,
        card_id=card_id,
        status=payload.status,
        dismiss_reason=payload.dismiss_reason,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/opportunities/{card_id}/promote-questions",
    response_model=ApiResponse[dict[str, Any]],
)
def promote_opportunity_to_questions(
    workspace_id: str,
    card_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """一键将蓝海机会卡转为非品牌商机题并写入 GEO 问题库。"""
    data = opportunity_service.promote_opportunity_to_questions(
        db=db,
        workspace_id=workspace_id,
        card_id=card_id,
    )
    return ApiResponse(data=data)


@router.post(
    "/blue-ocean/industry-report",
    response_model=ApiResponse[dict[str, Any]],
)
def export_industry_opportunity_report(
    payload: IndustryReportRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """生成不含任何客户私有数据的《行业机会月报》。"""
    data = industry_report_generator.generate_industry_opportunity_report(
        db=db,
        industry_pack=payload.industry_pack,
        export_pdf=payload.export_pdf,
    )
    return ApiResponse(data=data)
