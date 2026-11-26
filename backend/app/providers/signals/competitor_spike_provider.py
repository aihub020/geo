"""竞品 AI 声量异动监测适配器（客户工作区私有信号，严格多租户隔离）。"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import AppConfigBundle
from app.db.models import (
    AnswerMention,
    AnswerRecord,
    Entity,
    EntityRole,
    MonitoringRun,
    MonitoringRunStatus,
)
from app.metrics.signals import (
    CompetitorSpikeItem,
    EntityRunStat,
    detect_competitor_sov_spikes,
)
from app.providers.signals.base import (
    CollectedSignal,
    ProviderFetchResult,
    SignalFetchContext,
    SignalProvider,
)


def _compute_run_competitor_stats(
    db: Session,
    workspace_id: str,
    run_id: str,
    competitors: list[Entity],
) -> list[EntityRunStat]:
    """统计指定已完成批次内各竞品在有效回答中的提及/推荐次数。"""
    valid_record_ids = list(
        db.scalars(
            select(AnswerRecord.id).where(
                AnswerRecord.workspace_id == workspace_id,
                AnswerRecord.run_id == run_id,
                AnswerRecord.is_valid.is_(True),
            )
        ).all()
    )
    valid_count = len(valid_record_ids)
    if valid_count == 0 or not competitors:
        return [
            EntityRunStat(
                entity_id=comp.id,
                entity_name=comp.name,
                role=comp.role.value,
                valid_samples=valid_count,
                mentioned_count=0,
                recommended_count=0,
            )
            for comp in competitors
        ]

    mentions_all = list(
        db.scalars(
            select(AnswerMention)
            .where(
                AnswerMention.workspace_id == workspace_id,
                AnswerMention.answer_record_id.in_(valid_record_ids),
            )
            .order_by(AnswerMention.created_at.desc())
        ).all()
    )
    target_version = mentions_all[0].judge_version if mentions_all else None
    mentioned_records: dict[str, set[str]] = {c.id: set() for c in competitors}
    recommended_records: dict[str, set[str]] = {c.id: set() for c in competitors}

    for mention in mentions_all:
        if target_version and mention.judge_version != target_version:
            continue
        if mention.entity_id not in mentioned_records:
            continue
        if mention.is_mentioned:
            mentioned_records[mention.entity_id].add(mention.answer_record_id)
        if mention.is_recommended:
            recommended_records[mention.entity_id].add(mention.answer_record_id)

    return [
        EntityRunStat(
            entity_id=comp.id,
            entity_name=comp.name,
            role=comp.role.value,
            valid_samples=valid_count,
            mentioned_count=len(mentioned_records[comp.id]),
            recommended_count=len(recommended_records[comp.id]),
        )
        for comp in competitors
    ]


def _spikes_to_signals(
    spikes: list[CompetitorSpikeItem],
    *,
    provider_key: str,
    signal_type: str,
    prev_run_id: str | None,
    curr_run_id: str | None,
    is_simulated: bool,
) -> list[CollectedSignal]:
    items: list[CollectedSignal] = []
    for spike in spikes:
        severity_label = "高危飙升" if spike.severity == "high" else "显著上升"
        delta_pct = f"+{spike.delta_mention_rate * 100:.1f}%"
        prev_pct = f"{spike.prev_mention_rate * 100:.1f}%"
        curr_pct = f"{spike.curr_mention_rate * 100:.1f}%"
        title = f"竞品声量异动（{severity_label}）：{spike.entity_name} AI 提及率 {delta_pct}"
        summary = (
            f"对比前后两轮有效样本（{spike.prev_valid_samples} → {spike.curr_valid_samples} 条），"
            f"「{spike.entity_name}」提及率由 {prev_pct} 升至 {curr_pct}（{delta_pct}），"
            f"推荐率由 {spike.prev_recommendation_rate * 100:.1f}% 变化至 {spike.curr_recommendation_rate * 100:.1f}%。"
        )
        if is_simulated:
            summary = f"[离线演练样本] {summary}"

        items.append(
            CollectedSignal(
                provider=provider_key,
                signal_type=signal_type,
                title=title,
                url=None,
                published_at=None,
                summary=summary,
                raw_payload={
                    **spike.to_dict(),
                    "prev_run_id": prev_run_id,
                    "curr_run_id": curr_run_id,
                    "is_simulated": is_simulated,
                    "summary": summary,
                    "source_name": "工作区内部监测异动",
                },
                scope="workspace",
            )
        )
    return items


class CompetitorSpikeSignalProvider(SignalProvider):
    provider_key = "competitor_sov_spike"
    display_name = "竞品 AI 声量异动"
    signal_type = "competitor_spike"
    scope = "workspace"
    requires_workspace = True
    description = "对比当前客户工作区最近两轮已完成 AI 实测批次，自动预警提及率异常飙升的同业竞品（工作区严格隔离）。"

    def describe_config(self, bundle: AppConfigBundle) -> str:
        cfg = bundle.settings.signals.competitor_spike
        return (
            f"最小有效样本 {cfg.min_valid_samples} 条，"
            f"提及率增幅 ≥ {cfg.min_delta_mention_rate:.0%} 触发预警"
        )

    def fetch(self, context: SignalFetchContext) -> ProviderFetchResult:
        if not context.workspace_id or context.db is None:
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="workspace",
                status="skipped",
                message="未绑定客户工作区，已跳过私有竞品声量异动分析",
            )

        cfg = context.bundle.settings.signals.competitor_spike
        competitors = list(
            context.db.scalars(
                select(Entity)
                .where(
                    Entity.workspace_id == context.workspace_id,
                    Entity.role == EntityRole.COMPETITOR,
                )
                .order_by(Entity.created_at.asc())
            ).all()
        )

        runs = list(
            context.db.scalars(
                select(MonitoringRun)
                .where(
                    MonitoringRun.workspace_id == context.workspace_id,
                    MonitoringRun.status == MonitoringRunStatus.COMPLETED,
                )
                .order_by(MonitoringRun.created_at.desc())
                .limit(2)
            ).all()
        )

        if len(runs) >= 2 and competitors:
            curr_run, prev_run = runs[0], runs[1]
            prev_stats = _compute_run_competitor_stats(
                context.db, context.workspace_id, prev_run.id, competitors
            )
            curr_stats = _compute_run_competitor_stats(
                context.db, context.workspace_id, curr_run.id, competitors
            )
            spikes = detect_competitor_sov_spikes(
                prev_stats,
                curr_stats,
                min_valid_samples=cfg.min_valid_samples,
                min_delta_mention_rate=cfg.min_delta_mention_rate,
                high_delta_mention_rate=cfg.high_delta_mention_rate,
                min_relative_growth=cfg.min_relative_growth,
            )
            items = _spikes_to_signals(
                spikes,
                provider_key=self.provider_key,
                signal_type=self.signal_type,
                prev_run_id=prev_run.id,
                curr_run_id=curr_run.id,
                is_simulated=False,
            )
            msg = (
                f"基于最近两轮真实批次识别出 {len(items)} 条竞品声量异动预警"
                if items
                else "已对比最近两轮真实批次，暂未发现超过阈值的竞品声量突增"
            )
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="workspace",
                status="ok",
                message=msg,
                items=items,
            )

        if context.mode == "mock":
            demo_comp_name = (
                competitors[0].name
                if competitors
                else (
                    context.pack.benchmark_enterprise.sample_competitors[0]
                    if context.pack.benchmark_enterprise and context.pack.benchmark_enterprise.sample_competitors
                    else "同业竞品示例企业"
                )
            )
            demo_comp_id = competitors[0].id if competitors else f"sim-comp-{context.workspace_id}"
            sample_n = max(cfg.min_valid_samples, 10)
            prev_stats = [
                EntityRunStat(
                    entity_id=demo_comp_id,
                    entity_name=demo_comp_name,
                    role="competitor",
                    valid_samples=sample_n,
                    mentioned_count=1,
                    recommended_count=0,
                )
            ]
            curr_stats = [
                EntityRunStat(
                    entity_id=demo_comp_id,
                    entity_name=demo_comp_name,
                    role="competitor",
                    valid_samples=sample_n,
                    mentioned_count=max(2, int(round(sample_n * 0.5))),
                    recommended_count=max(1, int(round(sample_n * 0.3))),
                )
            ]
            spikes = detect_competitor_sov_spikes(
                prev_stats,
                curr_stats,
                min_valid_samples=cfg.min_valid_samples,
                min_delta_mention_rate=cfg.min_delta_mention_rate,
                high_delta_mention_rate=cfg.high_delta_mention_rate,
                min_relative_growth=cfg.min_relative_growth,
            )
            items = _spikes_to_signals(
                spikes,
                provider_key=self.provider_key,
                signal_type=self.signal_type,
                prev_run_id="demo-prev-run",
                curr_run_id="demo-curr-run",
                is_simulated=True,
            )
            return ProviderFetchResult(
                provider=self.provider_key,
                display_name=self.display_name,
                signal_type=self.signal_type,
                scope="workspace",
                status="ok",
                message=f"当前工作区真实已完成批次不足 2 轮，离线演练生成 {len(items)} 条竞品声量异动演示预警",
                items=items,
            )

        return ProviderFetchResult(
            provider=self.provider_key,
            display_name=self.display_name,
            signal_type=self.signal_type,
            scope="workspace",
            status="skipped",
            message="当前工作区已完成监测批次不足 2 轮（或未配置竞品实体），暂无法计算真实声量异动",
        )
