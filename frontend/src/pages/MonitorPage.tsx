import React, { useMemo, useState } from "react";
import type { EChartsCoreOption } from "echarts";
import { EChartBox } from "../components/ui/EChartBox";
import type { DrillMetricCode } from "../components/ui/EvidenceDetailView";
import { KpiCard } from "../components/ui/KpiCard";
import { EmptyChartHint, HBarCard, StatusSpecCard } from "../components/ui/PrototypeBlocks";
import type { AdminTabKey, NavKey } from "../config/navigationConfig";
import type { QuestionItem } from "../services/questionApi";
import type { MetricsOverviewResult, MetricsTimelineResult } from "../services/reportApi";
import type { ChannelSummaryItem, MonitoringRunItem } from "../services/runApi";

interface MonitorPageProps {
  runs: MonitoringRunItem[];
  channels: ChannelSummaryItem[];
  timeline: MetricsTimelineResult | null;
  overview: MetricsOverviewResult | null;
  questions: QuestionItem[];
  onOpenCostConfirm: () => void;
  onDrill: (code: DrillMetricCode) => void;
  onNavigate: (key: NavKey) => void;
  onOpenAdmin: (tab: AdminTabKey) => void;
}

const INTENT_COLUMNS: Array<{ key: string; label: string }> = [
  { key: "selection", label: "品类选购" },
  { key: "comparison", label: "品牌比较" },
  { key: "troubleshooting", label: "技术方案" },
  { key: "pricing", label: "价格咨询" },
  { key: "compliance", label: "资质风险" },
];

function pct(v: number | undefined | null): string {
  if (v === undefined || v === null || Number.isNaN(v)) return "N/A";
  return `${(v * 100).toFixed(1)}%`;
}

export const MonitorPage: React.FC<MonitorPageProps> = ({
  runs,
  channels,
  timeline,
  overview,
  questions,
  onOpenCostConfirm,
  onDrill,
  onNavigate,
  onOpenAdmin,
}) => {
  const [showTbl, setShowTbl] = useState(false);

  const runPoints = timeline?.run_points ?? [];
  const sm = overview?.self_metrics;
  const hasSamples = Boolean(sm && sm.sample_count > 0);

  const lineOption = useMemo<EChartsCoreOption>(
    () => ({
      tooltip: { trigger: "axis", valueFormatter: (v: unknown) => `${v}%` },
      legend: { bottom: 0, textStyle: { color: "#4A5768", fontSize: 12 } },
      grid: { top: 24, left: 48, right: 24, bottom: 42 },
      xAxis: {
        type: "category",
        data: runPoints.map((p) => p.x_label),
        axisLabel: { color: "#5F6B7E" },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 100,
        axisLabel: { color: "#5F6B7E", formatter: "{value}%" },
        splitLine: { lineStyle: { color: "#EDF1F7" } },
      },
      series: [
        {
          name: "曝光率 E",
          type: "line",
          smooth: true,
          data: runPoints.map((p) => Number((p.exposure_rate * 100).toFixed(1))),
          itemStyle: { color: "#1B4D8F" },
          lineStyle: { width: 3 },
        },
        {
          name: "提及率 M",
          type: "line",
          smooth: true,
          data: runPoints.map((p) => Number((p.mention_rate * 100).toFixed(1))),
          itemStyle: { color: "#5B8DEF" },
          lineStyle: { width: 2.5 },
        },
      ],
    }),
    [runPoints]
  );

  // 按通道汇总最新状态，构建「平台 × 问题类别」交叉矩阵（无数据的通道严格标 N/A，不填 0%）
  const matrixRows = useMemo(() => {
    const intentQuestionCounts = Object.fromEntries(
      INTENT_COLUMNS.map((c) => [c.key, questions.filter((q) => q.intent === c.key).length])
    );
    return channels.map((ch) => {
      const chPoints = runPoints.filter((p) => p.channel_id === ch.id || p.channel_name === ch.name);
      const latestPt = chPoints[chPoints.length - 1];
      const latestRun = runs.find((r) => r.channel_id === ch.id || r.channel_key === ch.channel_key);
      return {
        channel: ch,
        latestPt,
        latestRun,
        cells: INTENT_COLUMNS.map((col) => {
          if (!latestPt || intentQuestionCounts[col.key] === 0) return "N/A";
          return `${(latestPt.mention_rate * 100).toFixed(0)}% (${intentQuestionCounts[col.key]}题)`;
        }),
      };
    });
  }, [channels, runPoints, runs, questions]);

  const completedCount = runs.filter((r) => r.status === "completed").length;
  const failedCount = runs.filter((r) => r.status === "failed" || r.status === "judge_bug_blocked").length;
  const otherCount = Math.max(0, runs.length - completedCount - failedCount);
  const totalRuns = Math.max(1, runs.length);
  const activeChannels = channels.filter((c) => c.is_active).length;

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="eyebrow">Monitor · 03 监测</div>
          <h1>GEO 监测</h1>
          <p className="lede">分平台、分问题类别的真实采样表现，以及每个采集通道的健康状态与采样质量。</p>
        </div>
        <div className="actions">
          <button type="button" className="geo-btn" onClick={() => onNavigate("sources")}>
            数据源登记
          </button>
          <button type="button" className="geo-btn primary" onClick={onOpenCostConfirm}>
            重新采样
          </button>
        </div>
      </div>

      <div className="sec-title">
        <span className="n">01</span>核心监测指标 · 点击卡片可下钻原始证据或跳转关联板块
      </div>
      <div className="kpi-row">
        <KpiCard
          label="活跃采集通道"
          value={String(activeChannels)}
          unit={`/ ${channels.length}`}
          tagText="分列统计"
          tagTone="brand"
          deltaText="API 与 C 端校准不混算"
          metaText="点击查看数据源登记明细"
          onClick={() => onNavigate("sources")}
        />
        <KpiCard
          label="累计评估批次"
          value={String(runs.length)}
          unit="次"
          tagText={`完成 ${completedCount}`}
          tagTone="ok"
          deltaText={failedCount > 0 ? `失败/阻断 ${failedCount} 次` : "全部正常无阻断"}
          metaText="原始回答只增不改（Append-only）"
          onClick={() => onDrill("BRAND_MENTION_RATE")}
        />
        <KpiCard
          label="最新有效样本"
          value={hasSamples ? String(sm?.sample_count ?? 0) : "N/A"}
          unit={hasSamples ? "条" : undefined}
          tagText={hasSamples ? `${sm?.question_count ?? 0} 题` : "暂无样本"}
          tagTone={hasSamples ? "ok" : "neutral"}
          deltaText={hasSamples ? `提及率 M = ${pct(sm?.mention_rate)}` : "请先发起采样"}
          metaText="点击查看原始回答四视图"
          onClick={() => onDrill("EXPOSURE_RATE")}
        />
        <KpiCard
          label="通道指纹状态"
          value={timeline?.has_fingerprint_drift ? "已漂移" : "稳定"}
          tagText={timeline?.has_fingerprint_drift ? "需关注" : "✓ 一致"}
          tagTone={timeline?.has_fingerprint_drift ? "warn" : "ok"}
          deltaText={
            timeline?.days_since_last_run !== null && timeline?.days_since_last_run !== undefined
              ? `距上次采样 ${timeline.days_since_last_run} 天`
              : "尚无历史采样"
          }
          metaText="模型升级处自动标断点"
          onClick={() => onNavigate("performance")}
        />
      </div>

      <div className="sec-title sec-gap">
        <span className="n">02</span>趋势、交叉矩阵与通道质量
      </div>
      <div className="dash">
        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>分平台趋势</h2>
                <p className="sub">同冻结问题集 · 标样本量与模型版本断点，各平台分列统计</p>
              </div>
              <button type="button" className="geo-link" onClick={() => setShowTbl((v) => !v)}>
                {showTbl ? "收起数据表" : "查看数据表"}
              </button>
            </div>
            {runPoints.length > 0 ? (
              <EChartBox option={lineOption} height={265} />
            ) : (
              <EmptyChartHint
                title="暂无趋势采样数据"
                desc="尚未完成有效评估批次，不画 0% 折线。点击右上角「重新采样」或前往管理员后台发起首次采样。"
                adminTab="audit_run"
                actionLabel="前往后台发起采样"
                onOpenAdmin={onOpenAdmin}
              />
            )}
            <div className="card-foot">
              <span><b>统计原则</b> 口径或模型指纹变化处自动标断点，不做无条件同比</span>
            </div>
            {showTbl && runPoints.length > 0 && (
              <table className="geo-tbl">
                <thead>
                  <tr>
                    <th>批次</th>
                    <th>平台通道</th>
                    <th>曝光率 E</th>
                    <th>提及率 M</th>
                    <th>样本 n</th>
                  </tr>
                </thead>
                <tbody>
                  {runPoints.map((pt) => (
                    <tr key={pt.run_id}>
                      <td>{pt.x_label}</td>
                      <td>{pt.channel_name}</td>
                      <td>{pct(pt.exposure_rate)}</td>
                      <td>{pct(pt.mention_rate)}</td>
                      <td>{pt.sample_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>平台 × 问题类别</h2>
                <p className="sub">分层统计各平台在不同采购意图下的可见表现，不让单平台主导汇总</p>
              </div>
              <button type="button" className="geo-link" onClick={() => onNavigate("questions")}>
                查看问题库
              </button>
            </div>
            <table className="geo-tbl" style={{ marginTop: 0 }}>
              <thead>
                <tr>
                  <th>平台通道</th>
                  {INTENT_COLUMNS.map((c) => (
                    <th key={c.key}>{c.label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {matrixRows.map((row) => (
                  <tr key={row.channel.id}>
                    <td>
                      <strong>{row.channel.name}</strong>
                    </td>
                    {row.cells.map((cell, idx) => (
                      <td key={idx} style={{ color: cell === "N/A" ? "var(--t3)" : "var(--t1)" }}>
                        {cell}
                      </td>
                    ))}
                  </tr>
                ))}
                {matrixRows.length === 0 && (
                  <tr>
                    <td colSpan={6} style={{ color: "var(--t3)" }}>
                      暂无已登记采集通道。
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
            <div className="card-foot">
              <span><b>N/A 说明</b> 未采样或限流的平台与空意图列显示 N/A，不等于 0%，不计入分母。</span>
            </div>
          </section>
        </div>

        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>采集通道健康</h2>
                <p className="sub">通道类型 / 状态 / 最新批次</p>
              </div>
              <button type="button" className="geo-link" onClick={() => onNavigate("sources")}>
                全部通道
              </button>
            </div>
            <table className="geo-tbl" style={{ marginTop: 0 }}>
              <thead>
                <tr>
                  <th>平台</th>
                  <th>通道类型</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                {channels.map((ch) => (
                  <tr key={ch.id}>
                    <td><strong>{ch.name}</strong></td>
                    <td>{ch.kind}</td>
                    <td>
                      <span className={`geo-tag ${ch.is_active ? "ok" : "neutral"}`}>
                        {ch.is_active ? "✓ 正常" : "停用"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="card-foot">
              <span>失败通道已跳过，不计入提及率分母，不假装成功。</span>
            </div>
          </section>

          <HBarCard
            title="采样质量分布"
            sub={`累计 ${runs.length} 次采集任务的状态占比`}
            rows={[
              {
                label: "已完成",
                pct: (completedCount / totalRuns) * 100,
                valueText: String(completedCount),
                color: "#0B7A57",
              },
              {
                label: "执行 / 排队中",
                pct: (otherCount / totalRuns) * 100,
                valueText: String(otherCount),
                color: "#9A6316",
              },
              {
                label: "失败 / 阻断",
                pct: (failedCount / totalRuns) * 100,
                valueText: String(failedCount),
                color: "#B43427",
              },
            ]}
            foot="失败与重复样本已自动排除，绝不算作「未提及」。"
          />

          <StatusSpecCard />
        </div>
      </div>
    </div>
  );
};
