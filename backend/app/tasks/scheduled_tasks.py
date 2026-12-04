"""Huey 定时巡检与自动复测周期任务（基于 huey.periodic_task）。"""

from __future__ import annotations

import logging
from typing import Any

from huey import crontab
from sqlalchemy import select

from app.db.models import Workspace
from app.db.session import get_session_factory
from app.services import alert_webhook_service
from app.tasks.huey_app import huey

logger = logging.getLogger(__name__)


def execute_scheduled_patrol_all() -> dict[str, Any]:
    """扫描所有开启定时巡检的工作区，执行链接存活、掉线与错参预警推送。"""
    db = get_session_factory()()
    checked = 0
    alerted = 0
    try:
        workspaces = list(db.scalars(select(Workspace)).all())
        for ws in workspaces:
            cfg = dict((ws.whitelabel_config or {}).get("alert_webhook") or {})
            if not cfg.get("patrol_enabled"):
                continue
            try:
                res = alert_webhook_service.run_workspace_patrol_check(
                    db,
                    ws.id,
                    send_alert=True,
                    check_links=True,
                )
                checked += 1
                if res.get("alert_count", 0) > 0:
                    alerted += 1
            except Exception as exc:
                logger.warning("定时巡检工作区 %s 失败: %s", ws.id, exc)
        return {"checked_workspaces": checked, "alerted_workspaces": alerted}
    finally:
        db.close()


@huey.periodic_task(crontab(hour="8", minute="0"))
def daily_geo_patrol_task() -> dict[str, Any]:
    """每日早 8:00 自动执行 AI 排名掉线、已发链接存活与错参预警巡检。"""
    return execute_scheduled_patrol_all()
