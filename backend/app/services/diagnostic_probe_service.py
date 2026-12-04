"""一键诊断内置 GEO 快检：真跑 AI 联网回答，产出可引用的原话与竞品名单。

为什么需要它：
- 旧版一键诊断只做公开检索（SEO 口径），库里 0 条 AI 回答、0 个引用，
  报告块 1/2 因此必然空白，蓝海词只能拿百度搜索充数；
- 本模块在“用户勾选同意”后，用已配置的通道对 2~3 个真实采购问题跑一轮联网问答，
  写入 AnswerRecord / Citation，再走既有判定器落 AnswerMention，
  并把 AI 提到的陌生同行登记为竞品实体。

两个入口（见 probe_channels）：
- 免费：完全不发起任何 AI 接口调用，只读已经采到的官网/公开平台信息，费用恒为 ¥0；
- 付费：才调用你 channels.yaml 里配置的付费通道，按配置单价计费。

边界：
- 只在调用方显式传入 confirm_live_cost=True 时执行，绝不静默发起付费调用；
- 通道缺 Key、预算拦截、网络失败、回答为空时，如实返回 failed/empty 与原因，不伪造数据。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.runtime_log import LEVEL_ERROR, LEVEL_INFO, LEVEL_WARN, record_event
from app.db.models import (
    AnswerRecord,
    Citation,
    Entity,
    EntityRole,
    MonitoringRunStatus,
    QuestionSet,
)
from app.services import judge_service, run_service, workspace_service
from app.services.probe_channels import (
    PROBE_MODE_FREE,
    PROBE_MODE_PAID,
    PROBE_MODES,
    channel_api_key_ready,
    channel_returns_citations,
    estimate_probe_cost,
    probe_options,
    resolve_probe_channel,
)
from app.services.probe_questions import pick_probe_questions, question_kind
from app.services.rival_names import dedupe_company_names, extract_rival_names, trim_company_name

__all__ = [
    "PROBE_MODE_FREE",
    "PROBE_MODE_PAID",
    "PROBE_MODES",
    "probe_options",
    "run_diagnostic_probe",
]


def _ensure_probe_question_set(db: Session, ws_id: str, questions: list[Any]) -> QuestionSet:
    """为快检冻结一份不可变题库快照（诊断样本，不做 A/B 分组考核）。"""
    tag = "诊断快检·" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    qs = QuestionSet(
        workspace_id=ws_id,
        version_tag=tag,
        is_frozen=True,
        frozen_at=datetime.now(timezone.utc),
        items_snapshot=[
            {
                "question_id": q.id,
                "text": q.text,
                "group": "explore",
                "is_branded": bool(q.is_branded),
                "intent": q.intent.value,
                "buyer_role": q.buyer_role.value,
                "quadrant": q.quadrant.value,
                "source_type": q.source_type.value,
                "cluster_id": q.cluster_id,
            }
            for q in questions
        ],
    )
    db.add(qs)
    db.commit()
    db.refresh(qs)
    return qs


def _register_discovered_competitors(db: Session, ws_id: str, names: list[str]) -> int:
    """把 AI 回答里排在我方之前的陌生同行登记为竞品实体，后续报告与复测可直接跟踪。"""
    existing = {
        e.name.strip() for e in db.scalars(select(Entity).where(Entity.workspace_id == ws_id)).all()
    }
    created = 0
    for name in names:
        clean = trim_company_name(name)
        if not clean or len(clean) > 40:
            continue
        # 同一家公司的全称/简称不重复登记
        if any(clean == e or clean in e or e in clean for e in existing):
            continue
        db.add(
            Entity(
                workspace_id=ws_id,
                name=clean[:128],
                role=EntityRole.COMPETITOR,
                aliases=[],
                negative_aliases=[],
                domains=[],
                anchors={"discovered_by": "grab_order_ai_probe"},
            )
        )
        existing.add(clean)
        created += 1
    if created:
        db.commit()
    return created


def _citation_gap_note(capable: bool, count: int) -> str:
    if not capable:
        return (
            "这条通道只回回答正文与编号角标，不回传引用页 URL（通常是非原生联网的兼容模式接口）；"
            "要看 AI 到底引了哪些网页，请在系统管理里把付费入口指到能回传引用的原生联网通道。"
        )
    if count == 0:
        return (
            "本轮走的是百炼原生联网通道，但这次回答没有回传引用网页："
            "多为模型直答未触发检索，或检索未带出可引用页面，报告不补造引用。"
        )
    return ""


def _emit(
    level: str,
    status: str,
    message: str,
    ws_id: str,
    mode: str,
    detail: dict[str, Any] | None = None,
) -> None:
    """实测的每一步都留一条运行事件，自查界面才能看出“这一步为什么没跑成”。"""
    record_event(
        level,
        "diagnostic_probe",
        f"probe:{status}",
        status=status,
        message=message,
        detail={"workspace_id": ws_id, "mode": mode, **(detail or {})},
    )


def run_diagnostic_probe(
    db: Session,
    workspace_id: str,
    *,
    confirm_live_cost: bool,
    max_questions: int = 3,
    mode: str = PROBE_MODE_FREE,
) -> dict[str, Any]:
    """一键诊断内的 GEO 快检：真实联网提问 -> 存证 -> 判定 -> 登记同行。"""
    probe_mode = mode if mode in PROBE_MODES else PROBE_MODE_FREE
    if probe_mode == PROBE_MODE_FREE:
        # 你定的规则：免费入口绝不调用 AI。这里直接返回，不选通道、不建 Run、不发任何请求。
        _emit(
            LEVEL_INFO,
            "public_only",
            "免费模式不调用任何 AI 接口，本次没有发起任何 AI 请求。",
            workspace_id,
            probe_mode,
        )
        return {
            "ran": False,
            "status": "public_only",
            "mode": probe_mode,
            "ai_called": False,
            "message": (
                "免费模式不调用 AI：本次没有发起任何 AI 请求，报告里的 AI 回答与引用区块会标为“未实测”；"
                "要看 AI 真实回答和被引用的网页，请切到付费入口。"
            ),
        }
    if not confirm_live_cost:
        _emit(LEVEL_INFO, "skipped", "未勾选真实联网实测，本次不发起 AI 调用。", workspace_id, probe_mode)
        return {
            "ran": False,
            "status": "skipped",
            "mode": probe_mode,
            "message": "未勾选「同步跑一轮真实 AI 联网实测」，本次报告不含 AI 回答数据。",
        }

    ws = workspace_service.get_workspace(db, workspace_id)
    products = list((ws.exclusive_scope or {}).get("products") or [])
    questions = pick_probe_questions(db, ws.id, products, limit=max_questions)
    if not questions:
        _emit(LEVEL_WARN, "no_question", "没有可用问题，也没有主推产品可生成样本问法。", workspace_id, probe_mode)
        return {
            "ran": False,
            "status": "no_question",
            "mode": probe_mode,
            "message": "没有找到可用的问题，也没有主推产品可生成样本问法，无法发起 AI 实测。",
        }

    channel = resolve_probe_channel(probe_mode)
    if channel is None:
        _emit(
            LEVEL_ERROR,
            "channel_missing",
            "付费入口在你的通道配置里找不到已启用的 API 通道。",
            workspace_id,
            probe_mode,
        )
        return {
            "ran": False,
            "status": "failed",
            "mode": probe_mode,
            "ai_called": False,
            "message": "付费入口在你的通道配置里找不到已启用的 API 通道，未发起任何调用；请到系统管理里启用一条通道后重试。",
        }
    if not channel_api_key_ready(channel):
        _emit(
            LEVEL_ERROR,
            "key_missing",
            f"通道「{channel.name}」缺少可用的 {channel.api_key_env or 'API Key'}。",
            workspace_id,
            probe_mode,
            {"channel_key": channel.channel_key},
        )
        return {
            "ran": False,
            "status": "failed",
            "mode": probe_mode,
            "ai_called": False,
            "message": f"通道「{channel.name}」缺少可用的 {channel.api_key_env or 'API Key'}，无法发起实测。",
        }

    estimated = estimate_probe_cost(probe_mode, len(questions))

    try:
        question_set = _ensure_probe_question_set(db, ws.id, questions)
        run = run_service.create_and_execute_run(
            db,
            ws.id,
            {
                "channel_key": channel.channel_key,
                "question_set_id": question_set.id,
                "run_type": "explore",
                "repeats": 1,
                "execution_mode": "live",
                "confirm_live_cost": True,
            },
        )
    except AppError as exc:
        _emit(LEVEL_ERROR, "failed", f"发起实测被拒绝：{exc.message}", ws.id, probe_mode, {"channel_key": channel.channel_key})
        return {"ran": False, "status": "failed", "mode": probe_mode, "message": str(exc.message)}
    except Exception as exc:  # noqa: BLE001 - 外部通道异常不拖垮整份诊断
        _emit(LEVEL_ERROR, "failed", f"发起实测异常：{exc}", ws.id, probe_mode, {"channel_key": channel.channel_key})
        return {
            "ran": False,
            "status": "failed",
            "mode": probe_mode,
            "message": f"AI 实测发起失败：{exc}",
        }

    if run.status == MonitoringRunStatus.BUDGET_REJECTED:
        _emit(
            LEVEL_WARN,
            "budget_rejected",
            f"付费实测被预算闸门拦截，预估 ¥{estimated:.4f}。",
            ws.id,
            probe_mode,
            {"run_id": run.id, "estimated_cost_cny": estimated},
        )
        return {
            "ran": False,
            "status": "budget_rejected",
            "mode": probe_mode,
            "run_id": run.id,
            "estimated_cost_cny": estimated,
            "message": (
                f"付费实测被预算闸门拦截：本轮预估 ¥{estimated:.4f}，超出本月剩余预算。"
                "可在「系统自查」里查看预算与通道状态，或改用免费入口。"
            ),
        }
    if run.status not in {MonitoringRunStatus.COMPLETED, MonitoringRunStatus.SUSPECTED_OUTAGE}:
        _emit(
            LEVEL_ERROR,
            "failed",
            f"实测未正常完成，通道状态：{run.status.value}。",
            ws.id,
            probe_mode,
            {"run_id": run.id},
        )
        return {
            "ran": False,
            "status": "failed",
            "mode": probe_mode,
            "run_id": run.id,
            "estimated_cost_cny": estimated,
            "message": f"AI 实测未正常完成（通道状态：{run.status.value}）。",
        }

    judged = judge_service.judge_monitoring_run(db, run.id, workspace_id=ws.id)

    # AI 原话里点名的同行往往还没入库，先扒名字再登记，否则块 1/块 2 的竞品对照会空成 0 家
    answer_texts = [
        str(r.answer_text or "")
        for r in db.scalars(select(AnswerRecord).where(AnswerRecord.run_id == run.id)).all()
    ]
    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == ws.id)).all())
    entity_dicts = [
        {
            "name": e.name,
            "aliases": list(e.aliases or []),
            "negative_aliases": list(e.negative_aliases or []),
        }
        for e in entities
    ]
    self_terms = {e.name for e in entities if e.role == EntityRole.SELF}
    candidates = [str(c["candidate_name"]) for c in (judged.get("discovered_competitors") or [])]
    candidates.extend(extract_rival_names(answer_texts, entity_dicts, self_terms))
    discovered = dedupe_company_names(candidates)[:8]

    created = _register_discovered_competitors(db, ws.id, discovered)
    if created:
        # 补登记实体后重跑判定，让竞品被提及记录落到 AnswerMention（只做规则匹配，无额外费用）
        judged = judge_service.judge_monitoring_run(db, run.id, workspace_id=ws.id)

    citation_count = len(
        db.scalars(
            select(Citation)
            .join(AnswerRecord, Citation.answer_record_id == AnswerRecord.id)
            .where(AnswerRecord.run_id == run.id)
        ).all()
    )
    citation_capable = channel_returns_citations(channel)

    result = {
        "ran": True,
        "status": "ok",
        "mode": probe_mode,
        "ai_called": True,
        "channel_key": channel.channel_key,
        "channel_name": channel.name,
        "model_id": channel.model_id,
        "run_id": run.id,
        "question_count": len(questions),
        "question_texts": [q.text for q in questions],
        "question_kinds": [{"text": q.text, "kind": question_kind(q)} for q in questions],
        "self_metrics": judged.get("self_metrics") or {},
        "discovered_competitors": discovered,
        "registered_competitors": created,
        "citation_capable": citation_capable,
        "citation_count": citation_count,
        "citation_note": _citation_gap_note(citation_capable, citation_count),
        "estimated_cost_cny": estimated,
        "actual_cost_cny": round(float(run.actual_cost_cny or 0.0), 4),
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "message": (
            f"已用「{channel.name}」联网实测 {len(questions)} 个真实采购问题，AI 回答原话已存证"
            + (f"，抓到 {citation_count} 条真实引用网页。" if citation_count else "。")
        ),
    }
    _emit(
        LEVEL_INFO,
        "ok",
        result["message"],
        ws.id,
        probe_mode,
        {
            "run_id": run.id,
            "channel_key": channel.channel_key,
            "citation_count": citation_count,
            "citation_capable": citation_capable,
            "actual_cost_cny": result["actual_cost_cny"],
        },
    )
    db.commit()
    return result