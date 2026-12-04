"""执行台账（action_logs）与发布 URL 引用命中追踪服务（T-17）。

硬红线：
1. 严守 21 表封顶，复用 action_logs / citations / generated_assets / questions / answer_records / monitoring_runs；
2. 强制 workspace_id 多租户硬隔离，严禁跨工作区查询或匹配；
3. 绑定资产发布时，未过合规闸门或含 [待确认] 的资产代码层硬拦截，合规 ready 资产回填真实 URL 后自动流转为 published；
4. 复用 app.judges.url_matcher 自动匹配 citations 引用命中，发布 URL 命中率唯一委托 app.metrics.visibility.compute_action_url_hit_rate 纯函数计算；
5. 严禁对 answer_records 执行任何 UPDATE / DELETE（Append-only）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    ActionLog,
    AnswerRecord,
    AssetStatus,
    Citation,
    Entity,
    GeneratedAsset,
    MonitoringRun,
    MonitoringRunStatus,
    Question,
)
from app.judges.url_matcher import match_citation_attribution
from app.metrics.visibility import compute_action_url_hit_rate
from app.services import action_helpers, run_service, workspace_service

get_action_ledger_meta = action_helpers.get_action_ledger_meta

_EXCLUDED_RUN_STATUSES = {
    MonitoringRunStatus.SUSPECTED_OUTAGE,
    MonitoringRunStatus.JUDGE_BUG_BLOCKED,
    MonitoringRunStatus.BUDGET_REJECTED,
}


def sync_workspace_citation_action_matches(db: Session, workspace_id: str) -> dict[str, Any]:
    """复用 url_matcher 扫描并刷新当前工作区全部 citations 对 action_logs 的引用命中归因。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    pack = bundle.industry_packs[ws.industry_pack]
    url_rules = run_service._load_url_norm_rules()

    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    entity_dicts = [
        {
            "id": e.id,
            "name": e.name,
            "role": e.role.value,
            "aliases": list(e.aliases or []),
            "negative_aliases": list(e.negative_aliases or []),
            "domains": list(e.domains or []),
        }
        for e in entities
    ]

    action_logs = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == ws.id)
            .order_by(ActionLog.published_at.desc())
        ).all()
    )
    action_dicts = [
        {"id": a.id, "published_url": a.published_url}
        for a in action_logs
        if (a.published_url or "").strip()
    ]

    citations = list(db.scalars(select(Citation).where(Citation.workspace_id == ws.id)).all())
    matched_count = 0
    updated_count = 0
    for cite in citations:
        attr_info = match_citation_attribution(
            raw_url=cite.raw_url,
            entities=entity_dicts,
            action_logs=action_dicts,
            pack=pack,
            url_rules=url_rules,
            final_url=cite.final_url,
            wechat_fingerprint=cite.wechat_fingerprint,
        )
        new_action_id = attr_info["matched_action_log_id"]
        if (
            cite.matched_action_log_id != new_action_id
            or cite.normalized_url != attr_info["normalized_url"]
            or cite.domain != attr_info["domain"]
            or cite.platform_type != attr_info["platform_type"]
            or cite.matched_entity_id != attr_info["matched_entity_id"]
        ):
            cite.normalized_url = attr_info["normalized_url"]
            cite.domain = attr_info["domain"]
            cite.platform_type = attr_info["platform_type"]
            cite.matched_entity_id = attr_info["matched_entity_id"]
            cite.matched_action_log_id = new_action_id
            updated_count += 1
        if new_action_id:
            matched_count += 1

    db.commit()
    hit_summary = compute_workspace_action_hit_summary(db, ws.id)
    return {
        "workspace_id": ws.id,
        "scanned_citations": len(citations),
        "matched_citations": matched_count,
        "updated_citations": updated_count,
        "hit_summary": hit_summary,
    }


def compute_workspace_action_hit_summary(db: Session, workspace_id: str) -> dict[str, Any]:
    """聚合工作区已发布执行台账与有效样本引用，委托 metrics.visibility 纯函数计算发布 URL 命中率。"""
    action_logs = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == workspace_id)
            .order_by(ActionLog.published_at.desc())
        ).all()
    )
    published_logs = [a for a in action_logs if (a.published_url or "").strip()]
    if not published_logs:
        return compute_action_url_hit_rate([], [])

    stmt = (
        select(Citation, AnswerRecord, MonitoringRun, Question)
        .join(AnswerRecord, Citation.answer_record_id == AnswerRecord.id)
        .join(MonitoringRun, AnswerRecord.run_id == MonitoringRun.id)
        .join(Question, AnswerRecord.question_id == Question.id)
        .where(
            Citation.workspace_id == workspace_id,
            AnswerRecord.workspace_id == workspace_id,
            MonitoringRun.workspace_id == workspace_id,
            AnswerRecord.is_valid.is_(True),
            Citation.matched_action_log_id.is_not(None),
        )
    )
    rows = db.execute(stmt).all()

    citation_inputs: list[dict[str, Any]] = []
    for cite, rec, run, q in rows:
        if run.status in _EXCLUDED_RUN_STATUSES:
            continue
        citation_inputs.append(
            {
                "citation_id": cite.id,
                "matched_action_log_id": cite.matched_action_log_id,
                "run_id": run.id,
                "question_id": q.id,
                "question_text": q.text,
                "raw_url": cite.raw_url,
                "normalized_url": cite.normalized_url,
                "domain": cite.domain,
                "captured_at": rec.created_at,
            }
        )

    action_inputs = [
        {"id": a.id, "published_url": a.published_url, "published_at": a.published_at}
        for a in published_logs
    ]
    return compute_action_url_hit_rate(action_inputs, citation_inputs, enforce_post_publish=True)


def list_workspace_action_logs(
    db: Session,
    workspace_id: str,
    *,
    action_type: str | None = None,
    platform: str | None = None,
    index_submitted: bool | None = None,
) -> dict[str, Any]:
    """按工作区隔离列出全部执行台账，并附带纯函数计算的发布 URL 引用命中率与 3/14/30 天收录进度。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    url_rules = run_service._load_url_norm_rules()
    action_type_labels = {
        item.key: item.label for item in bundle.settings.action_ledger.action_types
    }

    stmt = (
        select(ActionLog)
        .where(ActionLog.workspace_id == ws.id)
        .order_by(ActionLog.published_at.desc(), ActionLog.created_at.desc())
    )
    if action_type:
        stmt = stmt.where(ActionLog.action_type == action_type)
    if platform:
        stmt = stmt.where(ActionLog.platform == platform)
    if index_submitted is not None:
        stmt = stmt.where(ActionLog.index_submitted.is_(index_submitted))

    logs = list(db.scalars(stmt).all())

    asset_ids = list({log.asset_id for log in logs if log.asset_id})
    asset_map: dict[str, GeneratedAsset] = {}
    if asset_ids:
        for asset in db.scalars(
            select(GeneratedAsset).where(
                GeneratedAsset.workspace_id == ws.id,
                GeneratedAsset.id.in_(asset_ids),
            )
        ).all():
            asset_map[asset.id] = asset

    q_ids = list({qid for log in logs for qid in (log.question_ids or [])})
    question_map: dict[str, Question] = {}
    if q_ids:
        for q in db.scalars(
            select(Question).where(
                Question.workspace_id == ws.id,
                Question.id.in_(q_ids),
            )
        ).all():
            question_map[q.id] = q

    hit_summary = compute_workspace_action_hit_summary(db, ws.id)
    by_action = hit_summary.get("by_action") or {}

    serialized = [
        action_helpers.serialize_action_log(
            log,
            action_type_labels=action_type_labels,
            asset_map=asset_map,
            question_map=question_map,
            hit_info=by_action.get(log.id),
            url_rules=url_rules,
        )
        for log in logs
    ]

    pending_count = sum(1 for item in serialized if item["status"] == "pending")
    index_submitted_count = sum(1 for item in serialized if item["index_submitted"])

    return {
        "workspace_id": ws.id,
        "total_count": len(serialized),
        "pending_count": pending_count,
        "all_actions_count": hit_summary["total_actions"],
        "index_submitted_count": index_submitted_count,
        "hit_summary": {
            "total_actions": hit_summary["total_actions"],
            "hit_actions": hit_summary["hit_actions"],
            "action_url_hit_rate": hit_summary["action_url_hit_rate"],
            "total_post_publish_citation_hits": hit_summary["total_post_publish_citation_hits"],
            "total_pre_publish_citation_hits": hit_summary["total_pre_publish_citation_hits"],
        },
        "action_logs": serialized,
    }


def _validate_linked_asset_for_action(
    db: Session,
    workspace_id: str,
    asset_id: str | None,
    *,
    require_ready_gate: bool,
) -> GeneratedAsset | None:
    if not asset_id:
        return None
    linked_asset = db.scalar(
        select(GeneratedAsset).where(
            GeneratedAsset.id == asset_id,
            GeneratedAsset.workspace_id == workspace_id,
        )
    )
    if linked_asset is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在交付资产 '{asset_id}'",
            http_status=404,
        )
    if require_ready_gate:
        report = linked_asset.compliance_report or {}
        if (
            linked_asset.has_unconfirmed_placeholder
            or not bool(report.get("passed", False))
            or linked_asset.status not in {AssetStatus.READY, AssetStatus.PUBLISHED}
        ):
            reasons = report.get("blocked_reasons") or ["资产尚未通过合规闸门或含 [待确认] 未核验占位符"]
            raise AppError(
                code=ErrorCode.COMPLIANCE_BLOCKED,
                message=f"合规闸门硬拦截：资产未通过安检，禁止登记发布（原因：{'；'.join(reasons)}）",
                http_status=400,
                data={"blocked_reasons": reasons},
            )
    return linked_asset


def create_action_log(
    db: Session,
    workspace_id: str,
    *,
    action_type: str,
    published_url: str = "",
    platform: str,
    published_at: datetime | str | None = None,
    question_ids: list[str] | None = None,
    asset_id: str | None = None,
    index_submitted: bool = False,
) -> dict[str, Any]:
    """登记执行台账（允许 published_url 为空以创建待发布工单）；填入真实 URL 时校验合规并流转资产为 published。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    clean_type = action_helpers.validate_action_type(action_type)
    clean_url = action_helpers.validate_published_url(published_url, allow_empty=True)
    clean_platform = (platform or "").strip()
    if not clean_platform:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="请填写发布平台名称",
            http_status=400,
        )
    pub_dt = action_helpers.parse_published_at(published_at)
    valid_qids = action_helpers.validate_workspace_questions(db, ws.id, question_ids)
    is_published = bool(clean_url)
    linked_asset = _validate_linked_asset_for_action(
        db, ws.id, asset_id, require_ready_gate=is_published
    )

    log = ActionLog(
        workspace_id=ws.id,
        action_type=clean_type,
        published_url=clean_url,
        platform=clean_platform,
        published_at=pub_dt,
        question_ids=valid_qids,
        asset_id=linked_asset.id if linked_asset else None,
        index_submitted=bool(index_submitted) if is_published else False,
    )
    db.add(log)
    if is_published and linked_asset is not None and linked_asset.status == AssetStatus.READY:
        linked_asset.status = AssetStatus.PUBLISHED

    db.commit()
    db.refresh(log)

    if is_published:
        sync_workspace_citation_action_matches(db, ws.id)

    listed = list_workspace_action_logs(db, ws.id)
    created_item = next((item for item in listed["action_logs"] if item["id"] == log.id), None)
    return {
        "action_log": created_item,
        "asset_status": linked_asset.status.value if linked_asset else None,
        "hit_summary": listed["hit_summary"],
    }


def update_action_log(
    db: Session,
    workspace_id: str,
    action_log_id: str,
    *,
    action_type: str | None = None,
    published_url: str | None = None,
    platform: str | None = None,
    published_at: datetime | str | None = None,
    question_ids: list[str] | None = None,
    index_submitted: bool | None = None,
) -> dict[str, Any]:
    """更新执行台账（回填上线 URL、索引状态、平台、日期或关联问题）；URL 变化时自动流转资产并重扫引用命中。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    log = db.scalar(
        select(ActionLog).where(
            ActionLog.id == action_log_id,
            ActionLog.workspace_id == ws.id,
        )
    )
    if log is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在执行台账 '{action_log_id}'",
            http_status=404,
        )

    url_changed = False
    if action_type is not None:
        log.action_type = action_helpers.validate_action_type(action_type)
    if published_url is not None:
        new_url = action_helpers.validate_published_url(published_url, allow_empty=False)
        if new_url != log.published_url:
            log.published_url = new_url
            url_changed = True
            if published_at is None:
                log.published_at = datetime.now(timezone.utc)
            if log.asset_id:
                linked_asset = _validate_linked_asset_for_action(
                    db, ws.id, log.asset_id, require_ready_gate=True
                )
                if linked_asset is not None and linked_asset.status == AssetStatus.READY:
                    linked_asset.status = AssetStatus.PUBLISHED
    if platform is not None:
        clean_platform = platform.strip()
        if not clean_platform:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="发布平台名称不能为空",
                http_status=400,
            )
        log.platform = clean_platform
    if published_at is not None:
        log.published_at = action_helpers.parse_published_at(published_at)
    if question_ids is not None:
        log.question_ids = action_helpers.validate_workspace_questions(db, ws.id, question_ids)
    if index_submitted is not None:
        log.index_submitted = bool(index_submitted)

    db.commit()
    db.refresh(log)

    if url_changed:
        sync_workspace_citation_action_matches(db, ws.id)

    listed = list_workspace_action_logs(db, ws.id)
    updated_item = next((item for item in listed["action_logs"] if item["id"] == log.id), None)
    return {
        "action_log": updated_item,
        "hit_summary": listed["hit_summary"],
    }


def delete_action_log(db: Session, workspace_id: str, action_log_id: str) -> dict[str, Any]:
    """删除误录的执行台账，并清理其关联 citations 的命中归因。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    log = db.scalar(
        select(ActionLog).where(
            ActionLog.id == action_log_id,
            ActionLog.workspace_id == ws.id,
        )
    )
    if log is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在执行台账 '{action_log_id}'",
            http_status=404,
        )

    cites = list(
        db.scalars(
            select(Citation).where(
                Citation.workspace_id == ws.id,
                Citation.matched_action_log_id == log.id,
            )
        ).all()
    )
    for cite in cites:
        cite.matched_action_log_id = None

    db.delete(log)
    db.commit()

    sync_workspace_citation_action_matches(db, ws.id)
    return {"deleted_id": action_log_id, "workspace_id": ws.id}
