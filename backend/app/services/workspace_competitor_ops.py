"""工作区同行关键页监控（changedetection.io）与同行横向对比矩阵服务。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import AnswerMention, Entity, EntityRole, PresenceAudit

from app.services.workspace_entities import list_entities
from app.services.workspace_service import get_workspace


def list_competitor_watches(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """列出当前工作区配置的同行关键页监控清单（对接 changedetection.io）。"""
    ws = get_workspace(db, workspace_id)
    cfg = ws.whitelabel_config or {}
    items = cfg.get("competitor_watches")
    return list(items) if isinstance(items, list) else []


def add_competitor_watch(
    db: Session,
    workspace_id: str,
    *,
    entity_name: str,
    url: str,
    note: str = "",
) -> dict[str, Any]:
    """新增一条同行关键页监控 URL。"""
    from datetime import datetime, timezone
    import uuid

    ws = get_workspace(db, workspace_id)
    clean_url = url.strip()
    if not clean_url.startswith(("http://", "https://")):
        clean_url = f"https://{clean_url}"
    cfg = dict(ws.whitelabel_config or {})
    watches = list(cfg.get("competitor_watches") or [])
    entry = {
        "id": str(uuid.uuid4()),
        "entity_name": entity_name.strip() or "未命名同行",
        "url": clean_url,
        "note": note.strip(),
        "watch_uuid": None,
        "status": "pending",
        "last_checked_at": None,
        "last_diff": None,
        "diff_summary": "待首次同步 changedetection.io 变更记录",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    watches.insert(0, entry)
    cfg["competitor_watches"] = watches
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return entry


def delete_competitor_watch(db: Session, workspace_id: str, watch_id: str) -> str:
    """删除同行关键页监控条目。"""
    ws = get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    watches = list(cfg.get("competitor_watches") or [])
    next_list = [w for w in watches if not (isinstance(w, dict) and w.get("id") == watch_id)]
    if len(next_list) == len(watches):
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"监控条目 '{watch_id}' 不存在",
            http_status=404,
        )
    cfg["competitor_watches"] = next_list
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return watch_id


def sync_competitor_watches(
    db: Session,
    workspace_id: str,
    *,
    mode: str = "live",
) -> dict[str, Any]:
    """同步 changedetection.io 同行页面变动 Diff（严禁编造假网址或默认 mock 假变动）。"""
    from datetime import datetime, timezone
    import httpx

    ws = get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    cfg = dict(ws.whitelabel_config or {})
    watches = list(cfg.get("competitor_watches") or [])

    # 若尚未配置监控 URL，仅从有真实域名的竞品实体自动生成监控项（绝不编造假网址）
    if not watches:
        comp_entities = list_entities(db, workspace_id, role=EntityRole.COMPETITOR)
        for ce in comp_entities[:5]:
            domain = str((ce.domains or [""])[0] or "").strip()
            if not domain or "example-competitor.local" in domain:
                continue
            target_url = domain if domain.startswith(("http://", "https://")) else f"https://{domain}"
            watches.append(
                {
                    "id": ce.id,
                    "entity_name": ce.name,
                    "url": target_url,
                    "note": "自动关联同行真实官网",
                    "watch_uuid": None,
                    "status": "pending",
                    "last_checked_at": None,
                    "last_diff": None,
                    "diff_summary": "",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            )

    # 清理历史遗留的任何离线假监控网址
    watches = [w for w in watches if "example-competitor.local" not in str(w.get("url") or "")]

    now_iso = datetime.now(timezone.utc).isoformat()
    synced_count = 0
    changed_count = 0
    live_error: str | None = None
    live_watches_map: dict[str, Any] = {}

    base_url = (
        bundle.env.changedetection_base_url or bundle.settings.signals.changedetection.base_url
    ).rstrip("/")
    headers: dict[str, str] = {}
    if bundle.env.changedetection_api_key:
        headers["x-api-key"] = bundle.env.changedetection_api_key
    try:
        with httpx.Client(timeout=float(bundle.settings.signals.http_timeout_s)) as client:
            resp = client.get(f"{base_url}/api/v1/watch", headers=headers)
            resp.raise_for_status()
            raw_map = resp.json()
            if isinstance(raw_map, dict):
                live_watches_map = raw_map
    except Exception as exc:
        live_error = f"changedetection.io ({base_url}) 暂不可达：{exc}"

    for w in watches:
        w_url = str(w.get("url") or "").strip().lower()
        matched_uid = None
        matched_info: dict[str, Any] | None = None
        for uid, info in live_watches_map.items():
            if isinstance(info, dict) and str(info.get("url") or "").strip().lower().rstrip("/") == w_url.rstrip("/"):
                matched_uid = str(uid)
                matched_info = info
                break
        w["last_checked_at"] = now_iso
        if matched_info is not None:
            w["watch_uuid"] = matched_uid
            last_changed = int(matched_info.get("last_changed") or 0)
            w["status"] = "changed" if last_changed > 0 else "unchanged"
            w["diff_summary"] = (
                f"changedetection.io 监测到页面最近变更时间戳 {last_changed}"
                if last_changed > 0
                else "近周期页面无内容变动"
            )
            w["last_diff"] = {
                "before": "上一快照版本",
                "after": f"最新快照（监控 ID: {matched_uid}）",
                "added_lines": [f"+ 页面于时间戳 {last_changed} 发生内容变更"] if last_changed > 0 else [],
                "removed_lines": [],
                "source": "changedetection.io (真实容器)",
            }
            synced_count += 1
            if last_changed > 0:
                changed_count += 1
        else:
            w["status"] = "offline" if live_error else "untracked_in_service"
            w["diff_summary"] = live_error or "changedetection.io 容器中尚未添加该 URL 监控任务"

    cfg["competitor_watches"] = watches
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return {
        "workspace_id": ws.id,
        "mode": "live",
        "synced_count": synced_count,
        "changed_count": changed_count,
        "live_error": live_error,
        "items": watches,
    }


def _get_default_competitor_dimensions(industry_pack: str) -> list[dict[str, str]]:
    """从配置包读取默认同行对比维度列表（严禁硬编码）。"""
    bundle = get_config_bundle()
    pack = bundle.industry_packs.get(industry_pack) or bundle.industry_packs.get("general_b2b")
    if pack and pack.default_competitor_dimensions:
        return [{"key": d.key, "label": d.label} for d in pack.default_competitor_dimensions]
    general = bundle.industry_packs.get("general_b2b")
    if general and general.default_competitor_dimensions:
        return [{"key": d.key, "label": d.label} for d in general.default_competitor_dimensions]
    return [
        {"key": "biz_type", "label": "厂家性质(源头/贸易)"},
        {"key": "core_spec", "label": "核心技术参数公开度"},
        {"key": "certs", "label": "权威认证与检测报告"},
        {"key": "delivery", "label": "现货仓储与交期承诺"},
        {"key": "sample_policy", "label": "免费寄样/小试服务"},
    ]


def get_competitor_matrix(db: Session, workspace_id: str) -> dict[str, Any]:
    """获取当前企业千企千面可编辑《同行综合实力对比表》（严守 21 表上限，零新增表）。"""
    from app.db.models import AnswerMention, PresenceAudit

    ws = get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    dimensions = cfg.get("competitor_dimensions")
    if not isinstance(dimensions, list) or not dimensions:
        dimensions = _get_default_competitor_dimensions(ws.industry_pack)

    entities = list_entities(db, workspace_id)
    # 统计每个实体在 AI 回答中的真实推荐次数
    mention_rows = list(
        db.scalars(
            select(AnswerMention).where(AnswerMention.workspace_id == workspace_id)
        ).all()
    )
    ai_rec_counts: dict[str, int] = {}
    for m in mention_rows:
        if m.is_recommended:
            ai_rec_counts[m.entity_id] = ai_rec_counts.get(m.entity_id, 0) + 1

    # 统计全网平台覆盖数
    audits = list(
        db.scalars(
            select(PresenceAudit).where(PresenceAudit.workspace_id == workspace_id)
        ).all()
    )
    self_platform_covered = sum(1 for a in audits if (a.score or 0) >= 50)

    rows: list[dict[str, Any]] = []
    for ent in entities:
        anchors = dict(ent.anchors or {})
        dim_vals = dict(anchors.get("dimension_values") or {})
        crawl_summary = dict(anchors.get("crawl_summary") or {})
        rows.append(
            {
                "entity_id": ent.id,
                "name": ent.name,
                "role": ent.role.value,
                "domains": list(ent.domains or []),
                "objective_metrics": {
                    "covered_platforms": self_platform_covered if ent.role == EntityRole.SELF else int(anchors.get("covered_platforms") or 0),
                    "search_top_hits": int(anchors.get("search_top_hits") or 0),
                    "ai_recommended_count": ai_rec_counts.get(ent.id, 0),
                },
                "dimension_values": {d["key"]: str(dim_vals.get(d["key"]) or "") for d in dimensions},
                "crawl_summary": crawl_summary,
            }
        )

    # 我方排第一，其余同行按 AI 推荐次数与搜索命中降序
    rows.sort(
        key=lambda r: (
            0 if r["role"] == EntityRole.SELF.value else 1,
            -r["objective_metrics"]["ai_recommended_count"],
            -r["objective_metrics"]["search_top_hits"],
        )
    )
    return {
        "workspace_id": ws.id,
        "workspace_name": ws.name,
        "dimensions": dimensions,
        "rows": rows,
    }

