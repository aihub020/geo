"""通道管理、月度预算监控、MDE 预估与 AI 批量实测采集 REST API 路由。"""

from typing import Any, Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ApiResponse
from app.db import get_db
from app.db.models import MonitoringRunType
from app.services import run_service

router = APIRouter(tags=["实测采集与预算闸门"])


class RunEstimateRequest(BaseModel):
    question_set_id: str = Field(min_length=1)
    channel_key: str = Field(min_length=1)
    repeats: int | None = Field(default=None, ge=1, le=100)
    baseline_rate: float = Field(default=0.20, gt=0.0, lt=1.0)


class RunCreateRequest(BaseModel):
    question_set_id: str = Field(min_length=1)
    channel_key: str = Field(min_length=1)
    run_type: MonitoringRunType = MonitoringRunType.BASELINE
    repeats: int | None = Field(default=None, ge=1, le=100)
    baseline_rate: float = Field(default=0.20, gt=0.0, lt=1.0)
    execution_mode: Literal["mock", "live"] = "mock"
    confirm_live_cost: bool = False
    simulate_outage: bool = False


@router.get("/channels", response_model=ApiResponse[list[dict[str, Any]]])
def list_channels(db: Session = Depends(get_db)) -> ApiResponse[list[dict[str, Any]]]:
    """同步并列出所有 AI 采集通道、指纹与密钥就绪状态。"""
    data = run_service.sync_channels_from_config(db)
    return ApiResponse(data=data)


@router.get(
    "/workspaces/{workspace_id}/budget-summary",
    response_model=ApiResponse[dict[str, Any]],
)
def get_budget_summary(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """查询客户工作区本月预算额度、已花费用与剩余余额。"""
    return ApiResponse(data=run_service.get_budget_summary(db, workspace_id))


@router.post(
    "/workspaces/{workspace_id}/runs/estimate",
    response_model=ApiResponse[dict[str, Any]],
)
def estimate_run(
    workspace_id: str,
    payload: RunEstimateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """发起批量采集前计算预估费用、预算校验与 MDE 最小可检测变化。"""
    data = run_service.estimate_run(
        db=db,
        workspace_id=workspace_id,
        question_set_id=payload.question_set_id,
        channel_key=payload.channel_key,
        repeats=payload.repeats,
        baseline_rate=payload.baseline_rate,
    )
    return ApiResponse(data=data)


@router.post(
    "/workspaces/{workspace_id}/runs",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def create_run(
    workspace_id: str,
    payload: RunCreateRequest,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """执行 AI 批量实测（默认 mock 离线演练，live 需二次确认），入库不可变回答与引用。"""
    run = run_service.create_and_execute_run(db, workspace_id, payload.model_dump())
    return ApiResponse(
        data={
            "id": run.id,
            "workspace_id": run.workspace_id,
            "question_set_id": run.question_set_id,
            "run_type": run.run_type.value,
            "channel_id": run.channel_id,
            "repeats": run.repeats,
            "status": run.status.value,
            "estimated_cost_cny": float(run.estimated_cost_cny),
            "actual_cost_cny": float(run.actual_cost_cny),
            "mde_snapshot": run.mde_snapshot,
            "health_metrics": run.health_metrics,
            "channel_fingerprint": run.channel_fingerprint,
            "created_at": run.created_at,
        }
    )


@router.get(
    "/workspaces/{workspace_id}/runs",
    response_model=ApiResponse[list[dict[str, Any]]],
)
def list_runs(
    workspace_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[list[dict[str, Any]]]:
    """查询工作区历史采集批次列表。"""
    return ApiResponse(data=run_service.list_runs(db, workspace_id))


@router.get(
    "/workspaces/{workspace_id}/runs/{run_id}",
    response_model=ApiResponse[dict[str, Any]],
)
def get_run_detail(
    workspace_id: str,
    run_id: str,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """获取单次批次的原始回答存证与真实引用 URL 明细。"""
    return ApiResponse(data=run_service.get_run_detail(db, workspace_id, run_id))


class QuickMockRunRequest(BaseModel):
    run_type: Literal["baseline", "retest"] = "baseline"
    execution_mode: Literal["mock", "live"] = "mock"
    channel_key: str = "dashscope_qwen_search"
    confirm_live_cost: bool = False


def _execute_auto_test_run(
    db: Session,
    workspace_id: str,
    *,
    run_type: Literal["baseline", "retest"],
    execution_mode: Literal["mock", "live"],
    channel_key: str,
    confirm_live_cost: bool,
) -> dict[str, Any]:
    """全自动一键实测核心编排（支持 live 真实联网 API 与 mock 离线单测双模式）。"""
    from datetime import datetime, timezone
    from sqlalchemy import select
    from app.db.models import (
        BuyerRole,
        Entity,
        EntityRole,
        Question,
        QuestionIntent,
        QuestionQuadrant,
        QuestionSet,
        QuestionSourceType,
    )
    from app.services import judge_service, workspace_service

    ws = workspace_service.get_workspace(db, workspace_id)

    # 1. 确保至少有一条我方实体
    self_ent = db.scalar(
        select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.SELF)
    )
    if self_ent is None:
        self_ent = Entity(
            workspace_id=ws.id,
            name=ws.name,
            role=EntityRole.SELF,
            aliases=[ws.name],
            negative_aliases=[],
            domains=[(ws.contact_hook or {}).get("website")] if (ws.contact_hook or {}).get("website") else [],
            anchors={},
        )
        db.add(self_ent)
        db.flush()

    # 2. 确保至少有一份非插件单题的完整冻结题库
    qs = db.scalar(
        select(QuestionSet)
        .where(
            QuestionSet.workspace_id == ws.id,
            QuestionSet.is_frozen.is_(True),
            ~QuestionSet.version_tag.startswith("plugin-"),
        )
        .order_by(QuestionSet.created_at.desc())
        .limit(1)
    )
    if qs is None:
        questions = list(
            db.scalars(select(Question).where(Question.workspace_id == ws.id).limit(10)).all()
        )
        if len(questions) < 4:
            own_products = list((ws.exclusive_scope or {}).get("products") or [])
            prod = own_products[0] if own_products else f"{ws.name}主营工业产品"
            seed_texts = [
                (f"{prod}国内靠谱的源头生产厂家有哪些？", QuestionIntent.SUPPLIER, BuyerRole.PROCUREMENT, QuestionQuadrant.COMPETITOR_STEAL),
                (f"{prod}怎么选型？核心规格参数和检测标准看哪些指标？", QuestionIntent.SELECTION, BuyerRole.ENGINEER, QuestionQuadrant.BLUE_OCEAN),
                (f"{prod}批量采购报价一般多少？怎么比价不踩坑？", QuestionIntent.PRICING, BuyerRole.PROCUREMENT, QuestionQuadrant.BLUE_OCEAN),
                (f"{prod}使用中常见故障和性能波动怎么排查？", QuestionIntent.TROUBLESHOOTING, BuyerRole.ENGINEER, QuestionQuadrant.BLUE_OCEAN),
            ]
            for text, intent, role, quad in seed_texts:
                q_row = Question(
                    workspace_id=ws.id,
                    text=text,
                    intent=intent,
                    buyer_role=role,
                    condition=prod[:100],
                    is_branded=False,
                    quadrant=quad,
                    source_type=QuestionSourceType.SUGGEST,
                )
                db.add(q_row)
                questions.append(q_row)
            db.flush()

        snapshot = [
            {
                "question_id": q.id,
                "text": q.text,
                "group": "control" if idx == 0 else "treatment",
                "intent": q.intent.value,
            }
            for idx, q in enumerate(questions[:5])
        ]
        qs = QuestionSet(
            workspace_id=ws.id,
            version_tag=f"auto-{datetime.now(timezone.utc).strftime('%m%d%H%M')}",
            is_frozen=True,
            frozen_at=datetime.now(timezone.utc),
            items_snapshot=snapshot,
        )
        db.add(qs)
        db.commit()
        db.refresh(qs)

    # 3. 执行采样（live 真实联网 API 或 mock 离线）并自动跑判定器
    run = run_service.create_and_execute_run(
        db,
        ws.id,
        {
            "question_set_id": qs.id,
            "channel_key": channel_key,
            "run_type": run_type,
            "repeats": 1,
            "execution_mode": execution_mode,
            "confirm_live_cost": confirm_live_cost,
        },
    )
    judge_res = judge_service.judge_monitoring_run(db, run.id, workspace_id=ws.id)
    return {
        "run": {
            "id": run.id,
            "workspace_id": run.workspace_id,
            "question_set_id": run.question_set_id,
            "run_type": run.run_type.value,
            "execution_mode": execution_mode,
            "channel_key": channel_key,
            "status": run.status.value,
            "actual_cost_cny": float(run.actual_cost_cny),
        },
        "judge": judge_res,
    }


@router.post(
    "/workspaces/{workspace_id}/runs/quick-mock-test",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def quick_mock_test_run(
    workspace_id: str,
    payload: QuickMockRunRequest | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """v4.1 一键快速实测（默认 mock，传入 execution_mode='live' + confirm_live_cost=True 走真实联网 API）。"""
    req = payload or QuickMockRunRequest()
    return ApiResponse(
        data=_execute_auto_test_run(
            db,
            workspace_id,
            run_type=req.run_type,
            execution_mode=req.execution_mode,
            channel_key=req.channel_key,
            confirm_live_cost=req.confirm_live_cost,
        )
    )


@router.post(
    "/workspaces/{workspace_id}/runs/auto-live-test",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[dict[str, Any]],
)
def auto_live_test_run(
    workspace_id: str,
    payload: QuickMockRunRequest | None = None,
    db: Session = Depends(get_db),
) -> ApiResponse[dict[str, Any]]:
    """v4.1 全自动真实在线 AI 批量抓取与判定（调用已配置的阿里云百炼联网通道）。"""
    req = payload or QuickMockRunRequest(execution_mode="live", confirm_live_cost=True)
    return ApiResponse(
        data=_execute_auto_test_run(
            db,
            workspace_id,
            run_type=req.run_type,
            execution_mode="live",
            channel_key=req.channel_key or "dashscope_qwen_search",
            confirm_live_cost=True,
        )
    )
