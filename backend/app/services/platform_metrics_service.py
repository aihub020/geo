"""主流 AI 平台推荐表现动态聚合与高频未追踪同行提取/入库服务。"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Channel,
    Citation,
    Entity,
    EntityRole,
    MentionStance,
    MonitoringRun,
    MonitoringRunStatus,
)
from app.judges.entity_judge import discover_untracked_competitors
from app.metrics.visibility import compute_platform_performance_metrics
from app.services import run_service, workspace_service


def get_workspace_platform_performance(db: Session, workspace_id: str) -> dict[str, Any]:
    """按真实实测记录动态聚合各主流 AI 平台表现（提及率、推荐率、引用份额、Top3域名、N与Wilson区间）。"""
    workspace_service.get_workspace(db, workspace_id)
    bundle = get_config_bundle()
    alpha = bundle.settings.sampling.alpha

    synced_channels = run_service.sync_channels_from_config(db)
    # 过滤掉不计入可见度的 search_probe，仅保留 API联网实测 与 插件C端真机校准
    channel_meta_by_key: dict[str, dict[str, Any]] = {
        c["channel_key"]: c for c in synced_channels if c.get("kind") != "search_probe"
    }

    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == workspace_id)).all())
    self_ids = {e.id for e in entities if e.role == EntityRole.SELF}

    run_rows = db.execute(
        select(MonitoringRun, Channel)
        .join(Channel, MonitoringRun.channel_id == Channel.id)
        .where(
            MonitoringRun.workspace_id == workspace_id,
            MonitoringRun.status == MonitoringRunStatus.COMPLETED,
        )
        .order_by(MonitoringRun.created_at.desc())
    ).all()

    run_ids = [r.id for r, _ch in run_rows]
    run_to_ck: dict[str, str] = {}
    runs_by_ck: dict[str, list[MonitoringRun]] = defaultdict(list)

    for run, ch in run_rows:
        params = ch.params_json or {}
        ck = str(params.get("channel_key") or ch.provider)
        run_to_ck[run.id] = ck
        runs_by_ck[ck].append(run)
        if ck not in channel_meta_by_key:
            kind_val = ch.kind.value if hasattr(ch.kind, "value") else str(ch.kind)
            if kind_val == "search_probe":
                continue
            mode_group = "plugin_calibration" if kind_val == "consumer_manual" else "api_live"
            mode_label = "插件C端真机校准" if kind_val == "consumer_manual" else "API联网实测"
            channel_meta_by_key[ck] = {
                "channel_key": ck,
                "name": str(params.get("name") or f"{ch.provider}/{ch.model_id}"),
                "provider": ch.provider,
                "model_id": ch.model_id,
                "kind": kind_val,
                "mode_group": mode_group,
                "mode_label": mode_label,
                "is_active": ch.is_active,
                "has_api_key": True,
            }

    samples_by_ck: dict[str, list[dict[str, Any]]] = defaultdict(list)
    domains_by_ck: dict[str, Counter[str]] = defaultdict(Counter)

    if run_ids:
        valid_records = list(
            db.scalars(
                select(AnswerRecord).where(
                    AnswerRecord.workspace_id == workspace_id,
                    AnswerRecord.run_id.in_(run_ids),
                    AnswerRecord.is_valid.is_(True),
                )
            ).all()
        )
        rec_ids = [rec.id for rec in valid_records]

        mentions_by_rec: dict[str, list[AnswerMention]] = defaultdict(list)
        cites_by_rec: dict[str, list[Citation]] = defaultdict(list)
        if rec_ids:
            for am in db.scalars(
                select(AnswerMention)
                .where(
                    AnswerMention.workspace_id == workspace_id,
                    AnswerMention.answer_record_id.in_(rec_ids),
                )
                .order_by(AnswerMention.created_at.desc())
            ).all():
                mentions_by_rec[am.answer_record_id].append(am)

            for cite in db.scalars(
                select(Citation).where(
                    Citation.workspace_id == workspace_id,
                    Citation.answer_record_id.in_(rec_ids),
                )
            ).all():
                cites_by_rec[cite.answer_record_id].append(cite)

        for rec in valid_records:
            ck = run_to_ck.get(rec.run_id)
            if not ck:
                continue
            rec_mentions_all = mentions_by_rec.get(rec.id, [])
            # 同一条回答若存在多版本判定，仅取最新版本
            latest_ver = rec_mentions_all[0].judge_version if rec_mentions_all else None
            self_ms = [
                m for m in rec_mentions_all
                if m.judge_version == latest_ver and m.entity_id in self_ids
            ]
            self_mentioned = any(m.is_mentioned for m in self_ms)
            self_neg = any(m.is_mentioned and m.stance == MentionStance.NEGATIVE for m in self_ms)
            self_pos = any(m.is_mentioned and m.stance == MentionStance.POSITIVE for m in self_ms)
            self_stance = "negative" if self_neg else ("positive" if self_pos else "neutral")
            self_rec = any(m.is_recommended for m in self_ms) and not self_neg

            rec_cites = cites_by_rec.get(rec.id, [])
            self_cite_cnt = sum(
                1 for c in rec_cites if (c.matched_entity_id in self_ids) or c.matched_action_log_id
            )
            for c in rec_cites:
                if c.domain:
                    domains_by_ck[ck][c.domain.lower()] += 1

            samples_by_ck[ck].append(
                {
                    "question_id": rec.question_id,
                    "is_mentioned": self_mentioned,
                    "has_self_citation": self_cite_cnt > 0,
                    "is_recommended": self_rec,
                    "stance": self_stance,
                    "self_citation_count": self_cite_cnt,
                    "total_citation_count": len(rec_cites),
                }
            )

    platform_rows: list[dict[str, Any]] = []
    for ck, meta in channel_meta_by_key.items():
        ch_runs = runs_by_ck.get(ck, [])
        metrics = compute_platform_performance_metrics(
            samples_by_ck.get(ck, []),
            domains_by_ck.get(ck, Counter()),
            alpha=alpha,
            top_n=3,
        )
        platform_rows.append(
            {
                "channel_key": ck,
                "channel_name": meta["name"],
                "provider": meta["provider"],
                "model_id": meta["model_id"],
                "kind": meta["kind"],
                "mode_group": meta["mode_group"],
                "mode_label": meta["mode_label"],
                "is_active": bool(meta.get("is_active", True)),
                "has_api_key": bool(meta.get("has_api_key", True)),
                "run_count": len(ch_runs),
                "latest_run_id": ch_runs[0].id if ch_runs else None,
                "latest_run_at": ch_runs[0].created_at.isoformat() if ch_runs else None,
                **metrics,
            }
        )

    # 已测平台排前面，其次按 API联网实测 -> 插件C端真机校准 排序
    platform_rows.sort(
        key=lambda row: (
            0 if row["tested"] else 1,
            0 if row["mode_group"] == "api_live" else 1,
            -int(row["valid_sample_count"]),
            row["channel_key"],
        )
    )
    return {
        "workspace_id": workspace_id,
        "total_completed_runs": len(run_rows),
        "tested_platforms_count": sum(1 for r in platform_rows if r["tested"]),
        "platforms": platform_rows,
    }


def list_workspace_discovered_competitors(db: Session, workspace_id: str) -> list[dict[str, Any]]:
    """从工作区全部有效 AI 真实回答中提取高频未追踪同行名单，供用户确认入库。"""
    workspace_service.get_workspace(db, workspace_id)
    entities = list(db.scalars(select(Entity).where(Entity.workspace_id == workspace_id)).all())
    entity_dicts = [
        {
            "id": e.id,
            "name": e.name,
            "aliases": list(e.aliases or []),
            "negative_aliases": list(e.negative_aliases or []),
        }
        for e in entities
    ]
    records = list(
        db.scalars(
            select(AnswerRecord)
            .where(
                AnswerRecord.workspace_id == workspace_id,
                AnswerRecord.is_valid.is_(True),
            )
            .order_by(AnswerRecord.created_at.desc())
            .limit(300)
        ).all()
    )

    discovered_map: dict[str, dict[str, Any]] = {}
    for rec in records:
        for cand in discover_untracked_competitors(rec.answer_text, entity_dicts):
            cname = str(cand["candidate_name"]).strip()
            crank = int(cand["rank_position"])
            if not cname:
                continue
            prev = discovered_map.get(cname)
            if prev is None:
                discovered_map[cname] = {
                    "candidate_name": cname,
                    "appearances": 1,
                    "best_rank": crank,
                    "sample_record_id": rec.id,
                }
            else:
                prev["appearances"] = int(prev["appearances"]) + 1
                prev["best_rank"] = min(int(prev["best_rank"]), crank)

    return sorted(
        discovered_map.values(),
        key=lambda x: (-int(x["appearances"]), int(x["best_rank"]), x["candidate_name"]),
    )


def confirm_discovered_competitors(
    db: Session,
    workspace_id: str,
    names: list[str],
) -> dict[str, Any]:
    """将用户确认的未追踪同行批量写入 entities 表（自动去重，role=competitor）。"""
    workspace_service.get_workspace(db, workspace_id)
    existing_names = {
        e.name.strip().lower()
        for e in db.scalars(select(Entity).where(Entity.workspace_id == workspace_id)).all()
    }
    created: list[dict[str, Any]] = []
    skipped: list[str] = []

    for raw in names:
        clean = str(raw or "").strip()
        if len(clean) < 2:
            continue
        if clean.lower() in existing_names:
            skipped.append(clean)
            continue
        ent = Entity(
            workspace_id=workspace_id,
            name=clean,
            role=EntityRole.COMPETITOR,
            aliases=[clean],
            negative_aliases=[],
            domains=[],
            anchors={"discovered_from_ai": True},
        )
        db.add(ent)
        db.flush()
        existing_names.add(clean.lower())
        created.append({"id": ent.id, "name": ent.name, "role": ent.role.value})

    db.commit()
    return {"created_count": len(created), "created": created, "skipped": skipped}
