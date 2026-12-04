"""考核题库快照（QuestionSet）冻结、校验、查询与删除服务。"""

from __future__ import annotations

from datetime import UTC, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import MonitoringRun, Question, QuestionSet
from app.metrics.quadrant import validate_question_set_design
from app.services import workspace_service

def _resolve_items_for_set(
    db: Session,
    workspace_id: str,
    raw_items: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """校验题库入库明细归属当前工作区并执行纯函数设计校验。"""
    workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    control_ratio_min = bundle.settings.design.control_ratio_min

    req_ids = [str(item.get("question_id") or "").strip() for item in raw_items]
    unique_ids = list(dict.fromkeys([qid for qid in req_ids if qid]))
    q_map: dict[str, Question] = {}
    if unique_ids:
        stmt = select(Question).where(
            Question.workspace_id == workspace_id,
            Question.id.in_(unique_ids),
        )
        for q in db.scalars(stmt).all():
            q_map[q.id] = q

    missing = [qid for qid in unique_ids if qid not in q_map]
    if missing:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"部分题目不存在或不属于当前工作区：{', '.join(missing[:5])}",
            http_status=404,
        )

    snapshot_items: list[dict[str, Any]] = []
    for item in raw_items:
        qid = str(item.get("question_id") or "").strip()
        q = q_map.get(qid)
        if q is None:
            snapshot_items.append({"question_id": qid, "group": item.get("group")})
            continue
        snapshot_items.append(
            {
                "question_id": q.id,
                "text": q.text,
                "group": str(item.get("group") or "").strip(),
                "is_branded": bool(q.is_branded),
                "intent": q.intent.value,
                "buyer_role": q.buyer_role.value,
                "quadrant": q.quadrant.value,
                "source_type": q.source_type.value,
                "cluster_id": q.cluster_id,
            }
        )

    validation = validate_question_set_design(
        items=snapshot_items,
        control_ratio_min=control_ratio_min,
    )
    return snapshot_items, validation


def validate_question_set_items(
    db: Session,
    workspace_id: str,
    raw_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """实时校验拟冻结题库的对照组比例、非品牌限制与意图分布。"""
    _, validation = _resolve_items_for_set(db, workspace_id, raw_items)
    return validation


def freeze_question_set(
    db: Session,
    workspace_id: str,
    version_tag: str,
    raw_items: list[dict[str, Any]],
) -> QuestionSet:
    """校验并冻结不可变考核题库快照（冻结后严禁任何修改或删除）。"""
    cleaned_tag = (version_tag or "").strip()
    if not cleaned_tag:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="题库版本标识（version_tag）不能为空",
            http_status=400,
        )

    dup_stmt = select(QuestionSet).where(
        QuestionSet.workspace_id == workspace_id,
        QuestionSet.version_tag == cleaned_tag,
    )
    if db.scalar(dup_stmt) is not None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"当前工作区已存在题库版本 '{cleaned_tag}'，请使用新版本号",
            http_status=400,
        )

    snapshot_items, validation = _resolve_items_for_set(db, workspace_id, raw_items)
    if not validation["is_valid"]:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="；".join(validation["errors"]),
            http_status=400,
            data=validation,
        )

    qs = QuestionSet(
        workspace_id=workspace_id,
        version_tag=cleaned_tag,
        is_frozen=True,
        frozen_at=datetime.now(timezone.utc),
        items_snapshot=snapshot_items,
    )
    db.add(qs)
    db.commit()
    db.refresh(qs)
    return qs


def list_question_sets(db: Session, workspace_id: str) -> list[QuestionSet]:
    """查询当前工作区全部考核题库版本。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = (
        select(QuestionSet)
        .where(QuestionSet.workspace_id == workspace_id)
        .order_by(QuestionSet.created_at.desc())
    )
    return list(db.scalars(stmt).all())


def delete_question_set(db: Session, workspace_id: str, question_set_id: str) -> None:
    """删除考核题库（若已冻结则在 Service 层与 ORM 钩子双层阻断）。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = select(QuestionSet).where(
        QuestionSet.id == question_set_id,
        QuestionSet.workspace_id == workspace_id,
    )
    qs = db.scalar(stmt)
    if qs is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区不存在题库版本 '{question_set_id}'",
            http_status=404,
        )
    if qs.is_frozen:
        raise AppError(
            code=ErrorCode.IMMUTABLE_RECORD_VIOLATION,
            message=f"题库版本 '{qs.version_tag}' 已冻结（is_frozen=True），严禁修改或删除",
            http_status=400,
        )
    db.delete(qs)
    db.commit()
