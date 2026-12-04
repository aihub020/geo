"""工作区「1 个官方号 + N 个行业观察号」账号矩阵管理与养号防封服务。

严守 21 张表封顶：持久化在 Workspace.whitelabel_config["account_matrix"] 中，
强制 workspace_id 多租户隔离。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.services import workspace_service

PERSONA_LABELS: dict[str, str] = {
    "official_brand": "官方主体号（权威参数与官方说明）",
    "tech_engineer": "行业观察号 · 技术工程师视角",
    "procurement_advisor": "行业观察号 · 采购选型顾问视角",
}


def _parse_iso_date(val: str | None) -> date:
    if val:
        try:
            return date.fromisoformat(str(val)[:10])
        except ValueError:
            pass
    return datetime.now(timezone.utc).date()


def _parse_iso_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _enrich_account(item: dict[str, Any], all_accounts: list[dict[str, Any]]) -> dict[str, Any]:
    created_d = _parse_iso_date(item.get("created_date"))
    today = datetime.now(timezone.utc).date()
    age_days = max(0, (today - created_d).days)
    role = str(item.get("account_role") or "official")
    is_warmup = role == "observer" and age_days < 7

    # 检查观察号与官方号最近发布时间是否间隔不足 24 小时
    now_dt = datetime.now(timezone.utc)
    opposite_role = "official" if role == "observer" else "observer"
    recent_opposite_hours: float | None = None
    for other in all_accounts:
        if other.get("id") == item.get("id") or other.get("account_role") != opposite_role:
            continue
        dt = _parse_iso_dt(other.get("last_published_at"))
        if dt is not None:
            diff_h = abs((now_dt - dt).total_seconds()) / 3600.0
            if recent_opposite_hours is None or diff_h < recent_opposite_hours:
                recent_opposite_hours = diff_h

    stagger_warning = ""
    if recent_opposite_hours is not None and recent_opposite_hours < 24.0:
        remain = round(24.0 - recent_opposite_hours, 1)
        stagger_warning = f"防关联提醒：另一视角账号在 {round(recent_opposite_hours, 1)} 小时前刚发布过内容，建议错开 24 小时以上（约 {remain} 小时后再发）。"

    warmup_warning = ""
    if is_warmup:
        warmup_warning = (
            f"养号防限流拦截提醒：该观察号建号仅 {age_days} 天（未满 7 天）！"
            "建议前 7 天仅生成不带任何品牌名的纯行业干货立人设，切勿直接带品牌或联系方式，且与官方号发布时间错开 24 小时以上。"
        )

    return {
        **item,
        "account_role": role,
        "persona": str(item.get("persona") or ("official_brand" if role == "official" else "tech_engineer")),
        "persona_label": PERSONA_LABELS.get(str(item.get("persona") or ""), "自定义视角"),
        "created_date": created_d.isoformat(),
        "account_age_days": age_days,
        "is_warmup_restricted": is_warmup,
        "warmup_warning": warmup_warning,
        "stagger_warning": stagger_warning,
        "publish_records": list(item.get("publish_records") or []),
    }


def list_account_matrix(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """列出当前工作区的官方号与观察号矩阵，自动附带养号天数与防封预警。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    raw_list = list(cfg.get("account_matrix") or [])
    if not raw_list:
        default_official = {
            "id": "official-default",
            "name": f"{ws.name}官方号",
            "platform": "wechat_mp",
            "account_role": "official",
            "persona": "official_brand",
            "created_date": (ws.created_at.date() if ws.created_at else datetime.now(timezone.utc).date()).isoformat(),
            "notes": "企业认证官方主体号，输出权威参数、认证编号与官方说明",
            "last_published_at": None,
            "publish_records": [],
        }
        raw_list = [default_official]
    return [_enrich_account(item, raw_list) for item in raw_list]


def get_account_item(db: Session, workspace_id: str, account_id: str) -> dict[str, Any] | None:
    for acc in list_account_matrix(db, workspace_id):
        if acc.get("id") == account_id:
            return acc
    return None


def add_account_matrix_item(
    db: Session,
    workspace_id: str,
    *,
    name: str,
    platform: str,
    account_role: str = "observer",
    persona: str = "tech_engineer",
    created_date: str | None = None,
    notes: str = "",
) -> dict[str, Any]:
    """新增官方号或行业观察号并持久化到工作区配置。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    raw_list = list(cfg.get("account_matrix") or [])
    if not raw_list:
        raw_list.append(
            {
                "id": "official-default",
                "name": f"{ws.name}官方号",
                "platform": "wechat_mp",
                "account_role": "official",
                "persona": "official_brand",
                "created_date": (ws.created_at.date() if ws.created_at else datetime.now(timezone.utc).date()).isoformat(),
                "notes": "默认官方主体号",
                "last_published_at": None,
                "publish_records": [],
            }
        )

    new_item = {
        "id": uuid4().hex[:12],
        "name": name.strip(),
        "platform": platform.strip() or "zhihu",
        "account_role": "observer" if account_role == "observer" else "official",
        "persona": persona if persona in PERSONA_LABELS else ("official_brand" if account_role == "official" else "tech_engineer"),
        "created_date": _parse_iso_date(created_date).isoformat(),
        "notes": notes.strip(),
        "last_published_at": None,
        "publish_records": [],
    }
    raw_list.append(new_item)
    cfg["account_matrix"] = raw_list
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return _enrich_account(new_item, raw_list)


def update_account_matrix_item(
    db: Session,
    workspace_id: str,
    account_id: str,
    *,
    name: str | None = None,
    platform: str | None = None,
    persona: str | None = None,
    created_date: str | None = None,
    notes: str | None = None,
    add_publish_record: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """更新账号信息或登记一条日常发布记录。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    raw_list = list(cfg.get("account_matrix") or [])
    target = next((x for x in raw_list if x.get("id") == account_id), None)
    if target is None:
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND, f"账号 '{account_id}' 不存在", http_status=404)

    if name is not None and name.strip():
        target["name"] = name.strip()
    if platform is not None and platform.strip():
        target["platform"] = platform.strip()
    if persona is not None and persona in PERSONA_LABELS:
        target["persona"] = persona
    if created_date is not None:
        target["created_date"] = _parse_iso_date(created_date).isoformat()
    if notes is not None:
        target["notes"] = notes.strip()
    if add_publish_record:
        now_iso = datetime.now(timezone.utc).isoformat()
        rec = {
            "title": str(add_publish_record.get("title") or "已发布内容").strip(),
            "url": str(add_publish_record.get("url") or "").strip(),
            "published_at": str(add_publish_record.get("published_at") or now_iso),
        }
        records = list(target.get("publish_records") or [])
        records.insert(0, rec)
        target["publish_records"] = records[:30]
        target["last_published_at"] = rec["published_at"]

    cfg["account_matrix"] = raw_list
    ws.whitelabel_config = cfg
    db.commit()
    db.refresh(ws)
    return _enrich_account(target, raw_list)


def delete_account_matrix_item(db: Session, workspace_id: str, account_id: str) -> dict[str, str]:
    """删除指定账号矩阵条目。"""
    ws = workspace_service.get_workspace(db, workspace_id)
    cfg = dict(ws.whitelabel_config or {})
    raw_list = list(cfg.get("account_matrix") or [])
    new_list = [x for x in raw_list if x.get("id") != account_id]
    if len(new_list) == len(raw_list):
        raise AppError(ErrorCode.RESOURCE_NOT_FOUND, f"账号 '{account_id}' 不存在", http_status=404)
    cfg["account_matrix"] = new_list
    ws.whitelabel_config = cfg
    db.commit()
    return {"deleted_id": account_id}
