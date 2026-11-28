import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  DownloadOutlined,
  FilePdfOutlined,
  FileTextOutlined,
  PrinterOutlined,
  ReloadOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import { MonitoringRunItem, fetchRuns } from "../services/runApi";
import {
  EntityComparisonItem,
  MetricsOverviewResult,
  VisibilityReportResult,
  exportVisibilityReport,
  fetchMetricsOverview,
} from "../services/reportApi";
import { RetestComparisonPanel } from "./RetestComparisonPanel";

const { Text } = Typography;

interface ReportWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
}

const pct = (val: number | null | undefined) =>
  val === null || val === undefined ? "-" : `${(val * 100).toFixed(1)}%`;

export const ReportWorkbench: React.FC<ReportWorkbenchProps> = ({ tokens, activeWorkspace }) => {
  const [runs, setRuns] = useState<MonitoringRunItem[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | undefined>(undefined);
  const [overview, setOverview] = useState<MetricsOverviewResult | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  // 体检报告弹窗
  const [exporting, setExporting] = useState<boolean>(false);
  const [reportResult, setReportResult] = useState<VisibilityReportResult | null>(null);
  const [reportModalOpen, setReportModalOpen] = useState<boolean>(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);

  const loadData = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [runList, ov] = await Promise.all([
        fetchRuns(activeWorkspace.id),
        fetchMetricsOverview(activeWorkspace.id, selectedRunId),
      ]);
      setRuns(runList);
      setOverview(ov);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载可见度指标失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, selectedRunId]);

  useEffect(() => {
    setSelectedRunId(undefined);
    if (!activeWorkspace) {
      setRuns([]);
      setOverview(null);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    if (activeWorkspace) {
      void loadData();
    }
  }, [activeWorkspace, selectedRunId, loadData]);

  if (!activeWorkspace) {
    return <Empty description="请先选择客户工作区" />;
  }

  const handleExportReport = async (tier: "fast" | "deep") => {
    setExporting(true);
    try {
      const res = await exportVisibilityReport(activeWorkspace.id, {
        report_tier: tier,
        run_id: selectedRunId,
        export_pdf: true,
      });
      setReportResult(res);
      setReportModalOpen(true);
      message.success(`《AI 可见度体检报告（${tier === "deep" ? "深度版" : "快速版"}）》生成成功`);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "生成体检报告失败");
    } finally {
      setExporting(false);
    }
  };

  const handleDownloadHtml = () => {
    if (!reportResult) return;
    const blob = new Blob([reportResult.html_content], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = reportResult.filename.replace(/\.pdf$/i, ".html");
    a.click();
    URL.revokeObjectURL(url);
  };

  const handlePrintPdf = () => {
    iframeRef.current?.contentWindow?.print();
  };

  const sm = overview?.self_metrics;

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      {/* 1. 顶部操作栏 */}
      <Card
        size="small"
        title="AI 可见度核心指标与体检报告交付中心"
        extra={
          <Space wrap>
            <Select
              allowClear
              placeholder="默认最新已完成批次"
              style={{ width: 250 }}
              value={selectedRunId}
              onChange={(val) => {
                setSelectedRunId(val);
              }}
              options={runs.map((r) => ({
                value: r.id,
                label: `${r.channel_name ?? r.channel_key} · ${r.question_set_version ?? ""} (${r.status})`,
              }))}
            />
            <Button icon={<ReloadOutlined />} loading={loading} onClick={() => void loadData()}>
              刷新指标
            </Button>
            <Button
              icon={<FileTextOutlined />}
              loading={exporting}
              onClick={() => void handleExportReport("fast")}
            >
              导出快速体检报告
            </Button>
            <Button
              type="primary"
              icon={<FilePdfOutlined />}
              loading={exporting}
              onClick={() => void handleExportReport("deep")}
            >
              导出深度体检报告 / PDF
            </Button>
          </Space>
        }
      >
        {overview?.needs_judge && (
          <Alert
            type="warning"
            showIcon
            message="当前批次尚未执行实体与幻觉判定"
            description="请先前往「4. 摸底与体检 → AI 批量实测」点击该批次右侧的「判定排雷」，再回来查看完整指标与报告。"
          />
        )}
        {overview?.excluded_from_report && (
          <Alert
            type="error"
            showIcon
            message="当前批次已被排除在正式报表外"
            description={overview.excluded_reason ?? "通道故障或拦截批次不计入报表"}
          />
        )}
      </Card>

      {/* 2. 核心可见度 KPI 卡片 */}
      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="曝光率 E（提及或引用）"
              value={sm ? Number((sm.exposure_rate * 100).toFixed(1)) : 0}
              suffix="%"
              valueStyle={{ color: tokens.colors.primary }}
            />
            <Text type="secondary">
              95% CI: [{pct(sm?.ci_bootstrap.exposure_rate[0])}, {pct(sm?.ci_bootstrap.exposure_rate[1])}]
            </Text>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="提及率 M（正文点名）"
              value={sm ? Number((sm.mention_rate * 100).toFixed(1)) : 0}
              suffix="%"
              valueStyle={{ color: tokens.colors.primary }}
            />
            <Text type="secondary">
              95% CI: [{pct(sm?.ci_bootstrap.mention_rate[0])}, {pct(sm?.ci_bootstrap.mention_rate[1])}]
            </Text>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="推荐率 R（正向推荐）"
              value={sm ? Number((sm.recommendation_rate * 100).toFixed(1)) : 0}
              suffix="%"
              valueStyle={{ color: tokens.colors.success }}
            />
            <Text type="secondary">
              位置加权可见度：{pct(sm?.weighted_visibility)} · 首位率 {pct(sm?.top1_rate)}
            </Text>
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="API–C 端一致性系数"
              value={
                overview?.api_app_consistency.consistency_rate !== null &&
                overview?.api_app_consistency.consistency_rate !== undefined
                  ? Number((overview.api_app_consistency.consistency_rate * 100).toFixed(1))
                  : "-"
              }
              suffix={
                overview?.api_app_consistency.consistency_rate !== null &&
                overview?.api_app_consistency.consistency_rate !== undefined
                  ? "%"
                  : ""
              }
            />
            <Text type="secondary">
              声量份额 SoV：{pct(sm?.share_of_voice)} · 事实准确率：
              {sm?.fact_accuracy !== null && sm?.fact_accuracy !== undefined
                ? pct(sm.fact_accuracy)
                : "暂无"}
            </Text>
          </Card>
        </Col>
      </Row>

      {/* 3. 我方 vs 竞品声量对比 + 信源作战图 */}
      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={24} lg={13}>
          <Card title="我方 vs 同业竞品 AI 声量对比榜">
            <Table<EntityComparisonItem>
              rowKey="entity_id"
              size="small"
              dataSource={overview?.entity_comparison ?? []}
              pagination={false}
              columns={[
                {
                  title: "企业实体",
                  dataIndex: "entity_name",
                  render: (name: string, rec) => (
                    <Space>
                      <Text strong={rec.role === "self"}>{name}</Text>
                      {rec.role === "self" && <Tag color="blue">我方</Tag>}
                    </Space>
                  ),
                },
                { title: "曝光 E", dataIndex: "exposure_rate", render: (v: number) => pct(v) },
                { title: "提及 M", dataIndex: "mention_rate", render: (v: number) => pct(v) },
                { title: "推荐 R", dataIndex: "recommendation_rate", render: (v: number) => pct(v) },
                {
                  title: "加权可见度",
                  dataIndex: "weighted_visibility",
                  render: (v: number) => pct(v),
                },
                { title: "负面数", dataIndex: "negative_count" },
              ]}
            />
          </Card>
        </Col>
        <Col xs={24} lg={11}>
          <Card
            title={`AI 引用信源作战图（共 ${overview?.source_battlemap.total_citations ?? 0} 条引用）`}
          >
            <Table
              rowKey="domain"
              size="small"
              dataSource={overview?.source_battlemap.top_domains ?? []}
              pagination={{ pageSize: 6 }}
              columns={[
                {
                  title: "引用域名",
                  dataIndex: "domain",
                  render: (d: string, rec: { is_self_owned: boolean }) => (
                    <Space>
                      <Text>{d}</Text>
                      {rec.is_self_owned && <Tag color="green">我方</Tag>}
                    </Space>
                  ),
                },
                { title: "信源类型", dataIndex: "platform_type" },
                { title: "次数", dataIndex: "count" },
                { title: "占比", dataIndex: "share", render: (v: number) => pct(v) },
              ]}
            />
          </Card>
        </Col>
      </Row>

      {/* 4. 多轮复测趋势图、动作时间轴叠加、通道指纹校验、DiD 与前后原文并排对比（T-18） */}
      <RetestComparisonPanel
        tokens={tokens}
        activeWorkspace={activeWorkspace}
        runs={runs}
      />

      {/* 报告预览与打印导出 PDF 弹窗 */}
      <Modal
        title={`《AI 可见度体检报告》预览（${reportResult?.filename ?? ""}）`}
        open={reportModalOpen}
        width={960}
        onCancel={() => setReportModalOpen(false)}
        footer={[
          <Button key="close" onClick={() => setReportModalOpen(false)}>
            关闭
          </Button>,
          <Button key="html" icon={<DownloadOutlined />} onClick={handleDownloadHtml}>
            下载 HTML 报告
          </Button>,
          <Button key="print" type="primary" icon={<PrinterOutlined />} onClick={handlePrintPdf}>
            打印 / 另存为 PDF
          </Button>,
        ]}
      >
        {reportResult && (
          <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
            <Text type="secondary">
              后端存档路径：{reportResult.output_path}
              {!reportResult.pdf_generated && "（提示：可点击右下角「打印 / 另存为 PDF」直接导出精美 PDF）"}
            </Text>
            <iframe
              ref={iframeRef}
              title="visibility-audit-report-preview"
              srcDoc={reportResult.html_content}
              style={{
                width: "100%",
                height: 520,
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
