"""执行台账发布 URL 命中率与复测时间轴对齐纯函数（从 visibility.py 拆分）。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any


def _to_utc_datetime(val: Any) -> datetime | None:
    """将 datetime 或 ISO 字符串统一规范为 UTC aware datetime（兼容 SQLite naive datetime）。"""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.replace(tzinfo=timezone.utc) if val.tzinfo is None else val.astimezone(timezone.utc)
    if isinstance(val, str):
        text = val.strip()
        if not text:
            return None
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return None


def compute_action_url_hit_rate(
    action_logs: Sequence[Mapping[str, Any]],
    citations: Sequence[Mapping[str, Any]],
    *,
    enforce_post_publish: bool = True,
) -> dict[str, Any]:
    """计算发布 URL 命中率（action_url_hit_rate）及每条执行台账的引用命中明细（纯函数）。"""
    valid_actions: dict[str, datetime | None] = {}
    for log in action_logs:
        aid = str(log.get("id") or "").strip()
        pub_url = str(log.get("published_url") or "").strip()
        if not aid or not pub_url:
            continue
        valid_actions[aid] = _to_utc_datetime(log.get("published_at"))

    total_actions = len(valid_actions)
    if total_actions == 0:
        return {
            "total_actions": 0,
            "hit_actions": 0,
            "action_url_hit_rate": 0.0,
            "total_post_publish_citation_hits": 0,
            "total_pre_publish_citation_hits": 0,
            "by_action": {},
        }

    by_action: dict[str, dict[str, Any]] = {
        aid: {
            "is_hit": False,
            "post_publish_hit_count": 0,
            "pre_publish_hit_count": 0,
            "hit_run_ids": [],
            "hit_question_ids": [],
            "hit_citations": [],
        }
        for aid in valid_actions
    }
    run_sets: dict[str, set[str]] = {aid: set() for aid in valid_actions}
    q_sets: dict[str, set[str]] = {aid: set() for aid in valid_actions}

    total_post_hits = 0
    total_pre_hits = 0

    for cite in citations:
        matched_id = str(cite.get("matched_action_log_id") or "").strip()
        if not matched_id or matched_id not in valid_actions:
            continue

        pub_dt = valid_actions[matched_id]
        cap_dt = _to_utc_datetime(cite.get("captured_at"))
        is_post_publish = True
        if enforce_post_publish and pub_dt is not None and cap_dt is not None:
            is_post_publish = cap_dt >= pub_dt

        bucket = by_action[matched_id]
        if is_post_publish:
            bucket["post_publish_hit_count"] += 1
            bucket["is_hit"] = True
            total_post_hits += 1
            run_id = str(cite.get("run_id") or "").strip()
            qid = str(cite.get("question_id") or "").strip()
            if run_id and run_id not in run_sets[matched_id]:
                run_sets[matched_id].add(run_id)
                bucket["hit_run_ids"].append(run_id)
            if qid and qid not in q_sets[matched_id]:
                q_sets[matched_id].add(qid)
                bucket["hit_question_ids"].append(qid)
            bucket["hit_citations"].append(
                {
                    "citation_id": str(cite.get("citation_id") or ""),
                    "run_id": run_id,
                    "question_id": qid,
                    "question_text": str(cite.get("question_text") or ""),
                    "raw_url": str(cite.get("raw_url") or ""),
                    "normalized_url": str(cite.get("normalized_url") or ""),
                    "domain": str(cite.get("domain") or ""),
                    "captured_at": cap_dt.isoformat() if cap_dt else None,
                }
            )
        else:
            bucket["pre_publish_hit_count"] += 1
            total_pre_hits += 1

    hit_actions = sum(1 for item in by_action.values() if item["is_hit"])
    hit_rate = round(hit_actions / total_actions, 4)

    return {
        "total_actions": total_actions,
        "hit_actions": hit_actions,
        "action_url_hit_rate": hit_rate,
        "total_post_publish_citation_hits": total_post_hits,
        "total_pre_publish_citation_hits": total_pre_hits,
        "by_action": by_action,
    }


def build_action_timeline_markers(
    run_points: Sequence[Mapping[str, Any]],
    action_logs: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """将执行台账动作按发布时间对齐到多轮复测趋势图的时间轴坐标（纯函数）。"""
    parsed_runs: list[tuple[int, str, datetime | None]] = []
    for idx, pt in enumerate(run_points):
        label = str(pt.get("x_label") or pt.get("run_id") or f"R{idx + 1}")
        dt = _to_utc_datetime(pt.get("created_at"))
        parsed_runs.append((idx, label, dt))

    markers: list[dict[str, Any]] = []
    for log in action_logs:
        pub_dt = _to_utc_datetime(log.get("published_at"))
        aligned_idx: int | None = None
        aligned_label: str | None = None

        if parsed_runs:
            if pub_dt is None:
                aligned_idx = len(parsed_runs) - 1
                aligned_label = parsed_runs[-1][1]
            else:
                for r_idx, r_label, r_dt in parsed_runs:
                    if r_dt is not None and r_dt >= pub_dt:
                        aligned_idx = r_idx
                        aligned_label = r_label
                        break
                if aligned_label is None:
                    aligned_idx = len(parsed_runs) - 1
                    aligned_label = parsed_runs[-1][1]

        markers.append(
            {
                "action_id": str(log.get("id") or ""),
                "action_type": str(log.get("action_type") or ""),
                "action_type_label": str(log.get("action_type_label") or log.get("action_type") or ""),
                "platform": str(log.get("platform") or ""),
                "published_url": str(log.get("published_url") or ""),
                "published_at": pub_dt.isoformat() if pub_dt else None,
                "aligned_run_index": aligned_idx,
                "aligned_x_label": aligned_label,
                "is_hit": bool(log.get("is_hit", False)),
                "post_publish_hit_count": int(log.get("post_publish_hit_count") or 0),
            }
        )

    markers.sort(key=lambda m: m["published_at"] or "")
    return markers
