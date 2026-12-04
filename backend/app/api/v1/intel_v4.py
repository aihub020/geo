"""第 4 单能力聚合 REST API 路由（4 信号空白筛选、同题 3 问稳定度、群机器人预警、竞品三层扒皮、Action Center、三类错误旧页清理）。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.services import (
    action_center_service,
    alert_webhook_service,
    competitor_three_tier_service,
    error_cleanup_service,
    opportunity_signals_service,
    question_service,
    question_stability_service,
)

router = APIRouter(tags=["第4单闭环与预警"])


class BatchDeleteQuestionsRequest(BaseModel):
    question_ids: list[str] = Field(min_length=1, max_length=200)


class AlertWebhookUpdateRequest(BaseModel):
    webhook_url: str | None = None
    bot_type: Literal["auto", "wecom", "dingtalk", "feishu"] | None = None
    patrol_enabled: bool | None = None
    auto_retest_enabled: bool | None = None
    patrol_hour: int | None = Field(default=None, ge=0, le=23)
    drop_threshold_pct: float | None = Field(default=None, ge=1.0, le=90.0)


class CitationGapDissectRequest(BaseModel):
    url: str = Field(min_length=5, max_length=2048)
    competitor_name: str = ""
    question_text: str = ""


class ErrorCleanupDocRequest(BaseModel):
    cleanup_kind: Literal["own_page", "third_party_yellowpage", "dead_or_homonym"]
    wrong_claim: str = Field(min_length=1, max_length=1000)
    correct_claim: str = ""
    misleading_url: str = ""
    credit_code: str = ""
    platform_name: str = ""


@router.get(
    "/workspaces/{workspace_id}/opportunities/four-signals",
    response_model=ApiResponse[dict[str, Any]],
)
def get_four_signal_opportunities(
    workspace_id: str,
    limit: int = Query(default=30, ge=1, le=100),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """4 信号市场空白机会机筛榜。"""
    return ApiResponse(
        data=opportunity_signals_service.screen_four_signal_opportunities(
            db, workspace_id, limit=limit
        )
    )


@router.post(
    "/workspaces/{workspace_id}/questions/batch-delete",
    response_model=ApiResponse[dict[str, Any]],
)
def batch_delete_questions(
    workspace_id: str,
    payload: BatchDeleteQuestionsRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """批量删除低价值采购词（逐条校验工作区归属）。"""
    deleted = 0
    for qid in payload.question_ids:
        try:
            question_service.delete_question(db, workspace_id, qid)
            deleted += 1
        except Exception:
            continue
    return ApiResponse(data={"deleted_count": deleted, "requested_count": len(payload.question_ids)})


@router.post(
    "/workspaces/{workspace_id}/questions/{question_id}/variants",
    response_model=ApiResponse[dict[str, Any]],
)
def generate_question_synonym_variants(
    workspace_id: str,
    question_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """为核心监测问题生成绑定 2 个同义换问（同题 3 问，共享 cluster_id）。"""
    return ApiResponse(
        data=question_stability_service.generate_synonym_variants(db, workspace_id, question_id)
    )


@router.get(
    "/workspaces/{workspace_id}/questions/stability",
    response_model=ApiResponse[dict[str, Any]],
)
def get_question_stability(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """同题 3 问稳定度统计（>=2 次前排为稳定上榜，仅 1 次为排名波动待巩固）。"""
    return ApiResponse(
        data=question_stability_service.compute_workspace_question_stability(db, workspace_id)
    )


@router.get(
    "/workspaces/{workspace_id}/alert-webhook",
    response_model=ApiResponse[dict[str, Any]],
)
def get_alert_webhook_config(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取工作区企业微信/钉钉/飞书群机器人预警与定时巡检配置。"""
    return ApiResponse(data=alert_webhook_service.get_alert_webhook_config(db, workspace_id))


@router.put(
    "/workspaces/{workspace_id}/alert-webhook",
    response_model=ApiResponse[dict[str, Any]],
)
def update_alert_webhook_config(
    workspace_id: str,
    payload: AlertWebhookUpdateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """保存企业微信/钉钉/飞书群机器人 Webhook 地址与定时巡检开关。"""
    return ApiResponse(
        data=alert_webhook_service.update_alert_webhook_config(
            db, workspace_id, payload.model_dump(exclude_unset=True)
        )
    )


@router.post(
    "/workspaces/{workspace_id}/alert-webhook/patrol",
    response_model=ApiResponse[dict[str, Any]],
)
def trigger_patrol_now(
    workspace_id: str,
    send_alert: bool = Query(default=True),
    check_links: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """立即执行一次排名掉线、外链存活与错参巡检，并按配置推送群机器人预警。"""
    return ApiResponse(
        data=alert_webhook_service.run_workspace_patrol_check(
            db, workspace_id, send_alert=send_alert, check_links=check_links
        )
    )


@router.get(
    "/workspaces/{workspace_id}/competitors/three-tier",
    response_model=ApiResponse[dict[str, Any]],
)
def get_three_tier_competitor_analysis(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """第一层核心问题排名对照表 + 第二层引文来源占比 Citation Share。"""
    return ApiResponse(
        data=competitor_three_tier_service.build_three_tier_competitor_analysis(db, workspace_id)
    )


@router.post(
    "/workspaces/{workspace_id}/competitors/citation-gap",
    response_model=ApiResponse[dict[str, Any]],
)
def dissect_competitor_citation_gap(
    workspace_id: str,
    payload: CitationGapDissectRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """第三层：抓取同行被引用原网页要素并与我方 FactCard 知识库比对差集。"""
    return ApiResponse(
        data=competitor_three_tier_service.dissect_citation_url_gap(
            db,
            workspace_id,
            url=payload.url,
            competitor_name=payload.competitor_name,
            question_text=payload.question_text,
        )
    )


@router.get(
    "/workspaces/{workspace_id}/action-center",
    response_model=ApiResponse[dict[str, Any]],
)
def get_workspace_action_center(
    workspace_id: str,
    limit: int = Query(default=8, ge=1, le=20),
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """首页行动清单指挥台三步行动卡（看差距 → 补证据 → 去反超）。"""
    return ApiResponse(
        data=action_center_service.get_workspace_action_center(db, workspace_id, limit=limit)
    )


@router.post(
    "/workspaces/{workspace_id}/hallucinations/cleanup-doc",
    response_model=ApiResponse[dict[str, Any]],
)
def generate_error_cleanup_doc(
    workspace_id: str,
    payload: ErrorCleanupDocRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """网上错误旧信息三类一键处理（改页待办 / 官方实名更正申诉函 / 主体澄清声明）。"""
    return ApiResponse(
        data=error_cleanup_service.generate_error_cleanup_document(
            db,
            workspace_id,
            cleanup_kind=payload.cleanup_kind,
            wrong_claim=payload.wrong_claim,
            correct_claim=payload.correct_claim,
            misleading_url=payload.misleading_url,
            credit_code=payload.credit_code,
            platform_name=payload.platform_name,
        )
    )
