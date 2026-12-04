import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Row,
  Select,
  Space,
  Statistic,
  Tag,
  Typography,
  message,
} from "antd";
import {
  CheckCircleOutlined,
  FilePdfOutlined,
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
  exportMonthlyAssessmentReport,
  fetchMetricsDiff,
  fetchMetricsTimeline,
} from "../services/reportApi";
import {
  buildDidComparisonBarOption,
  buildTrendMarkLineChartOption,
} from "../utils/chartOptions";
import { RetestMonthlyModal } from "./RetestMonthlyModal";
import { RetestQuestionDiffList } from "./RetestQuestionDiffList";

const { Text } = Typography;

interface RetestComparisonPanelProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem;
  runs: MonitoringRunItem[];
  initialTimeline?: MetricsTimelineResult | null;
}

const signedPct = (val: number | null | undefined) => {
  if (val === null || val === undefined) return "-";
  const num = val * 100;
  return `${num > 0 ? "+" : ""}${num.toFixed(1)}%`;
};

export const RetestComparisonPanel: React.FC<RetestComparisonPanelProps> = ({
  tokens,
  activeWorkspace,
  runs,
  initialTimeline,
}) => {
  const [timeline, setTimeline] = useState<MetricsTimelineResult | null>(initialTimeline ?? null);
  const [loadingTimeline, setLoadingTimeline] = useState<boolean>(false);

  const [baselineRunId, setBaselineRunId] = useState<string | undefined>(undefined);
  const [retestRunId, setRetestRunId] = useState<string | undefined>(undefined);
  const [diffResult, setDiffResult] = useState<MetricsDiffResult | null>(null);
  const [comparing, setComparing] = useState<boolean>(false);

  const [changeFilter, setChangeFilter] = useState<string>("all");
  const [groupFilter, setGroupFilter] = useState<string>("all");

  const [exportingMonthly, setExportingMonthly] = useState<boolean>(false);
  const [monthlyReport, setMonthlyReport] = useState<MonthlyAssessmentReportResult | null>(null);
  const [monthlyModalOpen, setMonthlyModalOpen] = useState<boolean>(false);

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
      message.error(err instanceof Error ? err.message : "加载优化趋势时间轴失败");
    } finally {
      setLoadingTimeline(false);
    }
  }, [activeWorkspace.id]);

  useEffect(() => {
    if (initialTimeline !== undefined) setTimeline(initialTimeline);
  }, [initialTimeline]);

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
      message.warning("请分别选择优化前基线与优化后复测批次");
      return;
    }
    setComparing(true);
    try {
      const res = await fetchMetricsDiff(activeWorkspace.id, baselineRunId, retestRunId);
      setDiffResult(res);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "优化前后对比失败");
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

  useEffect(() => {
    if (!trendChartRef.current || !timeline || timeline.run_points.length === 0) return;
    if (!trendChartInstRef.current) {
      trendChartInstRef.current = echarts.init(trendChartRef.current);
    }
    const chart = trendChartInstRef.current;
    const option = buildTrendMarkLineChartOption(timeline.run_points, timeline.action_markers);
    chart.setOption(option, true);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [timeline]);

  useEffect(() => {
    if (!didChartRef.current || !diffResult) return;
    if (!didChartInstRef.current) {
      didChartInstRef.current = echarts.init(didChartRef.current);
    }
    const chart = didChartInstRef.current;
    const option = buildDidComparisonBarOption(
      diffResult.did_mention_rate.treatment_mean_delta,
      diffResult.did_mention_rate.control_mean_delta,
      diffResult.did_mention_rate.did_point,
      diffResult.did_weighted_visibility.treatment_mean_delta,
      diffResult.did_weighted_visibility.control_mean_delta,
      diffResult.did_weighted_visibility.did_point,
      diffResult.baseline_invalidated
    );
    chart.setOption(option, true);
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [diffResult]);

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

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Card
        title="多轮实测变化趋势（含外发动作时间标线）"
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
            description={`距上次已完成实测已超过 ${timeline.retest_interval_days} 天，建议前往「5. AI 排名与纠错监测」使用同一锁定问题集发起优化后复测。`}
          />
        )}
        {timeline?.has_fingerprint_drift && (
          <Alert
            type="error"
            showIcon
            style={{ marginBottom: tokens.spacing.sm_px }}
            message="检测到 AI 模型版本变动提醒（标红节点）"
            description="相邻复测批次的 AI 模型版本或搜索参数已变更，跨版本对比仅作参考，建议重新建立监测基线。"
          />
        )}
        {timeline && timeline.run_points.length > 0 ? (
          <>
            <div ref={trendChartRef} style={{ width: "100%", height: 300 }} />
            {timeline.action_markers.length > 0 && (
              <div style={{ marginTop: tokens.spacing.sm_px }}>
                <Text type="secondary">已叠加发布动作标线（{timeline.action_markers.length} 项）：</Text>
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
            description="暂无已完成的多轮实测批次，完成基线与复测后将自动绘制真实趋势曲线。"
          />
        )}
      </Card>

      <Card
        title="优化前后对比 · 逐题 AI 原话变化"
        extra={
          <Space wrap>
            <Select
              placeholder="选择优化前基线"
              style={{ width: 220 }}
              value={baselineRunId}
              onChange={setBaselineRunId}
              options={runs.map((r) => ({
                value: r.id,
                label: `基线：${r.channel_name ?? r.channel_key} · ${r.question_set_version ?? ""} (${new Date(r.created_at).toLocaleDateString()})`,
              }))}
            />
            <Select
              placeholder="选择优化后复测"
              style={{ width: 220 }}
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
              优化前后对比
            </Button>
            <Button
              icon={<FilePdfOutlined />}
              loading={exportingMonthly}
              onClick={() => void handleExportMonthlyReport()}
            >
              导出《月度考核报告》
            </Button>
          </Space>
        }
      >
        {!diffResult ? (
          <Text type="secondary">
            请选择「优化前基线」与「优化后复测」批次并点击「优化前后对比」，系统将自动核对问题集一致性、计算实际提升幅度，并展示同一问题优化前后回答原文对比。
          </Text>
        ) : (
          <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
            {diffResult.comparable === false && diffResult.comparison_block_reason && (
              <Alert
                type="error"
                banner
                showIcon
                icon={<WarningOutlined />}
                message="不满足同考卷同通道条件：无法直接横向对比"
                description={diffResult.comparison_block_reason}
              />
            )}

            {diffResult.comparable !== false && diffResult.significance_message && (
              <Alert
                type={
                  diffResult.significance_verdict === "significant_improvement"
                    ? "success"
                    : diffResult.significance_verdict === "significant_decline"
                    ? "error"
                    : "info"
                }
                showIcon
                message={diffResult.significance_message}
                description={
                  diffResult.ci_overlap
                    ? "基线与复测的 95% 置信区间存在重叠，请勿将随机波动误判为显著提升或下降，建议增加重复采集次数或待优化动作被 AI 收录后再复测。"
                    : undefined
                }
              />
            )}

            {diffResult.baseline_invalidated && diffResult.comparable !== false && (
              <Alert
                type="error"
                banner
                showIcon
                icon={<WarningOutlined />}
                message="AI 模型版本变动提醒：本次对比基线已失效（下方数据仅供参考）"
                description={diffResult.invalidation_reason}
              />
            )}

            <div style={{ opacity: diffResult.baseline_invalidated || diffResult.comparable === false ? 0.45 : 1 }}>
              <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                <Col xs={12} md={8}>
                  <Card size="small">
                    <Statistic
                      title={`重点优化词提及率变化 (${diffResult.did_mention_rate.treatment_questions} 题)`}
                      value={Number((diffResult.did_mention_rate.treatment_mean_delta * 100).toFixed(1))}
                      suffix="%"
                    />
                  </Card>
                </Col>
                <Col xs={12} md={8}>
                  <Card size="small">
                    <Statistic
                      title="提及率实际提升幅度"
                      value={Number((diffResult.did_mention_rate.did_point * 100).toFixed(1))}
                      suffix="%"
                      valueStyle={{
                        color: diffResult.did_mention_rate.is_statistically_positive
                          ? tokens.colors.success
                          : tokens.colors.text_primary,
                      }}
                    />
                  </Card>
                </Col>
                <Col xs={12} md={8}>
                  <Card size="small">
                    <Statistic
                      title="综合可见度实际提升幅度"
                      value={Number((diffResult.did_weighted_visibility.did_point * 100).toFixed(1))}
                      suffix="%"
                      valueStyle={{
                        color: diffResult.did_weighted_visibility.is_statistically_positive
                          ? tokens.colors.success
                          : tokens.colors.text_primary,
                      }}
                    />
                  </Card>
                </Col>
              </Row>
            </div>

            <RetestQuestionDiffList
              tokens={tokens}
              diffResult={diffResult}
              filteredQuestions={filteredQuestions}
              changeFilter={changeFilter}
              groupFilter={groupFilter}
              onChangeFilter={setChangeFilter}
              onGroupFilter={setGroupFilter}
            />

            <details className="fold-drawer">
              <summary>📊 专业复核明细（对照组变化与统计置信区间）</summary>
              <div style={{ marginTop: 12 }}>
                <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                  <Col xs={12} md={8}>
                    <Card size="small">
                      <Statistic
                        title={`参考对照词提及率波动 (${diffResult.did_mention_rate.control_questions} 题)`}
                        value={Number((diffResult.did_mention_rate.control_mean_delta * 100).toFixed(1))}
                        suffix="%"
                      />
                    </Card>
                  </Col>
                  <Col xs={12} md={8}>
                    <Card size="small">
                      <Text type="secondary">提及率实际提升区间（95% 置信区间）：</Text>
                      <div style={{ fontWeight: 700, marginTop: 4 }}>
                        [{signedPct(diffResult.did_mention_rate.ci_95[0])},{" "}
                        {signedPct(diffResult.did_mention_rate.ci_95[1])}]
                      </div>
                    </Card>
                  </Col>
                  <Col xs={12} md={8}>
                    <Card size="small">
                      <Text type="secondary">可见度实际提升区间（95% 置信区间）：</Text>
                      <div style={{ fontWeight: 700, marginTop: 4 }}>
                        [{signedPct(diffResult.did_weighted_visibility.ci_95[0])},{" "}
                        {signedPct(diffResult.did_weighted_visibility.ci_95[1])}]
                      </div>
                    </Card>
                  </Col>
                </Row>
                <div ref={didChartRef} style={{ width: "100%", height: 220, marginTop: 12 }} />
              </div>
            </details>
          </Space>
        )}
      </Card>

      <RetestMonthlyModal
        tokens={tokens}
        open={monthlyModalOpen}
        report={monthlyReport}
        onClose={() => setMonthlyModalOpen(false)}
        onDownloadHtml={handleDownloadMonthlyHtml}
      />
    </Space>
  );
};
