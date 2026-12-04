"""L1 档案库站长索引提交、主动推送与 AI 爬虫日志解析服务（从 directory_compiler.py 拆分）。"""

from __future__ import annotations

from datetime import date, datetime, timezone
import re
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import DirectoryPage
from app.generators.directory_artifacts import _default_index_submissions
from app.services import workspace_service


def update_index_submission(
    db: Session,
    workspace_id: str,
    *,
    platform_key: str,
    submitted: bool,
    get_status_fn: Any,
) -> dict[str, Any]:
    """更新指定站长平台的索引提交状态。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    page = db.scalar(select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id))
    if page is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="请先编译生成 L1 档案页后再登记索引提交状态",
            http_status=404,
        )

    valid_keys = {p.key for p in bundle.settings.directory.index_platforms}
    if platform_key not in valid_keys:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"未知索引提交平台 '{platform_key}'",
            http_status=400,
        )

    subs = _default_index_submissions(bundle, page.index_submissions)
    subs[platform_key]["submitted"] = submitted
    subs[platform_key]["submitted_at"] = (
        datetime.now(timezone.utc).isoformat() if submitted else None
    )
    page.index_submissions = subs
    db.commit()
    db.refresh(page)
    return get_status_fn(db, ws.id)


def push_directory_index_urls(
    db: Session,
    workspace_id: str,
    *,
    platform_key: str = "bing_indexnow",
    api_token: str = "",
    dry_run: bool = False,
    get_status_fn: Any,
) -> dict[str, Any]:
    """L1 破冷启动主动推送：向必应 IndexNow 或百度站长 API 主动推送档案页 URL 并回写提交状态。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    page = db.scalar(select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id))
    if page is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="请先编译生成 L1 档案页后再执行站长主动推送",
            http_status=404,
        )

    base_url = bundle.settings.directory.base_url.rstrip("/")
    page_url = f"{base_url}/{page.industry_slug}/{page.slug}/"
    host = urlparse(base_url).netloc

    if dry_run:
        status_payload = update_index_submission(
            db, ws.id, platform_key=platform_key, submitted=True, get_status_fn=get_status_fn
        )
        return {
            "platform_key": platform_key,
            "pushed_url": page_url,
            "dry_run": True,
            "http_status": 200,
            "message": f"离线演练推送成功，已标记 {platform_key} 为已提交",
            "directory_status": status_payload,
        }

    if not api_token.strip():
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"执行 {platform_key} 真实主动推送前请填写对应的站长 API Key / Token",
            http_status=400,
        )

    try:
        if platform_key == "bing_indexnow":
            resp = httpx.post(
                "https://api.indexnow.org/indexnow",
                json={"host": host, "key": api_token.strip(), "urlList": [page_url]},
                timeout=10.0,
            )
        elif platform_key == "baidu":
            resp = httpx.post(
                f"http://data.zz.baidu.com/urls?site={base_url}&token={api_token.strip()}",
                content=page_url.encode("utf-8"),
                headers={"Content-Type": "text/plain"},
                timeout=10.0,
            )
        else:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message=f"平台 '{platform_key}' 暂不支持 API 自动推送，请在站长后台手工提交后勾选登记",
                http_status=400,
            )
        ok = 200 <= resp.status_code < 300
        status_payload = (
            update_index_submission(
                db, ws.id, platform_key=platform_key, submitted=True, get_status_fn=get_status_fn
            )
            if ok
            else get_status_fn(db, ws.id)
        )
        return {
            "platform_key": platform_key,
            "pushed_url": page_url,
            "dry_run": False,
            "http_status": resp.status_code,
            "message": "主动推送成功" if ok else f"站长接口返回 HTTP {resp.status_code}：{resp.text[:160]}",
            "directory_status": status_payload,
        }
    except AppError:
        raise
    except Exception as exc:
        return {
            "platform_key": platform_key,
            "pushed_url": page_url,
            "dry_run": False,
            "http_status": 0,
            "message": f"推送网络异常：{exc}",
            "directory_status": get_status_fn(db, ws.id),
        }


def ingest_nginx_bot_hits(
    db: Session,
    workspace_id: str,
    log_lines: list[str],
) -> dict[str, Any]:
    """解析 Nginx 访问日志，按 ai_bot_user_agents.yaml 统计 AI 爬虫来访并写入 bot_hits_30d。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    page = db.scalar(select(DirectoryPage).where(DirectoryPage.workspace_id == ws.id))
    if page is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message="请先编译生成 L1 档案页后再导入爬虫日志",
            http_status=404,
        )

    ua_cfg = bundle.ai_bot_user_agents
    all_bots = [*ua_cfg.domestic_ai_and_search_bots, *ua_cfg.global_ai_bots]
    path_marker = f"/{page.industry_slug}/{page.slug}/"

    raw_existing = dict(page.bot_hits_30d or {})
    daily_hits: dict[str, dict[str, int]] = {}
    if isinstance(raw_existing.get("_daily"), dict):
        for d_key, bot_map in raw_existing["_daily"].items():
            if isinstance(bot_map, dict):
                daily_hits[str(d_key)] = {str(k): int(v) for k, v in bot_map.items()}

    hits: dict[str, Any] = {
        k: int(v) for k, v in raw_existing.items() if k != "_daily" and isinstance(v, (int, float))
    }

    nginx_date_re = re.compile(r"\[(\d{2})/([A-Za-z]{3})/(\d{4}):")
    iso_date_re = re.compile(r"(\d{4}-\d{2}-\d{2})")
    month_map = {
        "Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
        "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
        "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12",
    }
    today_str = date.today().isoformat()

    matched_lines = 0
    for line in log_lines:
        if path_marker not in line:
            continue
        low = line.lower()
        log_day = today_str
        m_ngx = nginx_date_re.search(line)
        if m_ngx and m_ngx.group(2) in month_map:
            log_day = f"{m_ngx.group(3)}-{month_map[m_ngx.group(2)]}-{m_ngx.group(1)}"
        else:
            m_iso = iso_date_re.search(line)
            if m_iso:
                log_day = m_iso.group(1)

        for bot in all_bots:
            if any(ua.lower() in low for ua in bot.ua_substrings):
                bot_label = f"{bot.name} ({bot.vendor})"
                hits[bot_label] = int(hits.get(bot_label, 0)) + 1
                day_bucket = daily_hits.setdefault(log_day, {})
                day_bucket[bot.name] = int(day_bucket.get(bot.name, 0)) + 1
                matched_lines += 1
                break

    total_hits = sum(int(v) for v in hits.values())
    persisted = {**hits, "_daily": daily_hits}
    page.bot_hits_30d = persisted
    db.commit()
    db.refresh(page)
    return {
        "workspace_id": ws.id,
        "path_marker": path_marker,
        "matched_lines": matched_lines,
        "total_bot_hits": total_hits,
        "bot_hits_30d": hits,
        "daily_bot_hits": daily_hits,
    }
