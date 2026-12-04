"""后台异步 AI 批量实测任务编排服务（逐题落库 + 实时进度轮询 + 自动判定）。"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import AppError, ErrorCode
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
from app.services import judge_service, run_service, workspace_service

_TASKS_LOCK = threading.Lock()
_RUN_TASKS: dict[str, dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_entity_and_frozen_qs(
    db: Session,
    workspace_id: str,
    question_set_id: str | None = None,
) -> QuestionSet:
    """确保工作区存在我方实体与可用的冻结题库。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    self_ent = db.scalar(
        select(Entity).where(Entity.workspace_id == ws.id, Entity.role == EntityRole.SELF)
    )
    if self_ent is None:
        website = (ws.contact_hook or {}).get("website")
        self_ent = Entity(
            workspace_id=ws.id,
            name=ws.name,
            role=EntityRole.SELF,
            aliases=[ws.name],
            negative_aliases=[],
            domains=[website] if website else [],
            anchors={},
        )
        db.add(self_ent)
        db.flush()

    qs: QuestionSet | None = None
    if question_set_id:
        qs = db.scalar(
            select(QuestionSet).where(
                QuestionSet.id == question_set_id,
                QuestionSet.workspace_id == ws.id,
            )
        )
    if qs is None:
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
    return qs


def execute_single_channel_live_run(
    db: Session,
    workspace_id: str,
    *,
    run_type: Literal["baseline", "retest"],
    channel_key: str,
    confirm_live_cost: bool,
    question_set_id: str | None = None,
    repeats: int = 1,
    on_progress: Any | None = None,
) -> dict[str, Any]:
    """执行单通道真实联网实测并自动触发判定与内容级引文归因。"""
    qs = _ensure_entity_and_frozen_qs(db, workspace_id, question_set_id)
    run = run_service.create_and_execute_run(
        db,
        workspace_id,
        {
            "question_set_id": qs.id,
            "channel_key": channel_key,
            "run_type": run_type,
            "repeats": max(1, int(repeats or 1)),
            "confirm_live_cost": confirm_live_cost,
        },
        on_progress=on_progress,
    )
    if on_progress:
        on_progress({"phase": "judging", "channel_key": channel_key, "run_id": run.id})
    judge_res = judge_service.judge_monitoring_run(db, run.id, workspace_id=workspace_id)
    return {
        "run": {
            "id": run.id,
            "workspace_id": run.workspace_id,
            "question_set_id": run.question_set_id,
            "run_type": run.run_type.value,
            "channel_key": channel_key,
            "status": run.status.value,
            "actual_cost_cny": float(run.actual_cost_cny),
        },
        "judge": judge_res,
    }


def _update_task(task_id: str, **updates: Any) -> None:
    with _TASKS_LOCK:
        task = _RUN_TASKS.get(task_id)
        if task is not None:
            task.update(updates)
            task["updated_at"] = _now_iso()


def get_run_task_status(workspace_id: str, task_id: str) -> dict[str, Any]:
    """查询后台异步批量实测任务的真实进度与结果。"""
    with _TASKS_LOCK:
        task = _RUN_TASKS.get(task_id)
        if task is None or task.get("workspace_id") != workspace_id:
            raise AppError(
                code=ErrorCode.RESOURCE_NOT_FOUND,
                message=f"未找到异步实测任务 '{task_id}'",
                http_status=404,
            )
        return dict(task)


def start_auto_live_test_task(
    db: Session,
    workspace_id: str,
    *,
    run_type: Literal["baseline", "retest"],
    channel_keys: list[str],
    confirm_live_cost: bool,
    question_set_id: str | None = None,
    repeats: int = 1,
) -> dict[str, Any]:
    """创建并启动后台异步多通道批量实测任务，立即返回 task_id 供前端轮询真实进度。"""
    if not confirm_live_cost:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="真实在线采集必须勾选费用确认（confirm_live_cost=true）后方可发起",
            http_status=400,
        )

    qs = _ensure_entity_and_frozen_qs(db, workspace_id, question_set_id)
    q_count = len(list(qs.items_snapshot or []))
    safe_repeats = max(1, int(repeats or 1))
    total_calls = q_count * safe_repeats * len(channel_keys)

    # 预先校验通道配置与预算（Fail-Closed，避免启动空任务）
    for ck in channel_keys:
        est = run_service.estimate_run(
            db,
            workspace_id=workspace_id,
            question_set_id=qs.id,
            channel_key=ck,
            repeats=safe_repeats,
        )
        if est["would_exceed_budget"]:
            raise AppError(
                code=ErrorCode.BUDGET_EXCEEDED,
                message=f"通道 {ck} 预估费用 ¥{est['estimated_cost_cny']:.4f} 超出剩余月预算 ¥{est['remaining_budget_cny']:.4f}",
                http_status=400,
            )

    task_id = str(uuid.uuid4())
    task_state: dict[str, Any] = {
        "task_id": task_id,
        "workspace_id": workspace_id,
        "question_set_id": qs.id,
        "channel_keys": list(channel_keys),
        "status": "running",
        "phase": "sampling",
        "total_calls": total_calls,
        "completed_calls": 0,
        "progress_pct": 0.0,
        "current_channel": channel_keys[0],
        "current_question": "",
        "completed_channels": 0,
        "failed_channels": 0,
        "total_actual_cost_cny": 0.0,
        "results": [],
        "errors": [],
        "discovered_competitors": [],
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    with _TASKS_LOCK:
        _RUN_TASKS[task_id] = task_state

    bind = db.get_bind()
    session_factory = sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)

    def _worker() -> None:
        results: list[dict[str, Any]] = []
        errors: list[dict[str, str]] = []
        discovered_acc: dict[str, dict[str, Any]] = {}
        total_cost = 0.0
        base_completed = 0

        for ch_idx, ck in enumerate(channel_keys):
            _update_task(task_id, current_channel=ck, phase="sampling")
            with session_factory() as bg_db:
                try:
                    def _on_prog(ev: dict[str, Any], _base: int = base_completed) -> None:
                        if ev.get("phase") == "judging":
                            _update_task(task_id, phase="judging", current_channel=ck)
                            return
                        done = _base + int(ev.get("completed_calls") or 0)
                        pct = round(min(99.0, (done / total_calls) * 100.0), 1) if total_calls else 100.0
                        _update_task(
                            task_id,
                            completed_calls=done,
                            progress_pct=pct,
                            current_channel=ck,
                            current_question=str(ev.get("current_question") or ""),
                            phase="sampling",
                        )

                    one = execute_single_channel_live_run(
                        bg_db,
                        workspace_id,
                        run_type=run_type,
                        channel_key=ck,
                        confirm_live_cost=True,
                        question_set_id=qs.id,
                        repeats=safe_repeats,
                        on_progress=_on_prog,
                    )
                    results.append(one)
                    total_cost += float((one.get("run") or {}).get("actual_cost_cny") or 0.0)
                    for cand in (one.get("judge") or {}).get("discovered_competitors") or []:
                        cname = str(cand.get("candidate_name") or "")
                        if not cname:
                            continue
                        prev = discovered_acc.get(cname)
                        if prev is None:
                            discovered_acc[cname] = dict(cand)
                        else:
                            prev["appearances"] = int(prev.get("appearances") or 0) + int(cand.get("appearances") or 1)
                            prev["best_rank"] = min(int(prev.get("best_rank") or 99), int(cand.get("best_rank") or 99))
                except Exception as exc:  # noqa: BLE001
                    errors.append({"channel_key": ck, "error": str(exc)})
                finally:
                    base_completed = (ch_idx + 1) * q_count * safe_repeats
                    _update_task(
                        task_id,
                        completed_calls=min(total_calls, base_completed),
                        completed_channels=len(results),
                        failed_channels=len(errors),
                        total_actual_cost_cny=round(total_cost, 4),
                        results=results,
                        errors=errors,
                    )

        final_status = "completed" if results or not errors else "failed"
        _update_task(
            task_id,
            status=final_status,
            phase="completed" if final_status == "completed" else "failed",
            completed_calls=total_calls,
            progress_pct=100.0,
            completed_channels=len(results),
            failed_channels=len(errors),
            total_actual_cost_cny=round(total_cost, 4),
            results=results,
            errors=errors,
            discovered_competitors=sorted(
                discovered_acc.values(),
                key=lambda x: (-int(x.get("appearances") or 0), int(x.get("best_rank") or 99)),
            ),
        )

    thread = threading.Thread(target=_worker, name=f"geo-live-run-{task_id[:8]}", daemon=True)
    thread.start()
    return dict(task_state)
