"""C 端半自动校准与 0 成本手动粘贴/截图采集服务。

严格遵循 AGENTS.md 与 docs/SPEC.md 3.1 / 5.5 节：
1. 严禁自动登录或爬取 C 端网页；所有数据来自用户主动点击浏览器插件或工作台手动粘贴/截图；
2. 每轮默认从冻结题库均衡抽取 10 题（实验组 5 + 对照组 5）；
3. 回答与截图以 Append-only 存入 answer_records，引用规范化写入 citations，追问反哺入 questions；
4. 强制 workspace_id 多租户隔离与截图目录防路径穿越校验。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import REPO_ROOT, get_config_bundle, resolve_project_path
from app.core.errors import AppError, ErrorCode
from app.db.models import (
    AnswerRecord,
    Channel,
    Citation,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
    QuestionSet,
)
from app.metrics.sampling import evaluate_answer_validity
from app.providers.ai.probe_client import extract_domain
from app.services import question_service, run_service, workspace_service

_MAX_SCREENSHOT_BYTES = 10 * 1024 * 1024


def _resolve_consumer_channel(db: Session, platform_or_key: str) -> dict[str, Any]:
    """按 channel_key 或 provider（如 doubao_web）匹配已启用的 C 端校准通道。"""
    synced = run_service.sync_channels_from_config(db)
    needle = (platform_or_key or "").strip().lower()
    for ch in synced:
        if ch["kind"] != "consumer_manual" or not ch["is_active"]:
            continue
        if ch["channel_key"].lower() == needle or ch["provider"].lower() == needle:
            return ch
    raise AppError(
        code=ErrorCode.RESOURCE_NOT_FOUND,
        message=f"未找到已启用的 C 端校准通道 '{platform_or_key}'",
        http_status=404,
    )


def _select_balanced_questions(
    items_snapshot: list[dict[str, Any]],
    target_count: int,
) -> list[dict[str, Any]]:
    """按「实验组 50% + 对照组 50%」均衡抽取 C 端校准题，不足时由其余题目补齐。"""
    if not items_snapshot or target_count <= 0:
        return []
    limit = min(target_count, len(items_snapshot))

    treatment = [it for it in items_snapshot if it.get("group") == "treatment"]
    control = [it for it in items_snapshot if it.get("group") == "control"]
    explore = [it for it in items_snapshot if it.get("group") not in {"treatment", "control"}]

    half_t = limit // 2
    half_c = limit - half_t

    picked: list[dict[str, Any]] = []
    picked_ids: set[str] = set()

    for it in treatment[:half_t]:
        qid = str(it["question_id"])
        picked.append(it)
        picked_ids.add(qid)

    for it in control[:half_c]:
        qid = str(it["question_id"])
        if qid not in picked_ids:
            picked.append(it)
            picked_ids.add(qid)

    # 若某一分组数量不足，从剩余题池（优先非品牌题）补齐至 limit
    for pool in (treatment, control, explore):
        for it in pool:
            if len(picked) >= limit:
                return picked
            qid = str(it["question_id"])
            if qid not in picked_ids:
                picked.append(it)
                picked_ids.add(qid)

    return picked


def create_calibration_run(
    db: Session,
    workspace_id: str,
    question_set_id: str,
    platform: str,
    questions_count: int | None = None,
) -> MonitoringRun:
    """从冻结题库创建一轮 C 端校准任务表（默认 10 题，0 API 费用）。"""
    workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    target_count = int(questions_count or bundle.settings.calibration.questions_per_round)

    qs = db.scalar(
        select(QuestionSet).where(
            QuestionSet.id == question_set_id,
            QuestionSet.workspace_id == workspace_id,
        )
    )
    if qs is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区不存在题库版本 '{question_set_id}'",
            http_status=404,
        )
    if not qs.is_frozen:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="请先在「问题库」冻结考核题库，再发起 C 端校准任务",
            http_status=400,
        )

    ch_info = _resolve_consumer_channel(db, platform)
    selected_items = _select_balanced_questions(list(qs.items_snapshot or []), target_count)
    if not selected_items:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="所选冻结题库为空，无法生成校准任务",
            http_status=400,
        )

    selected_ids = [str(it["question_id"]) for it in selected_items]
    run = MonitoringRun(
        workspace_id=workspace_id,
        question_set_id=qs.id,
        run_type=MonitoringRunType.CALIBRATION,
        channel_id=ch_info["id"],
        repeats=1,
        status=MonitoringRunStatus.RUNNING,
        estimated_cost_cny=Decimal("0.0000"),
        actual_cost_cny=Decimal("0.0000"),
        mde_snapshot=None,
        health_metrics={
            "platform": ch_info["provider"],
            "channel_key": ch_info["channel_key"],
            "channel_name": ch_info["name"],
            "calibration_question_ids": selected_ids,
            "target_count": len(selected_ids),
            "captured_count": 0,
            "followup_added_total": 0,
        },
        channel_fingerprint=ch_info["fingerprint"],
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _detect_image_extension(raw_bytes: bytes) -> str | None:
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if len(raw_bytes) >= 12 and raw_bytes.startswith(b"RIFF") and raw_bytes[8:12] == b"WEBP":
        return "webp"
    return None


def _save_screenshot_base64(
    workspace_id: str,
    run_id: str,
    question_id: str,
    raw_b64: str,
) -> str:
    """校验图片魔数并保存至工作区隔离截图目录，返回安全文件名。"""
    cleaned = (raw_b64 or "").strip()
    if "," in cleaned and cleaned.lower().startswith("data:"):
        cleaned = cleaned.split(",", 1)[1].strip()
    if not cleaned:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="截图 base64 内容为空",
            http_status=400,
        )

    try:
        img_bytes = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"截图 base64 解码失败：{exc}",
            http_status=400,
        ) from exc

    if len(img_bytes) > _MAX_SCREENSHOT_BYTES:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="截图体积超过 10MB 上限",
            http_status=400,
        )

    ext = _detect_image_extension(img_bytes)
    if ext is None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="仅支持 PNG / JPG / WEBP 格式截图（魔数校验未通过）",
            http_status=400,
        )

    bundle = get_config_bundle()
    base_dir = resolve_project_path(bundle.settings.paths.screenshots_dir, base_root=REPO_ROOT)
    ws_dir = (base_dir / workspace_id).resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)

    filename = f"{run_id[:8]}_{question_id[:8]}_{uuid.uuid4().hex[:8]}.{ext}"
    target_path = (ws_dir / filename).resolve()
    if target_path.parent != ws_dir:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="非法的截图存储路径",
            http_status=400,
        )
    target_path.write_bytes(img_bytes)
    return filename


def resolve_screenshot_file(workspace_id: str, filename: str) -> Path:
    """严格防路径穿越并校验截图属于当前工作区目录。"""
    safe_name = Path(filename).name
    if not safe_name or safe_name != filename or ".." in filename or "/" in filename or "\\" in filename:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="非法的截图文件名",
            http_status=400,
        )

    bundle = get_config_bundle()
    base_dir = resolve_project_path(bundle.settings.paths.screenshots_dir, base_root=REPO_ROOT)
    ws_dir = (base_dir / workspace_id).resolve()
    target = (ws_dir / safe_name).resolve()
    if target.parent != ws_dir or not target.exists() or not target.is_file():
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="当前工作区下未找到指定校准截图",
            http_status=404,
        )
    return target


def capture_calibration_answer(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """接收插件或手动粘贴/截图上报，Append-only 落库并自动反哺追问。"""
    workspace_id = str(payload["workspace_id"])
    run_id = str(payload["run_id"])
    question_id = str(payload["question_id"])
    platform = str(payload["platform"])
    page_url = str(payload.get("page_url") or "").strip()
    answer_text = str(payload.get("answer_text") or "").strip()
    captured_at = str(payload.get("captured_at") or datetime.now(timezone.utc).isoformat())
    citations_in = payload.get("citations") or []
    followups_in = payload.get("followup_questions") or []
    screenshot_b64 = payload.get("screenshot_base64")

    workspace_service.get_workspace(db, workspace_id)

    run = db.scalar(
        select(MonitoringRun).where(
            MonitoringRun.id == run_id,
            MonitoringRun.workspace_id == workspace_id,
        )
    )
    if run is None or run.run_type != MonitoringRunType.CALIBRATION:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区不存在 C 端校准批次 '{run_id}'",
            http_status=404,
        )

    qs = db.get(QuestionSet, run.question_set_id)
    snapshot_ids = {str(it["question_id"]) for it in (qs.items_snapshot if qs else [])}
    if question_id not in snapshot_ids:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="该题目不属于当前校准批次关联的冻结题库",
            http_status=400,
        )

    screenshot_filename: str | None = None
    if screenshot_b64:
        screenshot_filename = _save_screenshot_base64(
            workspace_id, run_id, question_id, str(screenshot_b64)
        )

    existing_cnt = len(
        db.scalars(
            select(AnswerRecord.id).where(
                AnswerRecord.run_id == run_id,
                AnswerRecord.question_id == question_id,
                AnswerRecord.workspace_id == workspace_id,
            )
        ).all()
    )
    repeat_index = existing_cnt + 1

    bundle = get_config_bundle()
    is_valid, invalid_reason = evaluate_answer_validity(
        success=bool(answer_text),
        answer_text=answer_text,
        require_search=False,
        search_triggered=len(citations_in) > 0,
        is_question_in_frozen_set=True,
        fingerprint_matches=True,
        run_suspected_outage=False,
        min_answer_chars=bundle.settings.sampling.min_answer_chars,
        refusal_keywords=bundle.settings.sampling.refusal_keywords,
    )

    raw_payload = {
        "platform": platform,
        "captured_at": captured_at,
        "page_url": page_url,
        "citations": citations_in,
        "followup_questions": followups_in,
        "has_screenshot": screenshot_filename is not None,
    }
    digest = hashlib.sha256(
        json.dumps(
            {
                "platform": platform,
                "page_url": page_url,
                "answer_text": answer_text,
                "citations": citations_in,
                "captured_at": captured_at,
            },
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()

    record = AnswerRecord(
        workspace_id=workspace_id,
        run_id=run_id,
        question_id=question_id,
        repeat_index=repeat_index,
        request_payload={
            "mode": "consumer_manual",
            "platform": platform,
            "page_url": page_url,
        },
        raw_response_json=raw_payload,
        answer_text=answer_text,
        response_sha256=digest,
        search_triggered=len(citations_in) > 0,
        returned_model_version=platform,
        is_valid=is_valid,
        invalid_reason=invalid_reason,
        screenshot_path=screenshot_filename,
    )
    db.add(record)
    db.flush()

    url_rules = run_service._load_url_norm_rules()
    saved_citations = 0
    for item in citations_in:
        raw_u = str(item.get("url") or "").strip() if isinstance(item, dict) else str(item).strip()
        if not raw_u:
            continue
        db.add(
            Citation(
                workspace_id=workspace_id,
                answer_record_id=record.id,
                raw_url=raw_u,
                normalized_url=run_service.normalize_citation_url(raw_u, url_rules),
                final_url=None,
                domain=extract_domain(raw_u),
            )
        )
        saved_citations += 1

    followup_added = question_service.ingest_followup_questions(
        db, workspace_id, [str(f) for f in followups_in]
    )

    # 统计本批次打卡完成度
    hm = dict(run.health_metrics or {})
    target_ids = list(hm.get("calibration_question_ids") or [])
    captured_qids = set(
        db.scalars(
            select(AnswerRecord.question_id).where(
                AnswerRecord.run_id == run_id,
                AnswerRecord.workspace_id == workspace_id,
            )
        ).all()
    )
    covered_count = (
        len(captured_qids & set(target_ids)) if target_ids else len(captured_qids)
    )
    hm["captured_count"] = covered_count
    hm["followup_added_total"] = int(hm.get("followup_added_total") or 0) + followup_added
    run.health_metrics = hm

    if target_ids and covered_count >= len(target_ids):
        run.status = MonitoringRunStatus.COMPLETED

    db.commit()
    return {
        "answer_record_id": record.id,
        "workspace_id": workspace_id,
        "run_id": run_id,
        "question_id": question_id,
        "is_valid": is_valid,
        "invalid_reason": invalid_reason,
        "citation_count": saved_citations,
        "followup_added_count": followup_added,
        "screenshot_filename": screenshot_filename,
        "run_status": run.status.value,
        "captured_count": covered_count,
        "target_count": len(target_ids),
    }


def list_calibration_runs(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """查询当前工作区所有 C 端校准任务批次。"""
    workspace_service.get_workspace(db, workspace_id)
    stmt = (
        select(MonitoringRun, Channel, QuestionSet)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .join(QuestionSet, MonitoringRun.question_set_id == QuestionSet.id)
        .where(
            MonitoringRun.workspace_id == workspace_id,
            MonitoringRun.run_type == MonitoringRunType.CALIBRATION,
        )
        .order_by(MonitoringRun.created_at.desc())
    )
    rows = db.execute(stmt).all()
    items: list[dict[str, Any]] = []
    for run, ch, qs in rows:
        hm = run.health_metrics or {}
        params = ch.params_json or {}
        items.append(
            {
                "id": run.id,
                "workspace_id": run.workspace_id,
                "question_set_id": run.question_set_id,
                "question_set_version": qs.version_tag,
                "platform": hm.get("platform", ch.provider),
                "channel_name": hm.get("channel_name", params.get("name", ch.provider)),
                "status": run.status.value,
                "target_count": int(hm.get("target_count") or 0),
                "captured_count": int(hm.get("captured_count") or 0),
                "followup_added_total": int(hm.get("followup_added_total") or 0),
                "created_at": run.created_at,
            }
        )
    return items


def get_calibration_task_board(
    db: Session,
    workspace_id: str,
    run_id: str,
) -> dict[str, Any]:
    """获取指定 C 端校准任务的 10 题逐题打卡清单与最新存证摘要。"""
    workspace_service.get_workspace(db, workspace_id)
    row = db.execute(
        select(MonitoringRun, Channel, QuestionSet)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .join(QuestionSet, MonitoringRun.question_set_id == QuestionSet.id)
        .where(
            MonitoringRun.id == run_id,
            MonitoringRun.workspace_id == workspace_id,
            MonitoringRun.run_type == MonitoringRunType.CALIBRATION,
        )
    ).first()
    if row is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区不存在 C 端校准任务 '{run_id}'",
            http_status=404,
        )
    run, ch, qs = row
    hm = run.health_metrics or {}
    snapshot_map = {str(it["question_id"]): it for it in (qs.items_snapshot or [])}
    target_ids = list(hm.get("calibration_question_ids") or snapshot_map.keys())

    records = list(
        db.scalars(
            select(AnswerRecord)
            .where(
                AnswerRecord.run_id == run_id,
                AnswerRecord.workspace_id == workspace_id,
            )
            .order_by(AnswerRecord.created_at.desc())
        ).all()
    )
    records_by_qid: dict[str, list[AnswerRecord]] = {}
    for rec in records:
        records_by_qid.setdefault(rec.question_id, []).append(rec)

    latest_rec_ids = [recs[0].id for recs in records_by_qid.values() if recs]
    cites_by_rec: dict[str, list[dict[str, str]]] = {}
    if latest_rec_ids:
        for c in db.scalars(
            select(Citation).where(
                Citation.workspace_id == workspace_id,
                Citation.answer_record_id.in_(latest_rec_ids),
            )
        ).all():
            cites_by_rec.setdefault(c.answer_record_id, []).append(
                {"raw_url": c.raw_url, "domain": c.domain}
            )

    tasks: list[dict[str, Any]] = []
    for idx, qid in enumerate(target_ids, start=1):
        snap = snapshot_map.get(qid, {})
        recs = records_by_qid.get(qid, [])
        latest = recs[0] if recs else None
        tasks.append(
            {
                "order": idx,
                "question_id": qid,
                "text": snap.get("text", ""),
                "group": snap.get("group", "explore"),
                "intent": snap.get("intent", "selection"),
                "captured_count": len(recs),
                "is_captured": len(recs) > 0,
                "latest_is_valid": latest.is_valid if latest else None,
                "latest_answer_preview": (latest.answer_text[:180] if latest else ""),
                "latest_citations": cites_by_rec.get(latest.id, []) if latest else [],
                "latest_screenshot_filename": latest.screenshot_path if latest else None,
                "latest_captured_at": latest.created_at if latest else None,
            }
        )

    captured_count = sum(1 for t in tasks if t["is_captured"])
    return {
        "run": {
            "id": run.id,
            "workspace_id": run.workspace_id,
            "question_set_id": run.question_set_id,
            "question_set_version": qs.version_tag,
            "platform": hm.get("platform", ch.provider),
            "channel_name": hm.get("channel_name", ch.provider),
            "status": run.status.value,
            "target_count": len(tasks),
            "captured_count": captured_count,
            "followup_added_total": int(hm.get("followup_added_total") or 0),
            "created_at": run.created_at,
        },
        "tasks": tasks,
    }


def quick_capture_calibration_answer(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """插件免填 ID 一键真机入库：自动匹配/新建问题、自动复用/新建校准批次、入库存证并自动跑判定。"""
    from app.db.models import BuyerRole, Question, QuestionIntent, QuestionQuadrant, QuestionSourceType
    from app.services import judge_service

    workspace_id = str(payload["workspace_id"]).strip()
    platform = str(payload.get("platform") or "deepseek_web").strip()
    question_text = str(payload.get("question_text") or "").strip() or "网页真机实测提问"
    answer_text = str(payload.get("answer_text") or "").strip()
    citations_in = payload.get("citations") or []
    followups_in = payload.get("followup_questions") or []

    ws = workspace_service.get_workspace(db, workspace_id)

    # 1. 查找或新建对应问题
    q_obj = db.scalar(
        select(Question).where(
            Question.workspace_id == ws.id,
            Question.text == question_text,
        )
    )
    if q_obj is None:
        q_obj = Question(
            workspace_id=ws.id,
            text=question_text,
            intent=QuestionIntent.SELECTION,
            buyer_role=BuyerRole.PROCUREMENT,
            is_branded=(ws.name in question_text),
            quadrant=QuestionQuadrant.UNCLASSIFIED,
            source_type=QuestionSourceType.AI_FOLLOWUP,
        )
        db.add(q_obj)
        db.flush()

    # 2. 创建一条独立的不可变题库快照供该次真机校准关联（符合冻结题库规范）
    qs = QuestionSet(
        workspace_id=ws.id,
        version_tag=f"plugin-{datetime.now(timezone.utc).strftime('%m%d%H%M%S')}",
        is_frozen=True,
        frozen_at=datetime.now(timezone.utc),
        items_snapshot=[
            {
                "question_id": q_obj.id,
                "text": q_obj.text,
                "group": "explore",
                "intent": q_obj.intent.value,
            }
        ],
    )
    db.add(qs)
    db.flush()

    # 3. 复用标准 create_calibration_run 创建校准批次
    db.commit()
    db.refresh(qs)
    run = create_calibration_run(
        db=db,
        workspace_id=ws.id,
        question_set_id=qs.id,
        platform=platform,
        questions_count=1,
    )

    # 4. 复用标准 capture_calibration_answer 落库（含截图、URL 归因与追问反哺）
    capture_res = capture_calibration_answer(
        db,
        {
            "workspace_id": ws.id,
            "run_id": run.id,
            "question_id": q_obj.id,
            "platform": platform,
            "captured_at": payload.get("captured_at"),
            "page_url": payload.get("page_url"),
            "answer_text": answer_text,
            "citations": citations_in,
            "followup_questions": followups_in,
            "screenshot_base64": payload.get("screenshot_base64"),
        },
    )

    # 5. 自动触发判定器（让错参排雷与推荐率即时生效）
    try:
        judge_service.judge_monitoring_run(db, run.id, workspace_id=ws.id)
    except Exception:
        pass

    capture_res["question_text"] = q_obj.text
    capture_res["citation_count"] = len(citations_in)
    return capture_res


def capture_social_b2b_page(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """处理浏览器助手吸取的自媒体/B2B 页面（我方阵地证据 / 同行爆款靶子 / 评论痛点词）。"""
    import re
    from app.db.models import (
        AuditDimension,
        BuyerRole,
        Entity,
        EntityRole,
        PresenceAudit,
        Question,
        QuestionIntent,
        QuestionQuadrant,
        QuestionSourceType,
    )
    from app.metrics.quadrant import score_purchase_intent_funnel

    ws = workspace_service.get_workspace(db, str(payload["workspace_id"]))
    purpose = str(payload.get("purpose") or "self_evidence")
    platform = str(payload.get("platform") or "web_page")
    page_url = str(payload.get("page_url") or "").strip()
    title = str(payload.get("title") or "").strip()
    author = str(payload.get("author") or "").strip()
    body_text = str(payload.get("body_text") or "").strip()
    pain_points = [str(p).strip() for p in (payload.get("pain_points") or []) if str(p).strip()]

    audit_id: str | None = None
    entity_id: str | None = None
    pain_points_created = 0

    if purpose == "self_evidence":
        dim = AuditDimension.B2B if platform == "alibaba_1688" else AuditDimension.SOCIAL
        audit = PresenceAudit(
            workspace_id=ws.id,
            dimension=dim,
            target_url=page_url,
            issues_json=[],
            consistency_json={
                "source": "browser_extension",
                "platform": platform,
                "title": title,
                "author": author,
                "word_count": len(body_text),
                "excerpt": body_text[:600],
            },
            score=85.0,
        )
        db.add(audit)
        db.flush()
        audit_id = audit.id

    elif purpose == "competitor_target":
        comp_name = author or (title[:24] if title else "插件吸取同行")
        ent = db.scalar(
            select(Entity).where(
                Entity.workspace_id == ws.id,
                Entity.role == EntityRole.COMPETITOR,
                Entity.name == comp_name,
            )
        )
        word_count = len(body_text)
        faq_count = len(re.findall(r"[？?]", body_text))
        blind_spots: list[str] = []
        if not re.search(r"\d+(?:\.\d+)?\s*(?:mm|μm|℃|MPa|kg|t|%|kW|rpm)", body_text, re.I):
            blind_spots.append("正文缺少纯文字量化参数（我方可用参数对照表反超）")
        if not re.search(r"(?:寄样|样品|小试|打样)", body_text):
            blind_spots.append("缺少免费寄样/小试验证钩子")
        dissection = {
            "url": page_url,
            "platform": platform,
            "title": title,
            "word_count": word_count,
            "faq_count": faq_count,
            "blind_spots": blind_spots,
            "markdown_excerpt": body_text[:1200],
        }
        if ent is None:
            ent = Entity(
                workspace_id=ws.id,
                name=comp_name,
                role=EntityRole.COMPETITOR,
                aliases=[comp_name],
                negative_aliases=[],
                domains=[page_url] if page_url else [],
                anchors={"page_dissection": dissection},
            )
            db.add(ent)
            db.flush()
        else:
            anchors = dict(ent.anchors or {})
            anchors["page_dissection"] = dissection
            ent.anchors = anchors
            if page_url and page_url not in (ent.domains or []):
                ent.domains = [page_url, *(ent.domains or [])]
        entity_id = ent.id

    # 无论哪种模式，只要传了评论痛点词（或 purpose == buyer_pain_points），都反哺采购词库
    if purpose == "buyer_pain_points" or pain_points:
        existing_texts = {
            q.text for q in db.scalars(select(Question).where(Question.workspace_id == ws.id)).all()
        }
        for line in pain_points[:20]:
            if len(line) < 5 or line in existing_texts:
                continue
            funnel = score_purchase_intent_funnel(line)
            if funnel.get("tier") == "tier3_waste":
                continue
            existing_texts.add(line)
            db.add(
                Question(
                    workspace_id=ws.id,
                    text=line[:200],
                    intent=QuestionIntent.TROUBLESHOOTING if "故障" in line else QuestionIntent.SELECTION,
                    buyer_role=BuyerRole.PROCUREMENT,
                    condition=platform,
                    is_branded=False,
                    quadrant=QuestionQuadrant.BLUE_OCEAN,
                    source_type=QuestionSourceType.QA,
                )
            )
            pain_points_created += 1

    db.commit()
    return {
        "workspace_id": ws.id,
        "purpose": purpose,
        "platform": platform,
        "audit_id": audit_id,
        "entity_id": entity_id,
        "pain_points_created": pain_points_created,
    }
