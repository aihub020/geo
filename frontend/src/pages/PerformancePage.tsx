import React, { useEffect, useMemo, useState } from "react";
import type { EChartsCoreOption } from "echarts";
import { EChartBox } from "../components/ui/EChartBox";
import { KpiCard } from "../components/ui/KpiCard";
import { EmptyChartHint, StatusSpecCard } from "../components/ui/PrototypeBlocks";
import type { AdminTabKey, NavKey } from "../config/navigationConfig";
import {
  MetricsDiffResult,
  MetricsTimelineResult,
  fetchMetricsDiff,
} from "../services/reportApi";
import type { MonitoringRunItem } from "../services/runApi";
import type { WorkspaceItem } from "../services/workspaceApi";

interface PerformancePageProps {
  workspace: WorkspaceItem | null;
  runs: MonitoringRunItem[];
  timeline: MetricsTimelineResult | null;
  onNavigate: (key: NavKey) => void;
  onOpenAdmin: (tab: AdminTabKey) => void;
}

function pct(v: number | undefined | null): string {
  if (v === undefined || v === null || Number.isNaN(v)) return "N/A";
  return `${(v * 100).toFixed(1)}%`;
}

export const PerformancePage: React.FC<PerformancePageProps> = ({
  workspace,
  runs,
  timeline,
  onNavigate,
  onOpenAdmin,
}) => {
  const [diff, setDiff] = useState<MetricsDiffResult | null>(null);
  const [showPerfTbl, setShowPerfTbl] = useState(false);

  const completedRuns = useMemo(
    () => runs.filter((r) => r.status === "completed"),
    [runs]
  );

  useEffect(() => {
    if (!workspace || completedRuns.length < 2) {
      setDiff(null);
      return;
    }
    const latest = completedRuns[0];
    const baseline = completedRuns[completedRuns.length - 1];
    let cancelled = false;
    fetchMetricsDiff(workspace.id, baseline.id, latest.id)
      .then((res) => {
        if (!cancelled) setDiff(res);
      })
      .catch(() => {
        if (!cancelled) setDiff(null);
      });
    return () => {
      cancelled = true;
    };
  }, [workspace, completedRuns]);

  const barOption = useMemo<EChartsCoreOption>(() => {
    const bM = diff ? Number((diff.baseline_metrics.mention_rate * 100).toFixed(1)) : 0;
    const rM = diff ? Number((diff.retest_metrics.mention_rate * 100).toFixed(1)) : 0;
    const bR = diff ? Number((diff.baseline_metrics.recommendation_rate * 100).toFixed(1)) : 0;
    const rR = diff ? Number((diff.retest_metrics.recommendation_rate * 100).toFixed(1)) : 0;
    return {
      tooltip: { trigger: "axis", valueFormatter: (v: unknown) => `${v}%` },
      legend: { bottom: 0 },
      grid: { top: 24, left: 48, right: 24, bottom: 42 },
      xAxis: { type: "category", data: ["提及率 M", "推荐率 R"] },
      yAxis: { type: "value", min: 0, max: 100, axisLabel: { formatter: "{value}%" } },
      series: [
        { name: "基线期", type: "bar", data: [bM, bR], itemStyle: { color: "#C9DCF6", borderRadius: [6, 6, 0, 0] } },
        { name: "复测期", type: "bar", data: [rM, rR], itemStyle: { color: "#1B4D8F", borderRadius: [6, 6, 0, 0] } },
      ],
    };
  }, [diff]);

  const deltaPp = diff
    ? ((diff.retest_metrics.mention_rate - diff.baseline_metrics.mention_rate) * 100).toFixed(1)
    : null;
  const didPp = diff ? (diff.did_mention_rate.did_point * 100).toFixed(1) : null;
  const firstCompare = diff?.question_comparisons?.[0];

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="eyebrow">Performance · 08—09 验证</div>
          <h1>效果与归因</h1>
          <p className="lede">冻结题库前后同口径对比、95% 置信区间、对照组双重差分（DiD）与优化前后原文对比。</p>
        </div>
        <div className="actions">
          <button type="button" className="geo-btn primary" onClick={() => onNavigate("report")}>
            前往项目报告导出
          </button>
        </div>
      </div>

      <div className="sec-title">
        <span className="n">01</span>核心归因指标
      </div>
      <div className="kpi-row">
        <KpiCard
          label="基线提及率 M"
          value={diff ? (diff.baseline_metrics.mention_rate * 100).toFixed(1) : "N/A"}
          unit={diff ? "%" : undefined}
          tagText="基线期"
          tagTone="neutral"
          deltaText={diff ? `题库 ${diff.baseline_question_set_version}` : "需至少 2 次已完成批次"}
          metaText="同冻结问题集基线"
        />
        <KpiCard
          label="复测提及率 M"
          value={diff ? (diff.retest_metrics.mention_rate * 100).toFixed(1) : "N/A"}
          unit={diff ? "%" : undefined}
          tagText={deltaPp ? `${Number(deltaPp) >= 0 ? "+" : ""}${deltaPp}pp` : "待复测"}
          tagTone={deltaPp && Number(deltaPp) >= 0 ? "ok" : "neutral"}
          deltaText={diff ? `题库 ${diff.retest_question_set_version}` : "请完成同口径复测"}
          metaText="绝对变化用百分点（pp）表述"
        />
        <KpiCard
          label="DiD 净提升"
          value={didPp ?? "N/A"}
          unit={didPp ? "pp" : undefined}
          tagText={diff?.did_mention_rate.is_statistically_positive ? "统计显著" : "观察中"}
          tagTone={diff?.did_mention_rate.is_statistically_positive ? "ok" : "brand"}
          deltaText={
            diff
              ? `实验 ${diff.did_mention_rate.treatment_questions} 题 vs 对照 ${diff.did_mention_rate.control_questions} 题`
              : "剔除对照组自然波动"
          }
          metaText="对照组双重差分净效应"
        />
        <KpiCard
          label="引用命中铁证"
          value={String(diff?.retest_citation_hits.length ?? timeline?.action_hit_summary.total_post_publish_citation_hits ?? 0)}
          unit="条"
          tagText="URL 命中"
          tagTone="brand"
          deltaText={`关联执行动作 ${diff?.actions_between_runs.length ?? timeline?.action_markers.length ?? 0} 条`}
          metaText="点击查看优化执行台账"
          onClick={() => onNavigate("execute")}
        />
      </div>

      <div className="sec-title sec-gap">
        <span className="n">02</span>同口径对比、原文变化与可比性检查
      </div>
      <div className="dash">
        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>基线与复测对比</h2>
                <p className="sub">固定冻结问题集 · 同通道同轮次 · 含 Bootstrap 95%CI</p>
              </div>
              <button type="button" className="geo-link" onClick={() => setShowPerfTbl((v) => !v)}>
                {showPerfTbl ? "收起数据表" : "查看数据表"}
              </button>
            </div>
            {diff ? (
              <>
                <EChartBox option={barOption} height={260} />
                <div className="card-foot">
                  <span><b>绝对变化</b> {Number(deltaPp) >= 0 ? `+${deltaPp}` : deltaPp}pp</span>
                  <span><b>DiD 净效应</b> {Number(didPp) >= 0 ? `+${didPp}` : didPp}pp</span>
                  <span><b>样本量</b> n={diff.retest_metrics.sample_count}</span>
                </div>
                {showPerfTbl && (
                  <table className="geo-tbl">
                    <thead>
                      <tr><th>指标</th><th>基线期</th><th>复测期</th><th>DiD 净变化</th></tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>提及率 M</td>
                        <td>{pct(diff.baseline_metrics.mention_rate)}</td>
                        <td>{pct(diff.retest_metrics.mention_rate)}</td>
                        <td>{didPp}pp</td>
                      </tr>
                      <tr>
                        <td>推荐率 R</td>
                        <td>{pct(diff.baseline_metrics.recommendation_rate)}</td>
                        <td>{pct(diff.retest_metrics.recommendation_rate)}</td>
                        <td>—</td>
                      </tr>
                    </tbody>
                  </table>
                )}
              </>
            ) : (
              <EmptyChartHint
                title="尚缺足够复测批次"
                desc={`当前已完成批次为 ${completedRuns.length} 次，至少需要 2 次已完成评估批次（基线 + 复测）方可生成前后对比与 DiD 归因。`}
                adminTab="audit_run"
                actionLabel="前往后台发起复测"
                onOpenAdmin={onOpenAdmin}
              />
            )}
          </section>

          {firstCompare && (
            <section className="geo-card">
              <div className="card-head">
                <div>
                  <h2>优化前后 AI 回答并排对比（代表题）</h2>
                  <p className="sub">问题：{firstCompare.question_text}</p>
                </div>
                <span className={`geo-tag ${firstCompare.change_status === "improved" ? "ok" : "neutral"}`}>
                  {firstCompare.change_status === "improved" ? "明显改善" : firstCompare.change_status}
                </span>
              </div>
              <div className="split-2">
                <div className="split-box">
                  <h3>优化前 · 基线回答（提及 {pct(firstCompare.baseline_mention_rate)}）</h3>
                  <p>{firstCompare.baseline_answer?.answer_text ?? "基线期无代表回答记录。"}</p>
                </div>
                <div className="split-box">
                  <h3>优化后 · 复测回答（提及 {pct(firstCompare.retest_mention_rate)}）</h3>
                  <p>{firstCompare.retest_answer?.answer_text ?? "复测期无代表回答记录。"}</p>
                </div>
              </div>
            </section>
          )}

          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>本周期可带走的结论规范</h2>
                <p className="sub">只陈述在本问题集、本平台、本周期观察到的真实数据</p>
              </div>
            </div>
            <div className="split-2">
              <div className="split-box">
                <h3>允许这样写</h3>
                <p>
                  {diff
                    ? `「同一冻结问题集，基线期提及率 ${pct(diff.baseline_metrics.mention_rate)}，本期 ${pct(diff.retest_metrics.mention_rate)}，剔除对照组波动后 DiD 净变化 ${didPp}pp。」`
                    : "「同一冻结问题集、同平台、同口径下观察到提及率与推荐率的真实变化，并附 95% 置信区间。」"}
                </p>
              </div>
              <div className="split-box">
                <h3>不允许这样写</h3>
                <p>「本平台使提及率提升 171%」「保证全网排名第一」「必定带来多少询盘」——承诺绝对效果与确定性排名均属红线。</p>
              </div>
            </div>
          </section>
        </div>

        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>可比性检查清单</h2>
                <p className="sub">条件不够，只能说「观察到变化」</p>
              </div>
            </div>
            <table className="geo-tbl" style={{ marginTop: 0 }}>
              <thead>
                <tr><th>检查项</th><th>结果</th></tr>
              </thead>
              <tbody>
                <tr>
                  <td>同一组冻结问题</td>
                  <td><span className={`geo-tag ${diff?.question_set_changed ? "warn" : "ok"}`}>{diff ? (diff.question_set_changed ? "⚠ 版本不同" : "✓ 一致") : "待复测"}</span></td>
                </tr>
                <tr>
                  <td>通道模型指纹</td>
                  <td><span className={`geo-tag ${diff?.fingerprint_changed || timeline?.has_fingerprint_drift ? "warn" : "ok"}`}>{diff?.fingerprint_changed || timeline?.has_fingerprint_drift ? "⚠ 已标断点" : "✓ 一致"}</span></td>
                </tr>
                <tr>
                  <td>对照组设置</td>
                  <td><span className={`geo-tag ${(diff?.did_mention_rate.control_questions ?? 0) > 0 ? "ok" : "neutral"}`}>{diff ? `${diff.did_mention_rate.control_questions} 题对照` : "待复测"}</span></td>
                </tr>
                <tr>
                  <td>执行动作留痕</td>
                  <td><span className="geo-tag brand">{diff?.actions_between_runs.length ?? timeline?.action_markers.length ?? 0} 条动作</span></td>
                </tr>
                <tr>
                  <td>统计显著性（DiD）</td>
                  <td><span className={`geo-tag ${diff?.did_mention_rate.is_statistically_positive ? "ok" : "neutral"}`}>{diff?.did_mention_rate.is_statistically_positive ? "✓ 显著正向" : "待积累样本"}</span></td>
                </tr>
              </tbody>
            </table>
          </section>

          <StatusSpecCard />
        </div>
      </div>
    </div>
  );
};
