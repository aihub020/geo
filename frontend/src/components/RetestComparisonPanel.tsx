import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import {
  Alert,
  Button,
  Card,
  Col,
  Divider,
  Empty,
  Modal,
  Row,
  Segmented,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  ArrowDownOutlined,
  ArrowUpOutlined,
  CheckCircleOutlined,
  DownloadOutlined,
  FilePdfOutlined,
  LinkOutlined,
  PrinterOutlined,
  ReloadOutlined,
  SwapOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { MonitoringRunItem } from "../services/runApi";
import type { WorkspaceItem } from "../services/workspaceApi";
import {
  type MetricsDiffResult,
  type MetricsTimelineResult,
  type MonthlyAssessmentReportResult,
  type QuestionSideBySideItem,
  type RepresentativeAnswerPayload,
  exportMonthlyAssessmentReport,
  fetchMetricsDiff,
  fetchMetricsTimeline,
} from "../services/reportApi";

const { Text, Paragraph } = Typography;

interface RetestComparisonPanelProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem;
  runs: MonitoringRunItem[];
}

const pct = (val: number | null | undefined) =>
  val === null || val === undefined ? "-" : `${(val * 100).toFixed(1)}%`;

const signedPct = (val: number | null | undefined) => {
  if (val === null || val === undefined) return "-";
  const num = val * 100;
  return `${num > 0 ? "+" : ""}${num.toFixed(1)}%`;
};

const GROUP_LABELS: Record<string, { label: string; color: string }> = {
  treatment: { label: "实验组", color: "blue" },
  control: { label: "对照组", color: "purple" },
  explore: { label: "探索组", color: "default" },
};

const STANCE_LABELS: Record<string, { label: string; color: string }> = {
  positive: { label: "正向推荐", color: "success" },
  neutral: { label: "中性提及", color: "default" },
  negative: { label: "负面警示", color: "error" },
};

function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function renderHighlightedText(
  text: string,
  terms: string[],
  highlightBg: string,
  highlightColor: string
): React.ReactNode {
  if (!text) return <Text type="secondary">（无有效回答正文）</Text>;
  const validTerms = terms.filter((t) => t.trim().length > 0);
  if (validTerms.length === 0) return text;
  const pattern = new RegExp(`(${validTerms.map(escapeRegExp).join("|")})`, "gi");
  const parts = text.split(pattern);
  return parts.map((part, idx) => {
    const matched = validTerms.some((t) => t.toLowerCase() === part.toLowerCase());
    if (matched) {
      return (
        <mark
          key={`${idx}-${part}`}
          style={{
            backgroundColor: highlightBg,
            color: highlightColor,
            padding: "0 3px",
            borderRadius: "3px",
            fontWeight: 600,
          }}
        >
          {part}
        </mark>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export const RetestComparisonPanel: React.FC<RetestComparisonPanelProps> = ({
  tokens,
  activeWorkspace,
  runs,
}) => {
  const [timeline, setTimeline] = useState<MetricsTimelineResult | null>(null);
  const [loadingTimeline, setLoadingTimeline] = useState<boolean>(false);

  const [baselineRunId, setBaselineRunId] = useState<string | undefined>(undefined);
  const [retestRunId, setRetestRunId] = useState<string | undefined>(undefined);
  const [diffResult, setDiffResult] = useState<MetricsDiffResult | null>(null);
  const [comparing, setComparing] = useState<boolean>(false);

  // 原文并排筛选
  const [changeFilter, setChangeFilter] = useState<string>("all");
  const [groupFilter, setGroupFilter] = useState<string>("all");

  // 月度考核报告弹窗
  const [exportingMonthly, setExportingMonthly] = useState<boolean>(false);
  const [monthlyReport, setMonthlyReport] = useState<MonthlyAssessmentReportResult | null>(null);
  const [monthlyModalOpen, setMonthlyModalOpen] = useState<boolean>(false);
  const monthlyIframeRef = useRef<HTMLIFrameElement | null>(null);

  const trendChartRef = useRef<HTMLDivElement | null>(null);
  const trendChartInstRef = useRef<echarts.ECharts | null>(null);
  const didChartRef = useRef<HTMLDivElement | null>(null);
  const didChartInstRef = useRef<echarts.ECharts | null>(null);

  const loadTimeline = useCallback(async () => {
    setLoadingTimeline(true);
    try {
      const res = await fetchMetricsTimeline(activeWorkspace.id);
      setTimeline(res);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载复测趋势时间轴失败");
    } finally {
      setLoadingTimeline(false);
    }
  }, [activeWorkspace.id]);

  useEffect(() => {
    setDiffResult(null);
    void loadTimeline();
  }, [activeWorkspace.id, loadTimeline]);

  useEffect(() => {
    if (runs.length >= 2) {
      setBaselineRunId((curr) =>
        curr && runs.some((r) => r.id === curr) ? curr : runs[runs.length - 1].id
      );
      setRetestRunId((curr) => (curr && runs.some((r) => r.id === curr) ? curr : runs[0].id));
    } else if (runs.length === 1) {
      setBaselineRunId(runs[0].id);
      setRetestRunId(runs[0].id);
    } else {
      setBaselineRunId(undefined);
      setRetestRunId(undefined);
    }
  }, [runs]);

  const handleCompareRuns = async () => {
    if (!baselineRunId || !retestRunId) {
      message.warning("请分别选择基线批次与复测批次");
      return;
    }
    setComparing(true);
    try {
      const res = await fetchMetricsDiff(activeWorkspace.id, baselineRunId, retestRunId);
      setDiffResult(res);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "双批次 DiD 与原文对比失败");
    } finally {
      setComparing(false);
    }
  };

  const handleExportMonthlyReport = async () => {
    setExportingMonthly(true);
    try {
      const res = await exportMonthlyAssessmentReport(activeWorkspace.id, {
        baseline_run_id: baselineRunId,
        retest_run_id: retestRunId,
        export_pdf: true,
      });
      setMonthlyReport(res);
      setMonthlyModalOpen(true);
      message.success(`《月度考核报告（${res.period_label}）》生成并归档成功`);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出月度考核报告失败");
    } finally {
      setExportingMonthly(false);
    }
  };

  const handleDownloadMonthlyHtml = () => {
    if (!monthlyReport) return;
    const blob = new Blob([monthlyReport.html_content], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = monthlyReport.filename.replace(/\.pdf$/i, ".html");
    a.click();
    URL.revokeObjectURL(url);
  };

  // 渲染：多轮复测趋势图 + 执行动作时间轴标线叠加（ECharts）
  useEffect(() => {
    if (!trendChartRef.current || !timeline || timeline.run_points.length === 0) {
      return;
    }
    if (!trendChartInstRef.current) {
      trendChartInstRef.current = echarts.init(trendChartRef.current);
    }
    const chart = trendChartInstRef.current;
    const xLabels = timeline.run_points.map((pt) => pt.x_label);

    const markLineData = timeline.action_markers
      .filter((m) => m.aligned_x_label && xLabels.includes(m.aligned_x_label))
      .map((m) => ({
        xAxis: m.aligned_x_label as string,
        name: `${m.action_type_label}（${m.platform}）`,
        lineStyle: {
          color: m.is_hit ? tokens.colors.success : tokens.colors.warning,
          type: "dashed" as const,
          width: 2,
        },
        label: {
          formatter: () =>
            `${m.platform}${m.is_hit ? ` ✓命中${m.post_publish_hit_count}` : ""}`,
          color: m.is_hit ? tokens.colors.success : tokens.colors.warning,
          position: "insideEndTop" as const,
        },
      }));

    const option: echarts.EChartsOption = {
      tooltip: {
        trigger: "axis",
      },
      legend: {
        top: 0,
        data: ["曝光率 E", "提及率 M", "推荐率 R", "加权可见度"],
      },
      grid: {
        left: 48,
        right: 28,
        top: 46,
        bottom: 36,
      },
      xAxis: {
        type: "category",
        data: xLabels,
        axisLabel: {
          color: tokens.colors.text_secondary,
        },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 100,
        axisLabel: {
          formatter: "{value}%",
          color: tokens.colors.text_secondary,
        },
      },
      series: [
        {
          name: "曝光率 E",
          type: "line",
          smooth: true,
          data: timeline.run_points.map((pt) => Number((pt.exposure_rate * 100).toFixed(1))),
          itemStyle: { color: tokens.colors.primary },
          markLine: markLineData.length > 0 ? { symbol: ["none", "none"], data: markLineData } : undefined,
        },
        {
          name: "提及率 M",
          type: "line",
          smooth: true,
          data: timeline.run_points.map((pt) => ({
            value: Number((pt.mention_rate * 100).toFixed(1)),
            itemStyle: pt.fingerprint_changed_from_prev
              ? { color: tokens.colors.danger }
              : { color: tokens.colors.primary_hover },
          })),
          lineStyle: { color: tokens.colors.primary_hover },
        },
        {
          name: "推荐率 R",
          type: "line",
          smooth: true,
          data: timeline.run_points.map((pt) => Number((pt.recommendation_rate * 100).toFixed(1))),
          itemStyle: { color: tokens.colors.success },
        },
        {
          name: "加权可见度",
          type: "line",
          smooth: true,
          data: timeline.run_points.map((pt) => Number((pt.weighted_visibility * 100).toFixed(1))),
          itemStyle: { color: tokens.colors.warning },
        },
      ],
    };

    chart.setOption(option, true);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
    };
  }, [timeline, tokens]);

  // 渲染：对照组双重差分（DiD）对比柱状图（ECharts）
  useEffect(() => {
    if (!didChartRef.current || !diffResult) {
      return;
    }
    if (!didChartInstRef.current) {
      didChartInstRef.current = echarts.init(didChartRef.current);
    }
    const chart = didChartInstRef.current;

    const option: echarts.EChartsOption = {
      tooltip: {
        trigger: "axis",
        valueFormatter: (v) => `${v}%`,
      },
      legend: {
        top: 0,
        data: ["提及率 M 变化", "加权可见度变化"],
      },
      grid: {
        left: 52,
        right: 24,
        top: 40,
        bottom: 30,
      },
      xAxis: {
        type: "category",
        data: ["实验组均值变化", "对照组均值变化", "DiD 净提升 (T-C)"],
      },
      yAxis: {
        type: "value",
        axisLabel: { formatter: "{value}%" },
      },
      series: [
        {
          name: "提及率 M 变化",
          type: "bar",
          barMaxWidth: 36,
          data: [
            Number((diffResult.did_mention_rate.treatment_mean_delta * 100).toFixed(1)),
            Number((diffResult.did_mention_rate.control_mean_delta * 100).toFixed(1)),
            Number((diffResult.did_mention_rate.did_point * 100).toFixed(1)),
          ],
          itemStyle: {
            color: diffResult.baseline_invalidated
              ? tokens.colors.text_muted
              : tokens.colors.primary,
          },
        },
        {
          name: "加权可见度变化",
          type: "bar",
          barMaxWidth: 36,
          data: [
            Number((diffResult.did_weighted_visibility.treatment_mean_delta * 100).toFixed(1)),
            Number((diffResult.did_weighted_visibility.control_mean_delta * 100).toFixed(1)),
            Number((diffResult.did_weighted_visibility.did_point * 100).toFixed(1)),
          ],
          itemStyle: {
            color: diffResult.baseline_invalidated
              ? tokens.colors.border
              : tokens.colors.success,
          },
        },
      ],
    };

    chart.setOption(option, true);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
    };
  }, [diffResult, tokens]);

  useEffect(() => {
    return () => {
      trendChartInstRef.current?.dispose();
      trendChartInstRef.current = null;
      didChartInstRef.current?.dispose();
      didChartInstRef.current = null;
    };
  }, []);

  const filteredQuestions = useMemo(() => {
    const list = diffResult?.question_comparisons ?? [];
    return list.filter((item) => {
      if (changeFilter !== "all" && item.change_status !== changeFilter) return false;
      if (groupFilter !== "all" && item.group !== groupFilter) return false;
      return true;
    });
  }, [diffResult, changeFilter, groupFilter]);

  const renderAnswerBox = (
    title: string,
    ans: RepresentativeAnswerPayload | null,
    highlightTerms: string[],
    isRetest: boolean
  ) => (
    <Card
      size="small"
      type="inner"
      title={
        <Space wrap size={tokens.spacing.xs_px}>
          <Text strong>{title}</Text>
          {ans ? (
            <>
              <Tag color={ans.is_mentioned ? "blue" : "default"}>
                {ans.is_mentioned ? "已提及我方" : "未提及"}
              </Tag>
              {ans.is_recommended && <Tag color="green">进入推荐名单</Tag>}
              {ans.rank_position && <Tag color="gold">第 {ans.rank_position} 位</Tag>}
              <Tag color={STANCE_LABELS[ans.stance]?.color ?? "default"}>
                {STANCE_LABELS[ans.stance]?.label ?? ans.stance}
              </Tag>
            </>
          ) : (
            <Tag>无有效样本</Tag>
          )}
        </Space>
      }
      style={{
        height: "100%",
        borderColor: isRetest && ans?.is_mentioned ? tokens.colors.success : tokens.colors.border,
      }}
    >
      {ans ? (
        <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
          <Paragraph
            style={{
              marginBottom: 0,
              whiteSpace: "pre-wrap",
              maxHeight: 220,
              overflowY: "auto",
              background: tokens.colors.bg_layout,
              padding: `${tokens.spacing.sm_px}px`,
              borderRadius: `${tokens.radius.sm_px}px`,
            }}
          >
            {renderHighlightedText(
              ans.answer_text,
              highlightTerms,
              tokens.colors.warning,
              tokens.colors.bg_surface
            )}
          </Paragraph>

          <div>
            <Text type="secondary">AI 原始引用信源（{ans.citations.length} 条）：</Text>
            {ans.citations.length === 0 ? (
              <Text type="secondary"> 无引用</Text>
            ) : (
              <Space
                direction="vertical"
                size={tokens.spacing.xs_px}
                style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
              >
                {ans.citations.map((c) => (
                  <Space key={c.citation_id} wrap size={tokens.spacing.xs_px}>
                    {c.matched_action_log_id ? (
                      <Tag color="success" icon={<CheckCircleOutlined />}>
                        命中台账：{c.matched_action_platform ?? "我方发布"}
                      </Tag>
                    ) : c.is_self_owned ? (
                      <Tag color="blue">我方域名</Tag>
                    ) : (
                      <Tag>{c.domain}</Tag>
                    )}
                    <a
                      href={c.raw_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      style={{ wordBreak: "break-all", fontSize: 12 }}
                    >
                      <LinkOutlined /> {c.normalized_url || c.raw_url}
                    </a>
                  </Space>
                ))}
              </Space>
            )}
          </div>
        </Space>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="该轮无有效回答存证" />
      )}
    </Card>
  );

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      {/* 1. 多轮复测趋势图 + 执行动作时间轴标线叠加 */}
      <Card
        title="多轮复测趋势图与执行动作时间轴标线叠加"
        extra={
          <Space wrap>
            {timeline && (
              <Tag color={timeline.retest_due ? "warning" : "blue"}>
                复测节奏：每 {timeline.retest_interval_days} 天
                {timeline.days_since_last_run !== null
                  ? `（距上次已过 ${timeline.days_since_last_run} 天）`
                  : ""}
              </Tag>
            )}
            <Button
              size="small"
              icon={<ReloadOutlined />}
              loading={loadingTimeline}
              onClick={() => void loadTimeline()}
            >
              刷新趋势
            </Button>
          </Space>
        }
      >
        {timeline?.retest_due && (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: tokens.spacing.sm_px }}
            message="已到达周期复测窗口"
            description={`距上次已完成实测已超过 ${timeline.retest_interval_days} 天，建议前往「4. 摸底与体检」使用同一冻结题库与同一通道发起复测（run_type=retest）。`}
          />
        )}
        {timeline?.has_fingerprint_drift && (
          <Alert
            type="error"
            showIcon
            style={{ marginBottom: tokens.spacing.sm_px }}
            message="趋势中检测到通道指纹变化（标红节点）"
            description="相邻复测批次的通道指纹不一致，模型版本或搜索参数已变更，跨指纹对比仅作参考，请重建考核基线。"
          />
        )}
        {timeline && timeline.run_points.length > 0 ? (
          <>
            <div ref={trendChartRef} style={{ width: "100%", height: 320 }} />
            {timeline.action_markers.length > 0 && (
              <div style={{ marginTop: tokens.spacing.sm_px }}>
                <Text type="secondary">已叠加执行动作标线（{timeline.action_markers.length} 项）：</Text>
                <Space wrap size={tokens.spacing.xs_px} style={{ marginTop: tokens.spacing.xs_px }}>
                  {timeline.action_markers.map((m) => (
                    <Tag
                      key={m.action_id}
                      color={m.is_hit ? "success" : "warning"}
                      icon={m.is_hit ? <CheckCircleOutlined /> : undefined}
                    >
                      {m.action_type_label} · {m.platform}
                      {m.is_hit ? `（命中 ${m.post_publish_hit_count} 次）` : "（待命中）"}
                    </Tag>
                  ))}
                </Space>
              </div>
            )}
          </>
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="暂无已完成的多轮实测批次，完成基线与复测后将自动绘制趋势曲线并叠加执行台账动作标线。"
          />
        )}
      </Card>

      {/* 2. 双批次复测、通道指纹校验、对照组 DiD 与前后原文并排对比 */}
      <Card
        title="冻结题库复测对比 · 通道指纹校验 · 对照组 DiD 与原文并排"
        extra={
          <Space wrap>
            <Select
              placeholder="选择基线批次"
              style={{ width: 230 }}
              value={baselineRunId}
              onChange={setBaselineRunId}
              options={runs.map((r) => ({
                value: r.id,
                label: `基线：${r.channel_name ?? r.channel_key} · ${r.question_set_version ?? ""} (${new Date(r.created_at).toLocaleDateString()})`,
              }))}
            />
            <Select
              placeholder="选择复测批次"
              style={{ width: 230 }}
              value={retestRunId}
              onChange={setRetestRunId}
              options={runs.map((r) => ({
                value: r.id,
                label: `复测：${r.channel_name ?? r.channel_key} · ${r.question_set_version ?? ""} (${new Date(r.created_at).toLocaleDateString()})`,
              }))}
            />
            <Button
              type="primary"
              icon={<SwapOutlined />}
              loading={comparing}
              onClick={() => void handleCompareRuns()}
            >
              执行双批次因果对比
            </Button>
            <Button
              icon={<FilePdfOutlined />}
              loading={exportingMonthly}
              onClick={() => void handleExportMonthlyReport()}
            >
              导出《月度考核报告》PDF
            </Button>
          </Space>
        }
      >
        {!diffResult ? (
          <Text type="secondary">
            请选择「基线批次」与「复测批次」并点击对比，系统将自动校验通道指纹与冻结题库一致性、计算对照组 DiD 及 95% Bootstrap 置信区间，并生成同一问题优化前后原文并排高亮视图。
          </Text>
        ) : (
          <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
            {/* 通道指纹漂移红字置灰强告警 */}
            {diffResult.baseline_invalidated && (
              <Alert
                type="error"
                banner
                showIcon
                icon={<WarningOutlined />}
                message="通道指纹漂移告警：本次对比基线已失效（下方统计数据已置灰降权）"
                description={
                  <Space direction="vertical" size={0}>
                    <Text type="danger">{diffResult.invalidation_reason}</Text>
                    <Text type="secondary">
                      基线指纹：{diffResult.baseline_fingerprint.slice(0, 16)}… ｜ 复测指纹：
                      {diffResult.retest_fingerprint.slice(0, 16)}…
                    </Text>
                  </Space>
                }
              />
            )}

            {diffResult.question_set_warning && (
              <Alert
                type="warning"
                showIcon
                message="考核题库版本一致性提示"
                description={diffResult.question_set_warning}
              />
            )}

            {/* DiD 统计卡片 + 柱状图（指纹漂移时置灰） */}
            <div
              style={{
                opacity: diffResult.baseline_invalidated ? 0.5 : 1,
                filter: diffResult.baseline_invalidated ? "grayscale(70%)" : "none",
              }}
            >
              <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title={`实验组提及率变化 (${diffResult.did_mention_rate.treatment_questions} 题)`}
                      value={Number(
                        (diffResult.did_mention_rate.treatment_mean_delta * 100).toFixed(1)
                      )}
                      suffix="%"
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title={`对照组提及率变化 (${diffResult.did_mention_rate.control_questions} 题)`}
                      value={Number(
                        (diffResult.did_mention_rate.control_mean_delta * 100).toFixed(1)
                      )}
                      suffix="%"
                    />
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="DiD 净提升（提及率 M）"
                      value={Number((diffResult.did_mention_rate.did_point * 100).toFixed(1))}
                      suffix="%"
                      valueStyle={{
                        color: diffResult.did_mention_rate.is_statistically_positive
                          ? tokens.colors.success
                          : tokens.colors.text_primary,
                      }}
                    />
                    <Text type="secondary">
                      95% CI: [{signedPct(diffResult.did_mention_rate.ci_95[0])},{" "}
                      {signedPct(diffResult.did_mention_rate.ci_95[1])}]
                    </Text>
                  </Card>
                </Col>
                <Col xs={12} md={6}>
                  <Card size="small">
                    <Statistic
                      title="DiD 净提升（加权可见度）"
                      value={Number(
                        (diffResult.did_weighted_visibility.did_point * 100).toFixed(1)
                      )}
                      suffix="%"
                      valueStyle={{
                        color: diffResult.did_weighted_visibility.is_statistically_positive
                          ? tokens.colors.success
                          : tokens.colors.text_primary,
                      }}
                    />
                    <Text type="secondary">
                      95% CI: [{signedPct(diffResult.did_weighted_visibility.ci_95[0])},{" "}
                      {signedPct(diffResult.did_weighted_visibility.ci_95[1])}]
                    </Text>
                  </Card>
                </Col>
              </Row>

              <div
                ref={didChartRef}
                style={{ width: "100%", height: 240, marginTop: tokens.spacing.md_px }}
              />
            </div>

            {/* 直接证据：复测批次发布 URL 引用命中明细 */}
            <Divider orientation="left">
              直接证据：复测批次命中我方发布 URL 明细（{diffResult.retest_citation_hits.length} 条）
            </Divider>
            {diffResult.retest_citation_hits.length > 0 ? (
              <Table
                rowKey="citation_id"
                size="small"
                pagination={{ pageSize: 5 }}
                dataSource={diffResult.retest_citation_hits}
                columns={[
                  { title: "命中问题", dataIndex: "question_text", key: "question_text" },
                  { title: "发布平台", dataIndex: "platform", key: "platform", width: 140 },
                  {
                    title: "命中发布 URL",
                    dataIndex: "published_url",
                    key: "published_url",
                    render: (u: string) => (
                      <a href={u} target="_blank" rel="noopener noreferrer">
                        <LinkOutlined /> {u}
                      </a>
                    ),
                  },
                ]}
              />
            ) : (
              <Text type="secondary">
                本复测批次暂未检测到直接命中执行台账已发布 URL 的引用记录。
              </Text>
            )}

            {/* 原文证据：同一问题优化前后回答原文并排高亮对比 */}
            <Divider orientation="left">
              原文证据：同一问题前后回答并排高亮对比（共 {diffResult.question_comparisons.length} 题）
            </Divider>
            <Space wrap size={tokens.spacing.sm_px}>
              <Segmented
                value={changeFilter}
                onChange={(v) => setChangeFilter(String(v))}
                options={[
                  { label: "全部题目", value: "all" },
                  { label: "明显提升", value: "improved" },
                  { label: "保持持平", value: "unchanged" },
                  { label: "出现回落", value: "regressed" },
                ]}
              />
              <Segmented
                value={groupFilter}
                onChange={(v) => setGroupFilter(String(v))}
                options={[
                  { label: "全部分组", value: "all" },
                  { label: "实验组", value: "treatment" },
                  { label: "对照组", value: "control" },
                  { label: "探索组", value: "explore" },
                ]}
              />
              {diffResult.highlight_terms.length > 0 && (
                <Text type="secondary">
                  自动高亮我方实体词：{diffResult.highlight_terms.slice(0, 4).join(" / ")}
                </Text>
              )}
            </Space>

            {filteredQuestions.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="当前筛选条件下无匹配题目" />
            ) : (
              <Space
                direction="vertical"
                size={tokens.spacing.md_px}
                style={{ width: "100%" }}
              >
                {filteredQuestions.map((item: QuestionSideBySideItem) => {
                  const grpMeta = GROUP_LABELS[item.group] ?? {
                    label: item.group,
                    color: "default",
                  };
                  return (
                    <Card
                      key={item.question_id}
                      size="small"
                      title={
                        <Space wrap size={tokens.spacing.xs_px}>
                          <Tag color={grpMeta.color}>{grpMeta.label}</Tag>
                          <Text strong>{item.question_text}</Text>
                        </Space>
                      }
                      extra={
                        <Space wrap size={tokens.spacing.xs_px}>
                          <Tag
                            color={
                              item.change_status === "improved"
                                ? "success"
                                : item.change_status === "regressed"
                                  ? "error"
                                  : "default"
                            }
                            icon={
                              item.change_status === "improved" ? (
                                <ArrowUpOutlined />
                              ) : item.change_status === "regressed" ? (
                                <ArrowDownOutlined />
                              ) : undefined
                            }
                          >
                            提及率：{pct(item.baseline_mention_rate)} →{" "}
                            {pct(item.retest_mention_rate)}（{signedPct(item.mention_delta)}）
                          </Tag>
                          {item.hit_action_urls.length > 0 && (
                            <Tag color="success" icon={<CheckCircleOutlined />}>
                              命中台账 URL ×{item.hit_action_urls.length}
                            </Tag>
                          )}
                        </Space>
                      }
                    >
                      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                        <Col xs={24} lg={12}>
                          {renderAnswerBox(
                            "优化前 · 基线代表性回答",
                            item.baseline_answer,
                            diffResult.highlight_terms,
                            false
                          )}
                        </Col>
                        <Col xs={24} lg={12}>
                          {renderAnswerBox(
                            "优化后 · 复测代表性回答",
                            item.retest_answer,
                            diffResult.highlight_terms,
                            true
                          )}
                        </Col>
                      </Row>
                    </Card>
                  );
                })}
              </Space>
            )}
          </Space>
        )}
      </Card>

      {/* 《月度考核报告》预览、下载与打印 PDF 弹窗 */}
      <Modal
        title={`《月度考核报告》预览（${monthlyReport?.period_label ?? ""} · ${monthlyReport?.filename ?? ""}）`}
        open={monthlyModalOpen}
        width={980}
        onCancel={() => setMonthlyModalOpen(false)}
        footer={[
          <Button key="close" onClick={() => setMonthlyModalOpen(false)}>
            关闭
          </Button>,
          <Button key="html" icon={<DownloadOutlined />} onClick={handleDownloadMonthlyHtml}>
            下载 HTML 报告
          </Button>,
          <Button
            key="print"
            type="primary"
            icon={<PrinterOutlined />}
            onClick={() => monthlyIframeRef.current?.contentWindow?.print()}
          >
            打印 / 另存为 PDF
          </Button>,
        ]}
      >
        {monthlyReport && (
          <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
            <Text type="secondary">
              已归档至交付资产表（monthly_report）：{monthlyReport.output_path}
              {!monthlyReport.pdf_generated && "（可点击「打印 / 另存为 PDF」直接导出精美 PDF）"}
            </Text>
            <iframe
              ref={monthlyIframeRef}
              title="monthly-assessment-report-preview"
              srcDoc={monthlyReport.html_content}
              style={{
                width: "100%",
                height: 540,
                border: `1px solid ${tokens.colors.border}`,
                borderRadius: tokens.radius.sm_px,
              }}
            />
          </Space>
        )}
      </Modal>
    </Space>
  );
};
