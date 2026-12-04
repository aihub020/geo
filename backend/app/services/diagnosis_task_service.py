"""一键诊断后台任务编排：提交即返回 task_id，后台线程真实执行，前端轮询进度。

设计要点：
- 复用 full_diagnosis_service 的真实采集流水线，不另造平行引擎；
- 不使用任何离线模板/假数据兜底，失败如实标记 failed；
- 任务状态存放进程内存，风格与 run_async_service 的 AI 实测任务一致。
"""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.core.errors import AppError, ErrorCode
from app.services import diagnostic_probe_service, full_diagnosis_service, grab_order_report_service

_TASKS_LOCK = threading.Lock()
_DIAG_TASKS: dict[str, dict[str, Any]] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _update_task(task_id: str, **updates: Any) -> None:
    with _TASKS_LOCK:
        task = _DIAG_TASKS.get(task_id)
        if task is not None:
            task.update(updates)
            task["updated_at"] = _now_iso()


def get_full_diagnosis_task_status(task_id: str) -> dict[str, Any]:
    """查询一键诊断后台任务的真实阶段进度与最终结果。"""
    with _TASKS_LOCK:
        task = _DIAG_TASKS.get(task_id)
        if task is None:
            raise AppError(
                code=ErrorCode.RESOURCE_NOT_FOUND,
                message=f"未找到诊断任务 '{task_id}'，服务重启后内存任务会清空，请重新发起诊断",
                http_status=404,
            )
        return dict(task)


def start_full_diagnosis_task(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """创建并启动后台诊断任务，立即返回 task_id 供前端轮询真实进度。"""
    task_id = str(uuid.uuid4())
    task_state: dict[str, Any] = {
        "task_id": task_id,
        "workspace_id": payload.get("workspace_id"),
        "status": "running",
        "phase": "queued",
        "progress_pct": 0.0,
        "message": "任务已提交，正在排队",
        "result": None,
        "error": None,
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }
    with _TASKS_LOCK:
        _DIAG_TASKS[task_id] = task_state

    bind = db.get_bind()
    session_factory = sessionmaker(bind=bind, autoflush=False, autocommit=False, expire_on_commit=False)

    def _worker() -> None:
        with session_factory() as bg_db:
            try:
                def _on_progress(ev: dict[str, Any]) -> None:
                    _update_task(
                        task_id,
                        phase=str(ev.get("phase") or ""),
                        progress_pct=float(ev.get("progress_pct") or 0.0),
                        message=str(ev.get("message") or ""),
                    )

                summary = full_diagnosis_service.run_full_diagnosis(
                    bg_db,
                    company_name=str(payload.get("company_name") or ""),
                    website_url=str(payload.get("website_url") or ""),
                    main_products=payload.get("main_products"),
                    industry_label=str(payload.get("industry_label") or payload.get("target_customers") or ""),
                    industry_pack=str(payload.get("industry_pack") or "general_b2b"),
                    workspace_id=payload.get("workspace_id"),
                    enabled_platform_keys=payload.get("enabled_platform_keys"),
                    max_site_pages=int(payload.get("max_site_pages") or 20),
                    on_progress=_on_progress,
                )

                _update_task(task_id, phase="enrich", progress_pct=96.0, message="正在整理诊断报告")
                enriched = grab_order_report_service.enrich_diagnosis_with_grab_order_inputs(
                    bg_db,
                    summary,
                    target_customers=str(payload.get("target_customers") or payload.get("industry_label") or ""),
                    common_questions=payload.get("common_questions"),
                    excluded_orders=str(payload.get("excluded_orders") or ""),
                )

                if bool(payload.get("run_ai_probe")):
                    _update_task(task_id, phase="ai_probe", progress_pct=97.0, message="正在进行 AI 实测")
                    probe = diagnostic_probe_service.run_diagnostic_probe(
                        bg_db,
                        str(enriched.get("workspace_id") or ""),
                        confirm_live_cost=bool(payload.get("confirm_live_cost")),
                        max_questions=int(payload.get("probe_question_limit") or 3),
                        mode=str(payload.get("probe_mode") or "free"),
                    )
                    enriched = {**enriched, "ai_probe": probe}

                _update_task(
                    task_id,
                    status="completed",
                    phase="completed",
                    progress_pct=100.0,
                    message="诊断报告已生成",
                    workspace_id=str(enriched.get("workspace_id") or ""),
                    result=enriched,
                )
            except Exception as exc:  # noqa: BLE001 - 后台任务必须把真实异常如实记入任务状态
                _update_task(
                    task_id,
                    status="failed",
                    phase="failed",
                    message=f"诊断失败：{exc}",
                    error=str(exc),
                )

    thread = threading.Thread(target=_worker, name=f"geo-full-diagnosis-{task_id[:8]}", daemon=True)
    thread.start()
    return dict(task_state)
