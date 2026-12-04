import type * as echarts from "echarts";
import { DEFAULT_THEME_TOKENS } from "../config/themeConfig";
import type { TimelineActionMarker, TimelineRunPoint } from "../services/reportApi";

export function buildTimelineTrendOption(
  runPoints: TimelineRunPoint[]
): echarts.EChartsCoreOption {
  const c = DEFAULT_THEME_TOKENS.colors;
  const seriesDefs: Array<{
    name: string;
    pick: (pt: TimelineRunPoint) => number;
    color: string;
  }> = [
    { name: "曝光率", pick: (pt) => pt.exposure_rate, color: c.primary },
    { name: "提及率", pick: (pt) => pt.mention_rate, color: c.primary_hover },
    { name: "推荐率", pick: (pt) => pt.recommendation_rate, color: c.success },
    { name: "加权可见度", pick: (pt) => pt.weighted_visibility, color: c.warning },
  ];

  return {
    tooltip: { trigger: "axis" },
    legend: { top: 0, data: seriesDefs.map((s) => s.name) },
    grid: { left: 46, right: 20, top: 38, bottom: 28 },
    xAxis: {
      type: "category",
      data: runPoints.map((pt) => pt.x_label),
      axisLabel: { color: c.text_secondary },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
      axisLabel: { formatter: "{value}%", color: c.text_secondary },
    },
    series: seriesDefs.map((s) => ({
      name: s.name,
      type: "line",
      smooth: true,
      data: runPoints.map((pt) => Number((s.pick(pt) * 100).toFixed(1))),
      itemStyle: { color: s.color },
    })),
  };
}

export interface CompetitorBarItem {
  entity_id: string;
  entity_name: string;
  role: string;
  recommendation_pct: number;
  mention_pct: number;
}

export function buildHomeCompetitorBarOption(
  bars: CompetitorBarItem[]
): echarts.EChartsCoreOption {
  const c = DEFAULT_THEME_TOKENS.colors;
  const topBars = bars.slice(0, 8);
  return {
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      valueFormatter: (v: unknown) => `${v}%`,
    },
    legend: { top: 0, data: ["AI 提及率 (%)", "AI 推荐率 (%)"] },
    grid: { left: 48, right: 20, top: 38, bottom: 32 },
    xAxis: {
      type: "category",
      data: topBars.map((b) => (b.role === "self" ? `★ ${b.entity_name}` : b.entity_name)),
      axisLabel: { color: c.text_secondary, interval: 0, rotate: topBars.length > 4 ? 15 : 0 },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
      axisLabel: { formatter: "{value}%", color: c.text_secondary },
    },
    series: [
      {
        name: "AI 提及率 (%)",
        type: "bar",
        barMaxWidth: 28,
        data: topBars.map((b) => ({
          value: Number(b.mention_pct.toFixed(1)),
          itemStyle: { color: b.role === "self" ? c.primary : "#94a3b8" },
        })),
      },
      {
        name: "AI 推荐率 (%)",
        type: "bar",
        barMaxWidth: 28,
        data: topBars.map((b) => ({
          value: Number(b.recommendation_pct.toFixed(1)),
          itemStyle: { color: b.role === "self" ? c.success : "#cbd5e1" },
        })),
      },
    ],
  };
}

export function buildDidComparisonBarOption(
  treatmentMentionDelta: number,
  controlMentionDelta: number,
  didMention: number,
  treatmentVisDelta: number,
  controlVisDelta: number,
  didVis: number,
  invalidated: boolean
): echarts.EChartsOption {
  const c = DEFAULT_THEME_TOKENS.colors;
  return {
    tooltip: { trigger: "axis", valueFormatter: (v) => `${v}%` },
    legend: { top: 0, data: ["提及率变化", "综合可见度变化"] },
    grid: { left: 52, right: 24, top: 40, bottom: 30 },
    xAxis: {
      type: "category",
      data: ["重点优化词变化", "参考对照词变化", "实际提升幅度"],
    },
    yAxis: { type: "value", axisLabel: { formatter: "{value}%" } },
    series: [
      {
        name: "提及率变化",
        type: "bar",
        barMaxWidth: 36,
        data: [
          Number((treatmentMentionDelta * 100).toFixed(1)),
          Number((controlMentionDelta * 100).toFixed(1)),
          Number((didMention * 100).toFixed(1)),
        ],
        itemStyle: { color: invalidated ? c.text_muted : c.primary },
      },
      {
        name: "综合可见度变化",
        type: "bar",
        barMaxWidth: 36,
        data: [
          Number((treatmentVisDelta * 100).toFixed(1)),
          Number((controlVisDelta * 100).toFixed(1)),
          Number((didVis * 100).toFixed(1)),
        ],
        itemStyle: { color: invalidated ? c.border : c.success },
      },
    ],
  };
}

export function buildTrendMarkLineChartOption(
  runPoints: TimelineRunPoint[],
  actionMarkers: TimelineActionMarker[]
): echarts.EChartsOption {
  const c = DEFAULT_THEME_TOKENS.colors;
  const xLabels = runPoints.map((pt) => pt.x_label);
  const markLineData = actionMarkers
    .filter((m) => m.aligned_x_label && xLabels.includes(m.aligned_x_label))
    .map((m) => ({
      xAxis: m.aligned_x_label as string,
      name: `${m.action_type_label}（${m.platform}）`,
      lineStyle: {
        color: m.is_hit ? c.success : c.warning,
        type: "dashed" as const,
        width: 2,
      },
      label: {
        formatter: () =>
          `${m.platform}${m.is_hit ? ` ✓命中${m.post_publish_hit_count}` : ""}`,
        color: m.is_hit ? c.success : c.warning,
        position: "insideEndTop" as const,
      },
    }));

  return {
    tooltip: { trigger: "axis" },
    legend: { top: 0, data: ["曝光率", "提及率", "推荐率", "综合可见度"] },
    grid: { left: 48, right: 28, top: 46, bottom: 36 },
    xAxis: {
      type: "category",
      data: xLabels,
      axisLabel: { color: c.text_secondary },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
      axisLabel: { formatter: "{value}%", color: c.text_secondary },
    },
    series: [
      {
        name: "曝光率",
        type: "line",
        smooth: true,
        data: runPoints.map((pt) => Number((pt.exposure_rate * 100).toFixed(1))),
        itemStyle: { color: c.primary },
        markLine: markLineData.length > 0 ? { symbol: ["none", "none"], data: markLineData } : undefined,
      },
      {
        name: "提及率",
        type: "line",
        smooth: true,
        data: runPoints.map((pt) => ({
          value: Number((pt.mention_rate * 100).toFixed(1)),
          itemStyle: pt.fingerprint_changed_from_prev
            ? { color: c.danger }
            : { color: c.primary_hover },
        })),
        lineStyle: { color: c.primary_hover },
      },
      {
        name: "推荐率",
        type: "line",
        smooth: true,
        data: runPoints.map((pt) => Number((pt.recommendation_rate * 100).toFixed(1))),
        itemStyle: { color: c.success },
      },
      {
        name: "综合可见度",
        type: "line",
        smooth: true,
        data: runPoints.map((pt) => Number((pt.weighted_visibility * 100).toFixed(1))),
        itemStyle: { color: c.warning },
      },
    ],
  };
}
