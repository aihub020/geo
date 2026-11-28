import React, { useMemo, useState } from "react";
import type { EChartsCoreOption } from "echarts";
import { EChartBox } from "../components/ui/EChartBox";
import { ExecutionGuideCard, type ExecutionProgress } from "../components/ui/ExecutionGuideCard";
import { KpiCard } from "../components/ui/KpiCard";
import type { DrillMetricCode } from "../components/ui/EvidenceDetailView";
import type { AdminTabKey, NavKey } from "../config/navigationConfig";
import type { ExpiryAlertResult } from "../services/factApi";
import type { HallucinationRiskItem } from "../services/judgeApi";
import type { MetricsOverviewResult, MetricsTimelineResult } from "../services/reportApi";
import type { BudgetSummary, ChannelSummaryItem, MonitoringRunItem } from "../services/runApi";
import type { ConflictCheckResult, WorkspaceItem } from "../services/workspaceApi";

interface OverviewPageProps {
  workspace: WorkspaceItem | null;
  overview: MetricsOverviewResult | null;
  timeline: MetricsTimelineResult | null;
  runs: MonitoringRunItem[];
  channels: ChannelSummaryItem[];
  budget: BudgetSummary | null;
  expiryAlerts: ExpiryAlertResult | null;
  hallucinations: HallucinationRiskItem[];
  conflictResult: ConflictCheckResult | null;
  progress: ExecutionProgress;
  onDrill: (code: DrillMetricCode) => void;
  onOpenCostConfirm: () => void;
  onOpenQuickDiag: () => void;
  onNavigate: (key: NavKey) => void;
  onOpenAdmin: (tab: AdminTabKey) => void;
}

function pctNum(v: number | undefined | null): string {
  if (v === undefined || v === null || Number.isNaN(v)) return "—";
  return (v * 100).toFixed(1);
}

function fmtCi(ci: [number, number] | undefined): string {
  if (!ci) return "—";
  return `[${(ci[0] * 100).toFixed(1)}, ${(ci[1] * 100).toFixed(1)}]`;
}

export const OverviewPage: React.FC<OverviewPageProps> = ({
  workspace,
  overview,
  timeline,
  runs,
  channels,
  budget,
  expiryAlerts,
  hallucinations,
  conflictResult,
  progress,
  onDrill,
  onOpenCostConfirm,
  onOpenQuickDiag,
  onNavigate,
  onOpenAdmin,
}) => {
  const [showTrendTbl, setShowTrendTbl] = useState(false);
  const [showPlatTbl, setShowPlatTbl] = useState(false);
  const [showFunnelTbl, setShowFunnelTbl] = useState(false);

  const sm = overview?.self_metrics;
  const hasSamples = Boolean(sm && sm.sample_count > 0);
  const runPoints = timeline?.run_points ?? [];

  const trendOption = useMemo<EChartsCoreOption>(() => {
    const labels = runPoints.map((p) => p.x_label);
    const mentionData = runPoints.map((p) => Number((p.mention_rate * 100).toFixed(1)));
    const recData = runPoints.map((p) => Number((p.recommendation_rate * 100).toFixed(1)));
    const markLines = (timeline?.action_markers ?? [])
      .filter((m) => m.aligned_x_label)
      .map((m) => ({
        xAxis: m.aligned_x_label as string,
        name: m.action_type_label,
        lineStyle: { color: "#9A6316", type: "dashed" as const },
        label: { formatter: m.action_type_label, color: "#9A6316", fontSize: 11 },
      }));

    return {
      tooltip: { trigger: "axis", valueFormatter: (v: unknown) => `${v}%` },
      legend: { bottom: 0, textStyle: { color: "#4A5768", fontSize: 12 } },
      grid: { top: 24, left: 48, right: 24, bottom: 42 },
      xAxis: {
        type: "category",
        data: labels,
        axisLine: { lineStyle: { color: "#E6EBF2" } },
        axisLabel: { color: "#5F6B7E", fontSize: 12 },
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
          name: "我方提及率 M",
          type: "line",
          smooth: true,
          data: mentionData,
          itemStyle: { color: "#1B4D8F" },
          lineStyle: { width: 3, color: "#1B4D8F" },
          areaStyle: {
            color: {
              type: "linear",
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: "rgba(59,114,217,0.22)" },
                { offset: 1, color: "rgba(59,114,217,0.0)" },
              ],
            },
          },
          markLine: markLines.length > 0 ? { symbol: "none", data: markLines } : undefined,
        },
        {
          name: "我方推荐率 R",
          type: "line",
          smooth: true,
          data: recData,
          itemStyle: { color: "#5B8DEF" },
          lineStyle: { width: 2.2, type: "dashed", color: "#5B8DEF" },
        },
      ],
    };
  }, [runPoints, timeline?.action_markers]);

  const selfOwnedDomains = (overview?.source_battlemap?.top_domains ?? []).filter(
    (d) => d.is_self_owned
  );
  const selfOwnedCitations = selfOwnedDomains.reduce((acc, d) => acc + d.count, 0);
  const totalCitations = overview?.source_battlemap?.total_citations ?? 0;

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="eyebrow">Workspace · 可见性总览</div>
          <h1>可见性总览</h1>
          <p className="lede">
            当前工作区「{workspace?.name ?? "未选择"}」在冻结问题集下的真实 AI 可见度、通道表现与风控待办。
          </p>
        </div>
        <div className="actions">
          <button type="button" className="geo-btn" onClick={onOpenQuickDiag}>
            ⚡ 一键企业诊断
          </button>
          <button type="button" className="geo-btn" onClick={() => onNavigate("report")}>
            导出体检报告
          </button>
          <button type="button" className="geo-btn primary" onClick={onOpenCostConfirm}>
            重新采样
          </button>
        </div>
      </div>

      <div className="sec-title">
        <span className="n">01</span>核心指标 · 点击任一卡片查看后端口径与原始回答铁证
      </div>
      <div className="kpi-row">
        <KpiCard
          label="曝光率 E"
          value={hasSamples ? pctNum(sm?.exposure_rate) : "N/A"}
          unit={hasSamples ? "%" : undefined}
          tagText={hasSamples ? "宽口径" : "暂无样本"}
          tagTone={hasSamples ? "brand" : "neutral"}
          deltaText={hasSamples ? `有效题数 ${sm?.question_count ?? 0} 题` : "请先发起采样"}
          metaText={
            hasSamples
              ? `n=${sm?.sample_count} · 95%CI ${fmtCi(sm?.ci_bootstrap?.exposure_rate)} · ${overview?.judge_version ?? "v1"}`
              : "暂无有效样本，不画 0%"
          }
          onClick={() => onDrill("EXPOSURE_RATE")}
        />
        <KpiCard
          label="提及率 M"
          value={hasSamples ? pctNum(sm?.mention_rate) : "N/A"}
          unit={hasSamples ? "%" : undefined}
          tagText={hasSamples ? "核心" : "暂无样本"}
          tagTone={hasSamples ? "ok" : "neutral"}
          deltaText={hasSamples ? `加权可见度 ${pctNum(sm?.weighted_visibility)}%` : "等待评估批次"}
          metaText={
            hasSamples
              ? `n=${sm?.sample_count} · 95%CI ${fmtCi(sm?.ci_bootstrap?.mention_rate)}`
              : "后端 metrics/ 纯函数统一计算"
          }
          onClick={() => onDrill("BRAND_MENTION_RATE")}
        />
        <KpiCard
          label="推荐率 R"
          value={hasSamples ? pctNum(sm?.recommendation_rate) : "N/A"}
          unit={hasSamples ? "%" : undefined}
          tagText={
            hallucinations.length > 0 ? `风险 ${hallucinations.length}` : hasSamples ? "已校验" : "暂无样本"
          }
          tagTone={hallucinations.length > 0 ? "warn" : hasSamples ? "ok" : "neutral"}
          deltaText={hasSamples ? `声量份额 SoV ${pctNum(sm?.share_of_voice)}%` : "防倒挂 E ≥ M ≥ R"}
          metaText={
            hasSamples
              ? `n=${sm?.sample_count} · 95%CI ${fmtCi(sm?.ci_bootstrap?.recommendation_rate)}`
              : "未检出倒挂异常"
          }
          onClick={() => onDrill("BRAND_RECOMMEND_RATE")}
        />
        <KpiCard
          label="首选率 Top1"
          value={hasSamples ? pctNum(sm?.top1_rate) : "N/A"}
          unit={hasSamples ? "%" : undefined}
          tagText={budget ? `预算余 ¥${budget.remaining_budget_cny.toFixed(0)}` : "首选顺位"}
          tagTone="neutral"
          deltaText={
            budget
              ? `本月已用 ¥${budget.monthly_spent_cny.toFixed(2)} / ¥${budget.monthly_budget_cny.toFixed(0)}`
              : "等待预算汇总"
          }
          metaText={`累计实测批次 ${runs.length} 次 · 活跃通道 ${channels.filter((c) => c.is_active).length} 个`}
          onClick={() => onDrill("BRAND_FIRST_CHOICE_RATE")}
        />
      </div>

      <div className="sec-title sec-gap">
        <span className="n">02</span>趋势与结构
      </div>
      <div className="dash">
        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>品牌可见性趋势（叠加执行动作标线）</h2>
                <p className="sub">按评估批次时间轴呈现，悬停可查看精确百分比与动作节点</p>
              </div>
              <button
                type="button"
                className="geo-link"
                onClick={() => setShowTrendTbl((v) => !v)}
              >
                {showTrendTbl ? "收起数据表" : "查看数据表"}
              </button>
            </div>
            {runPoints.length > 0 ? (
              <EChartBox option={trendOption} height={275} />
            ) : (
              <div className="empty-card">
                <span className="empty-ico">∅</span>
                <div>
                  <h3>暂无趋势批次数据</h3>
                  <p>当前工作区尚未完成有效评估批次，不画 0% 折线。点击右上角「重新采样」即可生成首条真实趋势点。</p>
                </div>
              </div>
            )}
            <div className="card-foot">
              <span>
                <b>评估批次</b> {runPoints.length} 次
              </span>
              <span>
                <b>执行动作标线</b> {timeline?.action_markers?.length ?? 0} 条
              </span>
              <span>
                <b>通道漂移</b> {timeline?.has_fingerprint_drift ? "检测到模型指纹变化" : "未漂移"}
              </span>
            </div>
            {showTrendTbl && runPoints.length > 0 && (
              <table className="geo-tbl">
                <thead>
                  <tr>
                    <th>批次标签</th>
                    <th>通道</th>
                    <th>提及率 M</th>
                    <th>推荐率 R</th>
                    <th>样本 n</th>
                  </tr>
                </thead>
                <tbody>
                  {runPoints.map((pt) => (
                    <tr key={pt.run_id}>
                      <td>{pt.x_label}</td>
                      <td>{pt.channel_name}</td>
                      <td>{pctNum(pt.mention_rate)}%</td>
                      <td>{pctNum(pt.recommendation_rate)}%</td>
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
                <h2>分通道与竞品声量表现</h2>
                <p className="sub">基于当前工作区最新批次的实体对比与通道状态</p>
              </div>
              <button
                type="button"
                className="geo-link"
                onClick={() => setShowPlatTbl((v) => !v)}
              >
                {showPlatTbl ? "收起数据表" : "查看数据表"}
              </button>
            </div>
            {(overview?.entity_comparison?.length ?? 0) > 0 ? (
              <div className="stack-list">
                {overview!.entity_comparison.map((ent, idx) => (
                  <div key={ent.entity_id} className="bar-row">
                    <span>
                      {ent.entity_name}
                      {ent.role === "self" ? "（我方）" : ""}
                    </span>
                    <div className="bar-track">
                      <i
                        style={{
                          width: `${Math.min(100, ent.mention_rate * 100)}%`,
                          background: ent.role === "self" ? "#1B4D8F" : idx % 2 === 0 ? "#5B8DEF" : "#9FBFEF",
                        }}
                      />
                    </div>
                    <span className="bar-val">{pctNum(ent.mention_rate)}%</span>
                  </div>
                ))}
              </div>
            ) : (
              <p style={{ color: "var(--t3)", margin: 0 }}>
                暂无实体对比数据，请先在「企业与项目」登记品牌/竞品并完成一次采样。
              </p>
            )}
            <div className="card-foot">
              <span>
                <b>已配置通道</b> {channels.length} 个
              </span>
              <span>
                <b>启用中</b> {channels.filter((c) => c.is_active).length} 个
              </span>
            </div>
            {showPlatTbl && (
              <table className="geo-tbl">
                <thead>
                  <tr>
                    <th>通道名称</th>
                    <th>类型</th>
                    <th>模型</th>
                    <th>状态</th>
                  </tr>
                </thead>
                <tbody>
                  {channels.map((ch) => (
                    <tr key={ch.id}>
                      <td>{ch.name}</td>
                      <td>{ch.kind}</td>
                      <td>{ch.model_id}</td>
                      <td>
                        <span className={`geo-tag ${ch.is_active ? "ok" : "neutral"}`}>
                          {ch.is_active ? "正常启用" : "停用"}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </div>

        <div className="col-stack">
          <section
            className="geo-card clickable"
            onClick={() => onDrill("EXPOSURE_RATE")}
          >
            <div className="card-head">
              <div>
                <h2>三率漏斗（防倒挂校验）</h2>
                <p className="sub">曝光 E → 提及 M → 推荐 R，共用同一批回答</p>
              </div>
              <button
                type="button"
                className="geo-link"
                onClick={(e) => {
                  e.stopPropagation();
                  setShowFunnelTbl((v) => !v);
                }}
              >
                {showFunnelTbl ? "收起口径" : "查看口径"}
              </button>
            </div>
            {[
              {
                name: "曝光率 E",
                val: sm?.exposure_rate ?? 0,
                ci: fmtCi(sm?.ci_bootstrap?.exposure_rate),
                bg: "linear-gradient(90deg,#1B4D8F,#3B72D9)",
              },
              {
                name: "提及率 M",
                val: sm?.mention_rate ?? 0,
                ci: fmtCi(sm?.ci_bootstrap?.mention_rate),
                bg: "linear-gradient(90deg,#3B72D9,#7BA5F0)",
              },
              {
                name: "推荐率 R",
                val: sm?.recommendation_rate ?? 0,
                ci: fmtCi(sm?.ci_bootstrap?.recommendation_rate),
                bg: "linear-gradient(90deg,#7BA5F0,#AFCBF3)",
              },
            ].map((row) => (
              <div key={row.name} className="funnel-item">
                <div className="funnel-top">
                  <span className="funnel-name">{row.name}</span>
                  <span className="funnel-val">{hasSamples ? `${pctNum(row.val)}%` : "N/A"}</span>
                </div>
                <div className="track">
                  <i style={{ width: hasSamples ? `${Math.min(100, row.val * 100)}%` : "0%", background: row.bg }} />
                </div>
                <div className="funnel-sub">
                  {hasSamples ? `n=${sm?.sample_count} · 95%CI ${row.ci}` : "暂无有效样本"}
                </div>
              </div>
            ))}
            <div className="card-foot">
              <span>分母 {sm?.sample_count ?? 0} · 后端单一计算源</span>
            </div>
            {showFunnelTbl && hasSamples && (
              <table className="geo-tbl" onClick={(e) => e.stopPropagation()}>
                <thead>
                  <tr>
                    <th>指标</th>
                    <th>当前值</th>
                    <th>95%CI</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>曝光率 E</td>
                    <td>{pctNum(sm?.exposure_rate)}%</td>
                    <td>{fmtCi(sm?.ci_bootstrap?.exposure_rate)}</td>
                  </tr>
                  <tr>
                    <td>提及率 M</td>
                    <td>{pctNum(sm?.mention_rate)}%</td>
                    <td>{fmtCi(sm?.ci_bootstrap?.mention_rate)}</td>
                  </tr>
                  <tr>
                    <td>推荐率 R</td>
                    <td>{pctNum(sm?.recommendation_rate)}%</td>
                    <td>{fmtCi(sm?.ci_bootstrap?.recommendation_rate)}</td>
                  </tr>
                </tbody>
              </table>
            )}
          </section>

          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>待处理事项与风控预警</h2>
                <p className="sub">整合排他冲突、证书到期、AI 幻觉排雷与复测提醒</p>
              </div>
              <button type="button" className="geo-link" onClick={() => onNavigate("execute")}>
                前往执行台账
              </button>
            </div>

            {conflictResult?.has_conflict ? (
              <div className="notice-box danger">
                <strong>排他冲突告警：</strong>
                {conflictResult.conflicts.map((c) => c.reason).join("；")}
              </div>
            ) : (
              <div className="notice-box ok">
                <strong>排他冲突扫描正常：</strong>当前工作区无同行业同品类排他冲突。
              </div>
            )}

            {(expiryAlerts?.expired_count ?? 0) + (expiryAlerts?.expiring_soon_count ?? 0) > 0 && (
              <div className="todo-item">
                <span className="todo-pr p0">P0</span>
                <div className="todo-txt">
                  资质/事实卡临期预警：{expiryAlerts?.expired_count ?? 0} 项已过期，
                  {expiryAlerts?.expiring_soon_count ?? 0} 项 30 天内到期
                  <small>请前往「内容生产」更新检测报告或涉水/ISO 批件</small>
                </div>
                <button type="button" className="geo-link" onClick={() => onNavigate("content")}>
                  处理
                </button>
              </div>
            )}

            {hallucinations.length > 0 && (
              <div className="todo-item">
                <span className="todo-pr p0">P0</span>
                <div className="todo-txt">
                  AI 幻觉与负面风险：检出 {hallucinations.length} 条冲突回答
                  <small>首条：{hallucinations[0].question_text}</small>
                </div>
                <button type="button" className="geo-link" onClick={() => onDrill("HALLUCINATION")}>
                  查看
                </button>
              </div>
            )}

            {timeline?.retest_due && (
              <div className="todo-item">
                <span className="todo-pr p1">P1</span>
                <div className="todo-txt">
                  距离上次实测已满 {timeline.days_since_last_run ?? 0} 天，建议发起同口径复测
                  <small>复测周期设定为每 {timeline.retest_interval_days} 天一次</small>
                </div>
                <button type="button" className="geo-link" onClick={onOpenCostConfirm}>
                  去复测
                </button>
              </div>
            )}

            {hallucinations.length === 0 &&
              (expiryAlerts?.expired_count ?? 0) + (expiryAlerts?.expiring_soon_count ?? 0) === 0 &&
              !timeline?.retest_due && (
                <p style={{ color: "var(--t3)", fontSize: 14, margin: "8px 0 0" }}>
                  当前无紧急待处理风险项，请按下方「下一步优化执行路线」推进。
                </p>
              )}
          </section>

          <ExecutionGuideCard
            progress={progress}
            onNavigate={onNavigate}
            onOpenAdmin={onOpenAdmin}
            onOpenCostConfirm={onOpenCostConfirm}
          />
        </div>
      </div>

      <section className="geo-card" style={{ marginTop: 20 }}>
        <div className="card-head">
          <div>
            <h2>官网/自有档案引用率</h2>
            <p className="sub">OFFICIAL_SITE_CITATION_RATE · 仅统计可归属至我方自有域名的 AI 引用</p>
          </div>
        </div>
        {totalCitations > 0 && selfOwnedCitations > 0 ? (
          <div>
            <div style={{ fontSize: 28, fontWeight: 700, color: "var(--brand)" }}>
              {((selfOwnedCitations / totalCitations) * 100).toFixed(1)}%{" "}
              <span style={{ fontSize: 14, color: "var(--t2)", fontWeight: 500 }}>
                （{selfOwnedCitations} / {totalCitations} 条 AI 引用命中自有域名）
              </span>
            </div>
            <div className="card-foot">
              <span>命中域名：{selfOwnedDomains.map((d) => `${d.domain}(${d.count})`).join(" / ")}</span>
            </div>
          </div>
        ) : (
          <div className="empty-card">
            <span className="empty-ico">∅</span>
            <div>
              <h3>暂无有效样本</h3>
              <p>
                当前批次尚未捕获到归属我方官网或 L1 自有档案域名的 AI 引用链接。这里不显示 0%，也不画趋势线。
              </p>
              <button type="button" className="geo-btn sm" onClick={() => onNavigate("questions")}>
                前往问题库调整后再采集
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
};
