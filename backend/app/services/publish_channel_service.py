"""双轨内容分发服务：轨道 A（WordPress / 通用 Webhook 官网直发）与轨道 B（浏览器插件待发布任务队列）。"""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import urlparse
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.db.models import ActionLog, AssetStatus, GeneratedAsset
from app.services import action_service, workspace_service


def _mask_token(token: str) -> str:
    cleaned = (token or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 4:
        return "****"
    return f"****{cleaned[-4:]}"


def get_publish_channels(db: Session, workspace_id: str) -> dict[str, Any]:
    """获取工作区已配置的官网/资讯站直发通道（Token 脱敏返回）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    wl = dict(ws.whitelabel_config or {})
    raw_channels = list(wl.get("publish_channels") or [])
    masked = [
        {
            "id": str(ch.get("id") or ""),
            "channel_type": str(ch.get("channel_type") or "wordpress"),
            "name": str(ch.get("name") or ""),
            "endpoint_url": str(ch.get("endpoint_url") or ""),
            "auth_username": str(ch.get("auth_username") or ""),
            "auth_token_masked": _mask_token(str(ch.get("auth_token") or "")),
            "has_token": bool(str(ch.get("auth_token") or "").strip()),
            "default_status": str(ch.get("default_status") or "publish"),
        }
        for ch in raw_channels
        if isinstance(ch, dict)
    ]
    return {"workspace_id": ws.id, "channels": masked}


def save_publish_channels(
    db: Session,
    workspace_id: str,
    channels: list[dict[str, Any]],
) -> dict[str, Any]:
    """保存工作区官网/资讯站直发通道配置（存入 whitelabel_config，严守 21 表封顶）。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    wl = dict(ws.whitelabel_config or {})
    existing_by_id = {
        str(ch.get("id")): ch
        for ch in (wl.get("publish_channels") or [])
        if isinstance(ch, dict) and ch.get("id")
    }

    cleaned: list[dict[str, Any]] = []
    for item in channels:
        ch_type = str(item.get("channel_type") or "wordpress").strip().lower()
        if ch_type not in {"wordpress", "webhook"}:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message=f"不支持的直发通道类型 '{ch_type}'，仅支持 wordpress 或 webhook",
                http_status=400,
            )
        endpoint = str(item.get("endpoint_url") or "").strip()
        if not endpoint.lower().startswith(("http://", "https://")):
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="接口地址必须以 http:// 或 https:// 开头",
                http_status=400,
            )
        ch_id = str(item.get("id") or "").strip() or uuid.uuid4().hex[:12]
        raw_token = str(item.get("auth_token") or "").strip()
        prev_token = str((existing_by_id.get(ch_id) or {}).get("auth_token") or "")
        final_token = prev_token if (not raw_token or raw_token.startswith("****")) else raw_token

        cleaned.append(
            {
                "id": ch_id,
                "channel_type": ch_type,
                "name": str(item.get("name") or ("WordPress 官网" if ch_type == "wordpress" else "通用资讯站接口")).strip(),
                "endpoint_url": endpoint,
                "auth_username": str(item.get("auth_username") or "").strip(),
                "auth_token": final_token,
                "default_status": str(item.get("default_status") or "publish").strip() or "publish",
            }
        )

    wl["publish_channels"] = cleaned
    ws.whitelabel_config = wl
    db.commit()
    return get_publish_channels(db, ws.id)


def _extract_asset_publish_payload(asset: GeneratedAsset | None, fallback_title: str) -> dict[str, Any]:
    if asset is None:
        return {
            "title": fallback_title,
            "content_html": f"<article><h1>{fallback_title}</h1></article>",
            "content_markdown": f"# {fallback_title}",
            "seo_meta": {},
            "account_role": "official",
        }
    report = dict(asset.compliance_report or {})
    if asset.has_unconfirmed_placeholder or not bool(report.get("passed", False)) or asset.status not in {
        AssetStatus.READY,
        AssetStatus.PUBLISHED,
    }:
        reasons = report.get("blocked_reasons") or ["资产尚未通过合规闸门或含 [待确认] 未核验占位符"]
        raise AppError(
            code=ErrorCode.COMPLIANCE_BLOCKED,
            message=f"合规闸门硬拦截：请先通过合规安检再直发官网（{'；'.join(reasons)}）",
            http_status=400,
            data={"blocked_reasons": reasons},
        )
    return {
        "title": str(report.get("title") or fallback_title),
        "content_html": str(report.get("content_html") or ""),
        "content_markdown": str(report.get("content_markdown") or ""),
        "seo_meta": dict(report.get("seo_meta") or {}),
        "account_role": str(report.get("account_role") or "official"),
    }


def direct_publish_action_log(
    db: Session,
    workspace_id: str,
    action_log_id: str,
    *,
    channel_id: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """轨道 A：通过 WordPress REST API 或通用 Webhook 一键直发官网/资讯站，并自动回填台账 URL。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    log = db.scalar(
        select(ActionLog).where(ActionLog.id == action_log_id, ActionLog.workspace_id == ws.id)
    )
    if log is None:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"当前工作区中不存在待发布任务 '{action_log_id}'",
            http_status=404,
        )

    linked_asset = (
        db.scalar(
            select(GeneratedAsset).where(
                GeneratedAsset.id == log.asset_id,
                GeneratedAsset.workspace_id == ws.id,
            )
        )
        if log.asset_id
        else None
    )
    payload = _extract_asset_publish_payload(linked_asset, f"{ws.name} 技术文章")

    wl = dict(ws.whitelabel_config or {})
    channels = [ch for ch in (wl.get("publish_channels") or []) if isinstance(ch, dict)]
    target_ch = next((ch for ch in channels if channel_id and ch.get("id") == channel_id), None)
    if target_ch is None and channels:
        target_ch = channels[0]

    seo_meta = payload["seo_meta"]
    json_ld_block = ""
    if seo_meta.get("json_ld"):
        json_ld_str = (
            seo_meta["json_ld"]
            if isinstance(seo_meta["json_ld"], str)
            else json.dumps(seo_meta["json_ld"], ensure_ascii=False)
        )
        json_ld_block = f'\n<script type="application/ld+json">{json_ld_str}</script>'
    full_html = f"{payload['content_html']}{json_ld_block}"

    if dry_run:
        base = str((target_ch or {}).get("endpoint_url") or "") or str((ws.contact_hook or {}).get("website") or "")
        parsed = urlparse(base)
        if not parsed.scheme or not parsed.netloc:
            raise AppError(
                code=ErrorCode.VALIDATION_ERROR,
                message="演练直发也必须先配置真实通道地址或企业官网网址，严禁虚构域名",
                http_status=400,
            )
        origin = f"{parsed.scheme}://{parsed.netloc}"
        published_url = f"{origin}/articles/{log.id[:8]}"
        updated = action_service.update_action_log(
            db, ws.id, log.id, published_url=published_url, index_submitted=True
        )
        return {
            "dry_run": True,
            "channel_name": (target_ch or {}).get("name") or "离线演练通道",
            "published_url": published_url,
            "action_log": updated["action_log"],
            "hit_summary": updated["hit_summary"],
        }

    if target_ch is None:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message="请先在「轨道 A · 官网/资讯站直发配置」中保存至少一个 WordPress 或 Webhook 接口通道",
            http_status=400,
        )

    endpoint_url = str(target_ch.get("endpoint_url") or "").strip()
    ch_type = str(target_ch.get("channel_type") or "wordpress")
    username = str(target_ch.get("auth_username") or "").strip()
    token = str(target_ch.get("auth_token") or "").strip()

    headers: dict[str, str] = {"Content-Type": "application/json"}
    if ch_type == "wordpress" and username and token:
        b64 = base64.b64encode(f"{username}:{token}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {b64}"
    elif token:
        headers["Authorization"] = f"Bearer {token}"

    if ch_type == "wordpress":
        body = {
            "title": payload["title"],
            "content": full_html,
            "status": str(target_ch.get("default_status") or "publish"),
            "excerpt": str(seo_meta.get("description") or ""),
        }
    else:
        body = {
            "workspace_id": ws.id,
            "workspace_name": ws.name,
            "title": payload["title"],
            "content_html": full_html,
            "content_markdown": payload["content_markdown"],
            "seo_meta": seo_meta,
            "platform": log.platform,
        }

    try:
        resp = httpx.post(endpoint_url, json=body, headers=headers, timeout=15.0)
    except Exception as exc:
        raise AppError(
            code=ErrorCode.EXTERNAL_SERVICE_ERROR,
            message=f"直发请求网络异常：{exc}",
            http_status=502,
        ) from exc

    if not (200 <= resp.status_code < 300):
        raise AppError(
            code=ErrorCode.EXTERNAL_SERVICE_ERROR,
            message=f"官网接口返回 HTTP {resp.status_code}：{resp.text[:200]}",
            http_status=502,
        )

    try:
        resp_json = resp.json()
    except Exception:
        resp_json = {}

    returned_url = str(
        resp_json.get("published_url")
        or resp_json.get("link")
        or resp_json.get("url")
        or (resp_json.get("data") or {}).get("url")
        or ""
    ).strip()
    if not returned_url.lower().startswith(("http://", "https://")):
        raise AppError(
            code=ErrorCode.EXTERNAL_SERVICE_ERROR,
            message="接口直发成功但未返回有效文章 URL（需返回 link / url / published_url 字段），请手工回填网址",
            http_status=502,
        )

    updated = action_service.update_action_log(
        db, ws.id, log.id, published_url=returned_url, index_submitted=True
    )
    return {
        "dry_run": False,
        "channel_name": target_ch.get("name"),
        "published_url": returned_url,
        "action_log": updated["action_log"],
        "hit_summary": updated["hit_summary"],
    }


def get_extension_pending_tasks(db: Session, workspace_id: str) -> dict[str, Any]:
    """轨道 B：为 Chrome 插件提供当前工作区待发布工单队列与完整排版正文。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    pending_logs = list(
        db.scalars(
            select(ActionLog)
            .where(ActionLog.workspace_id == ws.id, ActionLog.published_url == "")
            .order_by(ActionLog.created_at.desc())
        ).all()
    )
    asset_ids = [log.asset_id for log in pending_logs if log.asset_id]
    asset_map: dict[str, GeneratedAsset] = {}
    if asset_ids:
        for asset in db.scalars(
            select(GeneratedAsset).where(
                GeneratedAsset.workspace_id == ws.id,
                GeneratedAsset.id.in_(asset_ids),
            )
        ).all():
            asset_map[asset.id] = asset

    tasks: list[dict[str, Any]] = []
    for log in pending_logs:
        asset = asset_map.get(log.asset_id) if log.asset_id else None
        report = dict(asset.compliance_report or {}) if asset else {}
        role = str(report.get("account_role") or "official")
        tasks.append(
            {
                "action_log_id": log.id,
                "platform": log.platform,
                "action_type": log.action_type,
                "asset_id": log.asset_id,
                "title": str(report.get("title") or f"{ws.name} 待发布稿件"),
                "content_html": str(report.get("content_html") or ""),
                "content_markdown": str(report.get("content_markdown") or ""),
                "recommended_account_role": "官方号" if role == "official" else "行业观察/科普号",
                "stagger_tip": "建议与同平台上一篇错峰间隔 ≥ 2 小时，人工核对标题与配图后点击发布。",
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
        )
    return {"workspace_id": ws.id, "workspace_name": ws.name, "tasks": tasks}
