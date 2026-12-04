"""行业级公开动态主题聚类与趋势加速度分析服务（T-12）。

红线约束：
1. signal_topics 为行业级公开表（无 workspace_id），严格只读取 workspace_id IS NULL 的公开信号，
   严禁将客户私有信号（如竞品 AI 声量异动）混入公开主题；
2. 所有周度聚合、OLS 斜率、趋势加速度与门槛判定统一委托 app.metrics.trends 纯函数计算。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_config_bundle
from app.core.errors import AppError, ErrorCode
from app.db.models import MarketSignal, SignalTopic
from app.metrics.trends import build_weekly_series, compute_trend_acceleration
from app.providers.signals.base import is_simulated_raw, parse_datetime_safe
from app.providers.signals.topic_engine import (
    ClusteringEngineMode,
    SignalDocument,
    cluster_signals,
)
from app.services import workspace_service


def _resolve_pack_id(
    db: Session,
    *,
    industry_pack: str | None,
    workspace_id: str | None,
) -> str:
    bundle = get_config_bundle()
    ws = workspace_service.get_workspace(db, workspace_id) if workspace_id else None
    if ws is not None and industry_pack and industry_pack != ws.industry_pack:
        raise AppError(
            code=ErrorCode.VALIDATION_ERROR,
            message=f"工作区 '{ws.name}' 所属行业包为 '{ws.industry_pack}'，与请求行业包 '{industry_pack}' 不一致",
            http_status=400,
        )
    pack_id = industry_pack or (ws.industry_pack if ws is not None else bundle.settings.app.default_industry_pack)
    if pack_id not in bundle.industry_packs:
        raise AppError(
            code=ErrorCode.RESOURCE_NOT_FOUND,
            message=f"行业包 '{pack_id}' 不存在",
            http_status=404,
        )
    return pack_id


def _extract_signal_date(row: MarketSignal) -> date:
    raw = row.raw_json or {}
    pub_raw = raw.get("published_at")
    if pub_raw is not None and str(pub_raw).strip():
        return parse_datetime_safe(pub_raw).date()
    dt = row.fetched_at or row.created_at or datetime.now(timezone.utc)
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).date()
    return dt.date()


def _serialize_topic(
    row: SignalTopic,
    *,
    window_weeks: int,
    min_docs: int,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    trend_metrics = compute_trend_acceleration(
        row.weekly_counts or [],
        window_weeks=window_weeks,
        min_docs=min_docs,
    )
    payload: dict[str, Any] = {
        "id": row.id,
        "industry_pack": row.industry_pack,
        "topic_label": row.topic_label,
        "keywords": list(row.keywords or []),
        "weekly_counts": list(row.weekly_counts or []),
        "growth_acceleration": float(row.growth_acceleration),
        "trend_metrics": trend_metrics,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
    if extra:
        payload.update(extra)
    return payload


def analyze_industry_topics(
    db: Session,
    *,
    industry_pack: str | None = None,
    workspace_id: str | None = None,
    window_weeks: int | None = None,
    min_docs: int | None = None,
    engine: ClusteringEngineMode = "auto",
) -> dict[str, Any]:
    """仅基于行业公开信号执行主题聚类与趋势加速度计算，并刷新 signal_topics 表。"""
    bundle = get_config_bundle()
    pack_id = _resolve_pack_id(db, industry_pack=industry_pack, workspace_id=workspace_id)
    pack = bundle.industry_packs[pack_id]
    trend_cfg = bundle.settings.trend

    resolved_w = window_weeks if window_weeks is not None else trend_cfg.window_weeks
    resolved_min_docs = min_docs if min_docs is not None else trend_cfg.min_docs

    # 硬隔离红线：仅允许读取 workspace_id IS NULL 的行业公开信号
    public_rows = [
        row
        for row in db.scalars(
            select(MarketSignal)
            .where(
                MarketSignal.industry_pack == pack_id,
                MarketSignal.workspace_id.is_(None),
            )
            .order_by(MarketSignal.fetched_at.desc())
        ).all()
        # 离线演练信号是模板生成的假数据，不参与主题聚类
        if not is_simulated_raw(row.raw_json)
    ]

    if not public_rows:
        db.execute(delete(SignalTopic).where(SignalTopic.industry_pack == pack_id))
        db.commit()
        return {
            "industry_pack": pack_id,
            "engine_used": "tfidf_cosine",
            "fallback_reason": "当前行业包尚无公开商情信号，请先在 T-11 拉取公开信号",
            "window_weeks": resolved_w,
            "min_docs": resolved_min_docs,
            "public_signal_count": 0,
            "topic_count": 0,
            "qualified_topic_count": 0,
            "topics": [],
        }

    docs = [
        SignalDocument(
            signal_id=row.id,
            title=row.title,
            summary=str((row.raw_json or {}).get("summary") or ""),
            signal_type=row.signal_type,
            provider=row.provider,
            doc_date=_extract_signal_date(row),
        )
        for row in public_rows
    ]
    reference_date = max(d.doc_date for d in docs)

    cluster_result = cluster_signals(
        docs,
        pack,
        similarity_threshold=trend_cfg.cluster_similarity_threshold,
        top_keywords=trend_cfg.top_keywords_per_topic,
        engine=engine,
    )

    scored_candidates: list[dict[str, Any]] = []
    for cluster in cluster_result.clusters:
        weekly_counts = build_weekly_series(
            cluster.signal_dates,
            window_weeks=resolved_w,
            reference_date=reference_date,
        )
        trend_metrics = compute_trend_acceleration(
            weekly_counts,
            window_weeks=resolved_w,
            min_docs=resolved_min_docs,
        )
        scored_candidates.append(
            {
                "cluster": cluster,
                "weekly_counts": weekly_counts,
                "trend_metrics": trend_metrics,
            }
        )

    scored_candidates.sort(
        key=lambda item: (
            bool(item["trend_metrics"]["is_qualified"]),
            float(item["trend_metrics"]["growth_acceleration"]),
            int(item["trend_metrics"]["total_docs"]),
        ),
        reverse=True,
    )
    scored_candidates = scored_candidates[: trend_cfg.max_topics]

    db.execute(delete(SignalTopic).where(SignalTopic.industry_pack == pack_id))
    persisted_entries: list[tuple[SignalTopic, dict[str, Any]]] = []
    for cand in scored_candidates:
        cluster = cand["cluster"]
        metrics = cand["trend_metrics"]
        topic_row = SignalTopic(
            industry_pack=pack_id,
            topic_label=cluster.topic_label,
            keywords=cluster.keywords,
            weekly_counts=cand["weekly_counts"],
            growth_acceleration=float(metrics["growth_acceleration"]),
        )
        db.add(topic_row)
        persisted_entries.append(
            (
                topic_row,
                {
                    "source_types": cluster.source_types,
                    "sample_titles": cluster.sample_titles,
                },
            )
        )

    db.commit()
    for topic_row, _ in persisted_entries:
        db.refresh(topic_row)

    serialized_topics = [
        _serialize_topic(
            topic_row,
            window_weeks=resolved_w,
            min_docs=resolved_min_docs,
            extra=extra,
        )
        for topic_row, extra in persisted_entries
    ]
    qualified_count = sum(1 for t in serialized_topics if t["trend_metrics"]["is_qualified"])

    return {
        "industry_pack": pack_id,
        "engine_used": cluster_result.engine_used,
        "fallback_reason": cluster_result.fallback_reason,
        "window_weeks": resolved_w,
        "min_docs": resolved_min_docs,
        "public_signal_count": len(public_rows),
        "topic_count": len(serialized_topics),
        "qualified_topic_count": qualified_count,
        "topics": serialized_topics,
    }


def list_industry_topics(
    db: Session,
    *,
    industry_pack: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """查询行业公开动态主题与趋势加速度指标。"""
    bundle = get_config_bundle()
    pack_id = _resolve_pack_id(db, industry_pack=industry_pack, workspace_id=workspace_id)
    trend_cfg = bundle.settings.trend

    rows = list(
        db.scalars(
            select(SignalTopic)
            .where(SignalTopic.industry_pack == pack_id)
            .order_by(SignalTopic.growth_acceleration.desc(), SignalTopic.created_at.asc())
        ).all()
    )

    topics = [
        _serialize_topic(
            row,
            window_weeks=trend_cfg.window_weeks,
            min_docs=trend_cfg.min_docs,
        )
        for row in rows
    ]
    topics.sort(
        key=lambda t: (
            bool(t["trend_metrics"]["is_qualified"]),
            float(t["trend_metrics"]["growth_acceleration"]),
            int(t["trend_metrics"]["total_docs"]),
        ),
        reverse=True,
    )
    qualified_count = sum(1 for t in topics if t["trend_metrics"]["is_qualified"])

    return {
        "industry_pack": pack_id,
        "window_weeks": trend_cfg.window_weeks,
        "min_docs": trend_cfg.min_docs,
        "topic_count": len(topics),
        "qualified_topic_count": qualified_count,
        "topics": topics,
    }
