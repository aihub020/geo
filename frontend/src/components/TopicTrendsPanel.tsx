import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as echarts from "echarts";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  FireOutlined,
  LineChartOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import {
  SignalTopicItem,
  TopicAnalysisResult,
  TopicTrendMetrics,
  fetchSignalTopics,
  triggerTopicAnalysis,
} from "../services/signalApi";

const { Text } = Typography;

interface TopicTrendsPanelProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
  industryPackId: string;
}

const TREND_STATUS_META: Record<
  TopicTrendMetrics["trend_status"],
  { label: string; color: string }
> = {
  accelerating: { label: "加速升温", color: "red" },
  steady: { label: "平稳演进", color: "blue" },
  cooling: { label: "趋势降温", color: "default" },
  insufficient_docs: { label: "样本积累中", color: "orange" },
};

const MAX_CHART_TOPICS = 5;

export const TopicTrendsPanel: React.FC<TopicTrendsPanelProps> = ({
  tokens,
  activeWorkspace,
  industryPackId,
}) => {
  const [topics, setTopics] = useState<SignalTopicItem[]>([]);
  const [windowWeeks, setWindowWeeks] = useState<number>(8);
  const [minDocs, setMinDocs] = useState<number>(5);
  const [qualifiedCount, setQualifiedCount] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(false);
  const [analyzing, setAnalyzing] = useState<boolean>(false);
  const [lastAnalysis, setLastAnalysis] = useState<TopicAnalysisResult | null>(null);
  const [selectedTopicIds, setSelectedTopicIds] = useState<string[]>([]);

  const chartContainerRef = useRef<HTMLDivElement | null>(null);
  const chartInstanceRef = useRef<echarts.ECharts | null>(null);

  const loadTopics = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchSignalTopics({
        industry_pack: industryPackId,
        workspace_id: activeWorkspace?.id ?? null,
      });
      setTopics(res.topics);
      setWindowWeeks(res.window_weeks);
      setMinDocs(res.min_docs);
      setQualifiedCount(res.qualified_topic_count);
      setSelectedTopicIds((curr) => {
        if (curr.length > 0 && res.topics.some((t) => curr.includes(t.id))) {
          return curr;
        }
        return res.topics.slice(0, MAX_CHART_TOPICS).map((t) => t.id);
      });
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载动态主题失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, industryPackId]);

  useEffect(() => {
    void loadTopics();
  }, [loadTopics]);

  const handleAnalyze = async () => {
    setAnalyzing(true);
    try {
      const res = await triggerTopicAnalysis({
        industry_pack: industryPackId,
        workspace_id: activeWorkspace?.id ?? null,
        engine: "auto",
      });
      setLastAnalysis(res);
      setTopics(res.topics);
      setWindowWeeks(res.window_weeks);
      setMinDocs(res.min_docs);
      setQualifiedCount(res.qualified_topic_count);
      setSelectedTopicIds(res.topics.slice(0, MAX_CHART_TOPICS).map((t) => t.id));
      message.success(
        `主题聚类完成：基于 ${res.public_signal_count} 条公开信号聚出 ${res.topic_count} 个动态主题`
      );
    } catch (err) {
      message.error(err instanceof Error ? err.message : "运行主题聚类失败");
    } finally {
      setAnalyzing(false);
    }
  };

  const chartTopics = useMemo(() => {
    if (topics.length === 0) return [];
    const picked = topics.filter((t) => selectedTopicIds.includes(t.id));
    return picked.length > 0 ? picked : topics.slice(0, MAX_CHART_TOPICS);
  }, [selectedTopicIds, topics]);

  useEffect(() => {
    const dom = chartContainerRef.current;
    if (!dom) return;

    if (!chartInstanceRef.current) {
      chartInstanceRef.current = echarts.init(dom);
    }
    const chart = chartInstanceRef.current;

    if (chartTopics.length === 0 || chartTopics[0].weekly_counts.length === 0) {
      chart.clear();
      return;
    }

    const weeks = chartTopics[0].weekly_counts.map((pt) => pt.week);
    const splitWeek = weeks[windowWeeks] ?? weeks[Math.floor(weeks.length / 2)];
    const palette = [
      tokens.colors.primary,
      tokens.colors.danger,
      tokens.colors.success,
      tokens.colors.warning,
      tokens.colors.text_secondary,
    ];

    const series: echarts.SeriesOption[] = chartTopics.map((topic, idx) => ({
      name: topic.topic_label,
      type: "line",
      smooth: true,
      symbolSize: 6,
      data: topic.weekly_counts.map((pt) => pt.count),
      lineStyle: { width: 2.5, color: palette[idx % palette.length] },
      itemStyle: { color: palette[idx % palette.length] },
      ...(idx === 0 && splitWeek
        ? {
            markLine: {
              symbol: "none",
              silent: true,
              lineStyle: { type: "dashed", color: tokens.colors.text_muted },
              label: {
                formatter: `近 ${windowWeeks} 周起算`,
                color: tokens.colors.text_secondary,
              },
              data: [{ xAxis: splitWeek }],
            },
          }
        : {}),
    }));

    chart.setOption(
      {
        tooltip: { trigger: "axis" },
        legend: {
          type: "scroll",
          bottom: 0,
          textStyle: { color: tokens.colors.text_secondary },
        },
        grid: {
          top: 32,
          left: 44,
          right: 24,
          bottom: 48,
        },
        xAxis: {
          type: "category",
          boundaryGap: false,
          data: weeks,
          axisLabel: { color: tokens.colors.text_secondary },
        },
        yAxis: {
          type: "value",
          minInterval: 1,
          axisLabel: { color: tokens.colors.text_secondary },
        },
        series,
      },
      true
    );

    const handleResize = () => chart.resize();
    window.addEventListener("resize", handleResize);
    return () => {
      window.removeEventListener("resize", handleResize);
    };
  }, [chartTopics, tokens, windowWeeks]);

  useEffect(() => {
    return () => {
      chartInstanceRef.current?.dispose();
      chartInstanceRef.current = null;
    };
  }, []);

  const topAccelerating = useMemo(() => {
    const qualified = topics.filter((t) => t.trend_metrics.is_qualified);
    return qualified[0] ?? topics[0] ?? null;
  }, [topics]);

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message={`行业公开动态主题分析（行业包：${industryPackId}｜统计窗口：近 ${windowWeeks} 周 vs 前 ${windowWeeks} 周｜样本门槛：≥ ${minDocs} 篇）`}
        description="严格遵守多租户数据隔离红线：主题聚类仅读取行业公开商情信号（论文 / 政策公告 / 页面变更 / 搜索联想词），绝不混入任何客户私有竞品数据。"
      />

      <Card
        title={
          <Space size={tokens.spacing.sm_px}>
            <LineChartOutlined />
            <span>趋势加速度分析控制台</span>
          </Space>
        }
        extra={
          <Space size={tokens.spacing.sm_px}>
            <Button icon={<ReloadOutlined />} onClick={() => void loadTopics()} loading={loading}>
              刷新列表
            </Button>
            <Button
              type="primary"
              icon={<ThunderboltOutlined />}
              loading={analyzing}
              onClick={() => void handleAnalyze()}
            >
              一键运行主题聚类与趋势分析
            </Button>
          </Space>
        }
      >
        {lastAnalysis?.fallback_reason && (
          <Alert
            type="success"
            showIcon
            style={{ marginBottom: tokens.spacing.md_px }}
            message={`聚类引擎：${lastAnalysis.engine_used}（共扫描 ${lastAnalysis.public_signal_count} 条公开信号）`}
            description={lastAnalysis.fallback_reason}
          />
        )}

        <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
          <Col xs={24} sm={8}>
            <Card size="small">
              <Statistic title="已聚出行业动态主题" value={topics.length} suffix="个" />
            </Card>
          </Col>
          <Col xs={24} sm={8}>
            <Card size="small">
              <Statistic
                title={`达标主题数（总文档 ≥ ${minDocs} 篇）`}
                value={qualifiedCount}
                suffix="个"
                valueStyle={{ color: tokens.colors.primary }}
              />
            </Card>
          </Col>
          <Col xs={24} sm={8}>
            <Card size="small">
              <Statistic
                title="领跑趋势加速度"
                value={
                  topAccelerating
                    ? topAccelerating.trend_metrics.growth_acceleration.toFixed(3)
                    : "0.000"
                }
                prefix={<FireOutlined />}
                valueStyle={{
                  color:
                    topAccelerating && topAccelerating.trend_metrics.growth_acceleration > 0
                      ? tokens.colors.danger
                      : tokens.colors.text_secondary,
                }}
              />
              {topAccelerating && (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  领跑主题：{topAccelerating.topic_label}
                </Text>
              )}
            </Card>
          </Col>
        </Row>
      </Card>

      <Card title={`周度信号热度与斜率走势对比（连续 ${windowWeeks * 2} 周）`}>
        {topics.length === 0 ? (
          <Empty description="暂无主题聚类结果，请先在 T-11 拉取公开商情信号后点击「一键运行主题聚类与趋势分析」" />
        ) : (
          <div ref={chartContainerRef} style={{ width: "100%", height: 340 }} />
        )}
      </Card>

      <Card
        title="行业动态主题趋势排行榜"
        extra={
          <Text type="secondary" style={{ fontSize: 12 }}>
            可勾选左侧复选框切换上方图表展示的主题曲线
          </Text>
        }
      >
        <Table<SignalTopicItem>
          rowKey="id"
          loading={loading}
          dataSource={topics}
          pagination={{ pageSize: 12, showSizeChanger: false }}
          rowSelection={{
            selectedRowKeys: selectedTopicIds,
            onChange: (keys) => setSelectedTopicIds(keys.map(String)),
          }}
          locale={{ emptyText: <Empty description="暂无主题数据" /> }}
          columns={[
            {
              title: "动态主题名称",
              dataIndex: "topic_label",
              key: "topic_label",
              render: (label: string, record) => (
                <Space direction="vertical" size={tokens.spacing.xs_px}>
                  <Text strong>{label}</Text>
                  <Space wrap size={[4, 4]}>
                    {record.keywords.map((kw) => (
                      <Tag key={kw}>{kw}</Tag>
                    ))}
                  </Space>
                </Space>
              ),
            },
            {
              title: `文档数（前${windowWeeks}周 → 近${windowWeeks}周）`,
              key: "docs",
              width: 190,
              render: (_: unknown, record) => (
                <Space direction="vertical" size={0}>
                  <Text strong>{record.trend_metrics.total_docs} 篇</Text>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {record.trend_metrics.prev_window_docs} →{" "}
                    {record.trend_metrics.recent_window_docs} 篇
                  </Text>
                </Space>
              ),
            },
            {
              title: "趋势加速度（近斜率 - 前斜率）",
              key: "acceleration",
              width: 210,
              render: (_: unknown, record) => {
                const m = record.trend_metrics;
                const sign = m.growth_acceleration > 0 ? "+" : "";
                return (
                  <Space direction="vertical" size={0}>
                    <Text
                      strong
                      style={{
                        color:
                          m.growth_acceleration > 0
                            ? tokens.colors.danger
                            : m.growth_acceleration < 0
                              ? tokens.colors.success
                              : tokens.colors.text_secondary,
                      }}
                    >
                      {sign}
                      {m.growth_acceleration.toFixed(4)}
                    </Text>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      斜率：{m.prev_slope.toFixed(2)} → {m.recent_slope.toFixed(2)}
                    </Text>
                  </Space>
                );
              },
            },
            {
              title: "趋势研判",
              key: "status",
              width: 130,
              render: (_: unknown, record) => {
                const meta = TREND_STATUS_META[record.trend_metrics.trend_status];
                return <Tag color={meta.color}>{meta.label}</Tag>;
              },
            },
            {
              title: "趋势分 (0~1)",
              key: "score",
              width: 110,
              render: (_: unknown, record) => (
                <Text strong>{(record.trend_metrics.growth_score * 100).toFixed(1)}%</Text>
              ),
            },
          ]}
        />
      </Card>
    </Space>
  );
};
