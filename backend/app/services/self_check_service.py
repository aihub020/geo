"""系统自查：把“底层功能有没有启动、有没有失败”摊开给用户看，替掉界面上的空话。

为什么这样做：
- 用户明确要求：宁可没有数据，也不要乱说。所以要能区分三件事——
  ① 功能压根没启动（没装依赖 / 没配 Key / 本地容器没开）；
  ② 启动了但这次失败（有错误原文）；
  ③ 正常但这次真的没有数据（那就直说没有）。
- 本模块只做取证与汇总，判定口径集中在一处，前端只负责展示。

分层：
- checks：依赖与入口的当前状态（数据库、Key、免费/付费实测、采集引擎、文档解析、日志可写）；
- channels：每个通道的启用状态、是否要 Key、Key 是否就绪、是否回传引用、单价；
- budget / runs / data_health：预算、最近运行记录、库里数据量；
- events：最近运行事件与最近失败（来自 core.runtime_log）。
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.v1.health import probe_crawler_engines
from app.core.config import REPO_ROOT, get_config_bundle
from app.core.runtime_log import LEVEL_ERROR, LEVEL_WARN, LOG_DIR, log_file_path, recent_events, record_event
from app.db.models import (
    AnswerRecord,
    Citation,
    Entity,
    FactCard,
    MonitoringRun,
    Workspace,
)
from app.providers.ai.probe_client import load_dotenv_into_environ
from app.services import run_service
from app.services.probe_channels import (
    PROBE_MODE_FREE,
    PROBE_MODE_PAID,
    channel_api_key_ready,
    channel_returns_citations,
    probe_options,
)

__all__ = ["build_self_check"]

_STATE_LEVEL = {"ok": "ok", "not_started": "warn", "failed": "fail"}
# 这些状态代表“真的没跑成/被拦下”，才进 failures；普通 warn（如可选增强未启动）不算失败
_BAD_STATUS = {"fail", "failed", "budget_rejected", "no_question", "channel_missing", "key_missing"}


def _check(
    check_id: str,
    name: str,
    state: str,
    detail: str,
    fix: str = "",
    *,
    required: bool = True,
) -> dict[str, Any]:
    """一条自查项；required=False 的是可选增强能力，未启动不算故障。"""
    return {
        "id": check_id,
        "name": name,
        "state": state,
        "level": _STATE_LEVEL.get(state, "warn"),
        "required": required,
        "detail": detail,
        "fix": fix,
    }


def _count(db: Session, model: Any, conds: tuple[Any, ...] = ()) -> int:
    return int(db.scalar(select(func.count()).select_from(model).where(*conds)) or 0)


def _db_check(db: Session) -> dict[str, Any]:
    try:
        count = _count(db, Workspace)
    except Exception as exc:  # noqa: BLE001 - 自查必须把失败原因原样带出来
        return _check("database", "数据库读写", "failed", f"读取工作区失败：{exc}", "检查 data/geo.db 是否被占用或损坏")
    if count == 0:
        return _check("database", "数据库读写", "ok", "数据库可读写，目前 0 个工作区（还没创建过客户）")
    return _check("database", "数据库读写", "ok", f"数据库可读写，现有 {count} 个工作区")


def _llm_key_checks() -> list[dict[str, Any]]:
    load_dotenv_into_environ(REPO_ROOT / ".env")
    out: list[dict[str, Any]] = []
    for mode, label in ((PROBE_MODE_FREE, "免费入口"), (PROBE_MODE_PAID, "付费入口")):
        if mode == PROBE_MODE_FREE:
            # 免费入口不碰 AI，没有 Key/通道依赖，不能用“通道就绪”去判断它
            out.append(
                _check(
                    f"probe_{mode}",
                    label,
                    "ok",
                    "不调用任何 AI 接口；只读已采集的官网与公开平台信息，费用恒为 ¥0",
                )
            )
            continue
        try:
            opt = next(m for m in probe_options(3)["modes"] if m["mode"] == mode)
        except Exception as exc:  # noqa: BLE001
            out.append(_check(f"probe_{mode}", label, "failed", f"读取入口配置失败：{exc}", "检查 config/channels.yaml 是否可解析"))
            continue
        if not opt["available"]:
            out.append(
                _check(
                    f"probe_{mode}",
                    label,
                    "not_started" if not opt["channel_key"] else "failed",
                    opt["reason"] or "通道不可用",
                    "在 .env 填 DASHSCOPE_API_KEY，或检查 config/channels.yaml 里该通道的 api_key_env",
                )
            )
            continue
        cost = (
            "预估 ¥0（免费额度）"
            if opt["unit_cost_cny"] == 0
            else f"¥{opt['unit_cost_cny']:.4f}/题，3 题约 ¥{opt['estimated_cost_cny']:.4f}"
        )
        cite = "可回传 AI 引用网页" if opt["returns_citations"] else "只回回答正文，不回传引用页"
        out.append(
            _check(
                f"probe_{mode}",
                label,
                "ok",
                f"{opt['channel_name']}（{opt['model_id']}）｜{cost}｜{cite}",
                required=mode == PROBE_MODE_FREE,
            )
        )
    return out


def _engine_checks() -> list[dict[str, Any]]:
    try:
        engines = probe_crawler_engines()
    except Exception as exc:  # noqa: BLE001
        return [_check("engines", "采集与解析引擎", "failed", f"探测失败：{exc}", "看 data/logs/app.log 里的报错原文")]

    out: list[dict[str, Any]] = []
    traf = engines.get("trafilatura") or {}
    crawl4ai = engines.get("crawl4ai") or {}
    parser = engines.get("document_parser") or {}
    out.append(
        _check(
            "trafilatura",
            "正文抽取（trafilatura）",
            "ok" if traf.get("installed") else "not_started",
            "已安装，官网/公开页正文抽取可用" if traf.get("installed") else "未安装，官网抓取只能拿到原始 HTML",
            "pip install trafilatura",
        )
    )
    if not crawl4ai.get("installed"):
        out.append(_check("crawl4ai", "动态渲染抓取（crawl4ai）", "not_started", "未安装，依赖 JS 渲染的同行站点抓不到", "pip install crawl4ai 并装 chromium", required=False))
    elif not crawl4ai.get("chromium_ready"):
        out.append(_check("crawl4ai", "动态渲染抓取（crawl4ai）", "not_started", "库已装但 Chromium 内核未就绪，动态页抓取会失败", "python -m playwright install chromium", required=False))
    else:
        out.append(_check("crawl4ai", "动态渲染抓取（crawl4ai）", "ok", "库与 Chromium 内核均就绪"))
    out.append(
        _check(
            "document_parser",
            "文档/画册解析（pdfplumber + RapidOCR）",
            "ok" if parser.get("status") == "online" else "not_started",
            "PDF 与扫描件解析可用" if parser.get("status") == "online" else "解析组件未装齐，上传的画册/证照可能解析不出文字",
            "pip install pdfplumber rapidocr_onnxruntime",
            required=False,
        )
    )
    for key, name, hint in (
        ("searxng", "本地 SearXNG 搜索聚合", "docker compose up -d searxng（未启动时公开检索走内置多引擎）"),
        ("changedetection", "本地 changedetection 监控", "docker compose up -d changedetection（未启动时同行改版监控不可用）"),
        ("rsshub", "本地 RSSHub 订阅", "docker compose up -d rsshub（未启动时资讯订阅不可用）"),
    ):
        info = engines.get(key) or {}
        online = info.get("status") == "online"
        out.append(
            _check(
                key,
                name,
                "ok" if online else "not_started",
                "本地服务在线" if online else f"未启动或不可达（{info.get('error') or info.get('url') or ''}）".strip(),
                hint,
                required=False,
            )
        )
    return out


def _log_check() -> dict[str, Any]:
    probe_file = LOG_DIR / ".write_test"
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        probe_file.write_text("ok", encoding="utf-8")
        probe_file.unlink(missing_ok=True)
    except OSError as exc:
        return _check("log_writable", "运行日志落盘", "failed", f"日志目录不可写：{exc}", f"检查 {LOG_DIR} 的写权限")
    return _check("log_writable", "运行日志落盘", "ok", f"日志可写：{log_file_path()}")


def _channels() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for ch in get_config_bundle().channels.channels:
        rows.append(
            {
                "channel_key": ch.channel_key,
                "name": ch.name,
                "provider": ch.provider,
                "model_id": ch.model_id,
                "is_active": bool(ch.is_active),
                "api_key_env": ch.api_key_env or "",
                "api_key_ready": channel_api_key_ready(ch),
                "returns_citations": channel_returns_citations(ch),
                "unit_cost_cny": float(ch.estimated_unit_cost_cny or 0.0),
            }
        )
    return rows


def _budget(db: Session) -> dict[str, Any]:
    budgets: list[dict[str, Any]] = []
    total_budget = 0.0
    total_spent = 0.0
    for ws in db.scalars(select(Workspace)).all():
        try:
            summary = run_service.get_budget_summary(db, ws.id)
        except Exception as exc:  # noqa: BLE001
            budgets.append({"workspace_id": ws.id, "workspace_name": ws.name, "error": str(exc)[:120]})
            continue
        total_budget += summary["monthly_budget_cny"]
        total_spent += summary["monthly_spent_cny"]
        budgets.append(summary)
    return {
        "total_budget_cny": round(total_budget, 4),
        "total_spent_cny": round(total_spent, 4),
        "workspaces": budgets[:20],
    }


def _recent_runs(db: Session) -> list[dict[str, Any]]:
    runs = db.scalars(select(MonitoringRun).order_by(MonitoringRun.created_at.desc()).limit(10)).all()
    return [
        {
            "run_id": r.id,
            "workspace_id": r.workspace_id,
            "run_type": r.run_type.value if hasattr(r.run_type, "value") else str(r.run_type),
            "status": r.status.value if hasattr(r.status, "value") else str(r.status),
            "repeats": r.repeats,
            "estimated_cost_cny": float(r.estimated_cost_cny or 0.0),
            "actual_cost_cny": float(r.actual_cost_cny or 0.0),
            "created_at": r.created_at.isoformat() if r.created_at else "",
            "channel": r.channel_fingerprint[:12],
        }
        for r in runs
    ]


def _data_health(db: Session) -> dict[str, Any]:
    return {
        "workspaces": _count(db, Workspace),
        "answer_records": _count(db, AnswerRecord),
        "citations": _count(db, Citation),
        "monitoring_runs": _count(db, MonitoringRun),
        "fact_cards": _count(db, FactCard),
        "entities": _count(db, Entity),
    }


def _probe_mode(probe: dict[str, Any], channels: list[dict[str, Any]]) -> str:
    """那次实测到底走的是免费还是付费：记录里有就用，没有就按通道能力反推，推不出就空着。"""
    mode = str(probe.get("mode") or "")
    if mode:
        return mode
    capable = probe.get("citation_capable")
    if isinstance(capable, bool):
        return PROBE_MODE_PAID if capable else PROBE_MODE_FREE
    key = str(probe.get("channel_key") or "")
    for ch in channels:
        if ch["channel_key"] == key:
            return PROBE_MODE_PAID if ch["returns_citations"] else PROBE_MODE_FREE
    return ""


def _probe_history(db: Session, channels: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """最近的实测记录：直接从 monitoring_runs + channels + citations 正规表读取。"""
    from app.db.models import AnswerRecord, Channel, Citation, MonitoringRun

    run_rows = db.execute(
        select(MonitoringRun, Workspace.name, Channel)
        .join(Workspace, MonitoringRun.workspace_id == Workspace.id)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .order_by(MonitoringRun.created_at.desc())
        .limit(10)
    ).all()
    rows: list[dict[str, Any]] = []
    for run, ws_name, ch in run_rows:
        ch_params = dict(ch.params_json or {})
        ch_key = str(ch_params.get("channel_key") or ch.provider or "")
        ch_name = str(ch_params.get("name") or f"{ch.provider}/{ch.model_id}")
        cit_count = len(
            db.scalars(
                select(Citation.id)
                .join(AnswerRecord, Citation.answer_record_id == AnswerRecord.id)
                .where(AnswerRecord.run_id == run.id)
            ).all()
        )
        rows.append(
            {
                "workspace_id": run.workspace_id,
                "workspace_name": ws_name,
                "ran": run.status.value in {"completed", "suspected_outage"},
                "status": run.status.value,
                "mode": _probe_mode({"channel_key": ch_key}, channels),
                "channel_name": ch_name,
                "citation_count": cit_count,
                "actual_cost_cny": round(float(run.actual_cost_cny or 0.0), 4),
                "message": "",
                "finished_at": (run.updated_at or run.created_at).isoformat(),
            }
        )
    return rows


def build_self_check(db: Session) -> dict[str, Any]:
    """汇总一次自查结果；任何单项失败都写进 checks，不让整个接口挂掉。"""
    checks: list[dict[str, Any]] = [_db_check(db), _log_check()]
    try:
        checks.extend(_llm_key_checks())
    except Exception as exc:  # noqa: BLE001
        checks.append(_check("probe_options", "AI 实测入口", "failed", f"读取失败：{exc}", "看后台日志"))
    try:
        checks.extend(_engine_checks())
    except Exception as exc:  # noqa: BLE001
        checks.append(_check("engines", "采集与解析引擎", "failed", f"探测失败：{exc}", "看后台日志"))

    problems = [c for c in checks if c["level"] != "ok"]
    fails = [c for c in checks if c["level"] == "fail"]
    required_bad = [c for c in problems if c["required"]]
    optional_bad = [c for c in problems if not c["required"]]
    if required_bad:
        verdict = f"{len(required_bad)} 项关键能力不可用：" + "、".join(c["name"] for c in required_bad[:4])
    elif optional_bad:
        verdict = f"关键能力就绪；{len(optional_bad)} 项可选增强未启动（" + "、".join(c["name"] for c in optional_bad[:4]) + "）"
    else:
        verdict = "全部依赖就绪"
    channels = _channels()
    events = recent_events(30)
    failures = [e for e in events if e.get("level") == LEVEL_ERROR or e.get("status") in _BAD_STATUS]
    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "verdict": verdict,
        "summary": {
            "ok": len(checks) - len(problems),
            "warn": len(problems) - len(fails),
            "fail": len(fails),
            "required_unavailable": len(required_bad),
            "optional_not_started": len(optional_bad),
        },
        "checks": checks,
        "channels": channels,
        "budget": _budget(db),
        "recent_runs": _recent_runs(db),
        "data_health": _data_health(db),
        "probe_history": _probe_history(db, channels),
        "events": events,
        "failures": failures[:10],
    }
    record_event(
        LEVEL_ERROR if fails else (LEVEL_WARN if problems else "info"),
        "self_check",
        "build",
        status="fail" if fails else ("warn" if problems else "ok"),
        message=result["verdict"],
        detail={"ok": result["summary"]["ok"], "warn": result["summary"]["warn"], "fail": result["summary"]["fail"]},
    )
    return result