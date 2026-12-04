"""定时巡检与群机器人主动预警服务（支持企业微信 / 钉钉 / 飞书 Webhook，零新增表）。

配置持久化于 Workspace.whitelabel_config["alert_webhook"]，严守 21 张表上限。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    ActionLog,
    MonitoringRun,
    MonitoringRunStatus,
    MonitoringRunType,
)
from app.services import judge_service, metrics_service, workspace_service

_DEFAULT_WEBHOOK_CFG: dict[str, Any] = {
    "webhook_url": "",
    "bot_type": "auto",
    "patrol_enabled": False,
    "auto_retest_enabled": False,
    "patrol_hour": 8,
    "drop_threshold_pct": 15.0,
    "last_patrol_at": None,
    "last_alert_summary": "",
}


def detect_bot_type(webhook_url: str, explicit_type: str = "auto") -> str:
    if explicit_type in {"wecom", "dingtalk", "feishu"}:
        return explicit_type
    lower = (webhook_url or "").lower()
    if "qyapi.weixin.qq.com" in lower:
        return "wecom"
    if "oapi.dingtalk.com" in lower:
        return "dingtalk"
    if "open.feishu.cn" in lower or "open.larksuite.com" in lower:
        return "feishu"
    return "wecom"


def build_webhook_payload(bot_type: str, title: str, lines: list[str]) -> dict[str, Any]:
    """按企业微信 / 钉钉 / 飞书群机器人标准格式组装大白话预警消息体。"""
    body_text = "\n".join([f"【{title}】", *lines])
    if bot_type == "dingtalk":
        return {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": f"### {title}\n\n" + "\n\n".join(f"- {l}" for l in lines)},
        }
    if bot_type == "feishu":
        return {
            "msgtype": "text",
            "msg_type": "text",
            "content": {"text": body_text},
        }
    # 默认企业微信 markdown
    return {
        "msgtype": "markdown",
        "markdown": {"content": f"**{title}**\n" + "\n".join(f"> {l}" for l in lines)},
    }


def send_webhook_alert(
    webhook_url: str,
    title: str,
    lines: list[str],
    *,
    bot_type: str = "auto",
    http_client: Any = None,
) -> dict[str, Any]:
    """发送群机器人预警（支持单测注入 http_client）。"""
    url = (webhook_url or "").strip()
    if not url:
        return {"sent": False, "reason": "未配置群机器人 Webhook 地址"}
    resolved_type = detect_bot_type(url, bot_type)
    payload = build_webhook_payload(resolved_type, title, lines)
    try:
        if http_client is not None:
            resp = http_client.post(url, json=payload, timeout=8.0)
        else:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(url, json=payload)
        ok = 200 <= int(resp.status_code) < 300
        return {
            "sent": ok,
            "bot_type": resolved_type,
            "status_code": int(resp.status_code),
            "reason": "" if ok else f"Webhook 返回状态码 {resp.status_code}",
        }
    except Exception as exc:
        return {"sent": False, "bot_type": resolved_type, "reason": f"推送失败：{exc}"}


def get_alert_webhook_config(db: Session, workspace_id: str) -> dict[str, Any]:
    ws = workspace_service.get_workspace(db, workspace_id)
    saved = dict((ws.whitelabel_config or {}).get("alert_webhook") or {})
    return {**_DEFAULT_WEBHOOK_CFG, **saved, "workspace_id": ws.id}


def update_alert_webhook_config(
    db: Session,
    workspace_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    ws = workspace_service.get_workspace(db, workspace_id)
    wl = dict(ws.whitelabel_config or {})
    curr = {**_DEFAULT_WEBHOOK_CFG, **dict(wl.get("alert_webhook") or {})}
    for key in ("webhook_url", "bot_type", "patrol_enabled", "auto_retest_enabled", "patrol_hour", "drop_threshold_pct"):
        if key in updates and updates[key] is not None:
            curr[key] = updates[key]
    wl["alert_webhook"] = curr
    ws.whitelabel_config = wl
    db.commit()
    db.refresh(ws)
    return {**curr, "workspace_id": ws.id}


def check_published_links_liveness(
    db: Session,
    workspace_id: str,
    *,
    http_client: Any = None,
    max_links: int = 12,
) -> list[dict[str, Any]]:
    """检查工作区已发外链是否失效（404/410/超时）。"""
    logs = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == workspace_id)
            .order_by(ActionLog.published_at.desc())
            .limit(max_links)
        ).all()
    )
    broken: list[dict[str, Any]] = []
    for log in logs:
        url = (log.published_url or "").strip()
        if not url.startswith("http"):
            continue
        try:
            if http_client is not None:
                resp = http_client.get(url, timeout=6.0)
            else:
                with httpx.Client(timeout=6.0, follow_redirects=True) as client:
                    resp = client.get(url)
            if int(resp.status_code) >= 400:
                broken.append(
                    {
                        "action_log_id": log.id,
                        "platform": log.platform,
                        "url": url,
                        "status_code": int(resp.status_code),
                    }
                )
        except Exception as exc:
            broken.append(
                {
                    "action_log_id": log.id,
                    "platform": log.platform,
                    "url": url,
                    "status_code": 0,
                    "error": str(exc)[:120],
                }
            )
    return broken


def run_workspace_patrol_check(
    db: Session,
    workspace_id: str,
    *,
    send_alert: bool = True,
    check_links: bool = True,
    http_client: Any = None,
) -> dict[str, Any]:
    """执行一次巡检：检测排名明显掉线 + 已发高权重链接失踪 + AI 说错我方参数。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = get_alert_webhook_config(db, ws.id)
    drop_thresh = float(cfg.get("drop_threshold_pct") or 15.0)

    alerts: list[dict[str, str]] = []

    # 1. 检测最近两轮已完成实测的提及率/推荐率掉线
    recent_runs = list(
        db.scalars(
            select(MonitoringRun)
            .where(
                MonitoringRun.workspace_id == ws.id,
                MonitoringRun.status == MonitoringRunStatus.COMPLETED,
                MonitoringRun.run_type != MonitoringRunType.CALIBRATION,
            )
            .order_by(MonitoringRun.created_at.desc())
            .limit(2)
        ).all()
    )
    if len(recent_runs) >= 2:
        latest_ov = metrics_service.get_workspace_metrics_overview(db, ws.id, run_id=recent_runs[0].id)
        prev_ov = metrics_service.get_workspace_metrics_overview(db, ws.id, run_id=recent_runs[1].id)
        latest_m = float((latest_ov.get("self_metrics") or {}).get("mention_rate") or 0.0) * 100
        prev_m = float((prev_ov.get("self_metrics") or {}).get("mention_rate") or 0.0) * 100
        drop = round(prev_m - latest_m, 1)
        if drop >= drop_thresh:
            alerts.append(
                {
                    "type": "ranking_drop",
                    "message": f"AI 提及率明显掉线：由上一轮 {prev_m:.1f}% 降至 {latest_m:.1f}%（下降 {drop:.1f}%），建议立刻复核竞品动态并补发新证据。",
                }
            )

    # 2. 检测 AI 说错我方参数（幻觉/错参）
    hallucinations = judge_service.list_workspace_hallucinations(db, ws.id)
    if hallucinations:
        sample_q = hallucinations[0].get("question_text") or "核心采购问题"
        alerts.append(
            {
                "type": "hallucination",
                "message": f"检出 {len(hallucinations)} 条 AI 说错我方参数/负面风险（如「{sample_q}」），请尽快进入「5. AI 排名与纠错监测」发起清理申诉。",
            }
        )

    # 3. 检测已发外链存活状态
    broken_links = (
        check_published_links_liveness(db, ws.id, http_client=http_client) if check_links else []
    )
    if broken_links:
        first = broken_links[0]
        alerts.append(
            {
                "type": "broken_links",
                "message": f"发现 {len(broken_links)} 条已发布参考网页失效/无法打开（例如 {first['platform']}：{first['url']}），可能导致 AI 失去引用来源。",
            }
        )

    push_result: dict[str, Any] = {"sent": False, "reason": "本次巡检无异常预警"}
    if alerts and send_alert and cfg.get("webhook_url"):
        push_result = send_webhook_alert(
            webhook_url=str(cfg["webhook_url"]),
            title=f"GEO 监测预警 · {ws.name}",
            lines=[a["message"] for a in alerts],
            bot_type=str(cfg.get("bot_type") or "auto"),
            http_client=http_client,
        )

    # 回写最近巡检时间
    wl = dict(ws.whitelabel_config or {})
    alert_cfg = {**_DEFAULT_WEBHOOK_CFG, **dict(wl.get("alert_webhook") or {})}
    alert_cfg["last_patrol_at"] = datetime.now(timezone.utc).isoformat()
    alert_cfg["last_alert_summary"] = (
        f"触发 {len(alerts)} 条预警" if alerts else "巡检正常，无异常预警"
    )
    wl["alert_webhook"] = alert_cfg
    ws.whitelabel_config = wl
    db.commit()

    return {
        "workspace_id": ws.id,
        "checked_at": alert_cfg["last_patrol_at"],
        "alert_count": len(alerts),
        "alerts": alerts,
        "broken_links": broken_links,
        "webhook_push": push_result,
    }
