import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
  Upload,
  message,
} from "antd";
import type { UploadProps } from "antd";
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  DownloadOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  GlobalOutlined,
  InboxOutlined,
  LinkOutlined,
  ReloadOutlined,
  RobotOutlined,
  SafetyOutlined,
  SendOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import { API_ENDPOINTS } from "../config/apiConfig";
import type { ThemeTokens } from "../config/themeConfig";
import type { IndustryPackDetail, WorkspaceItem } from "../services/workspaceApi";
import { CalibrationWorkbench } from "./CalibrationWorkbench";
import { HallucinationWorkbench } from "./HallucinationWorkbench";
import { RunWorkbench } from "./RunWorkbench";
import {
  AuditDimension,
  AuditIssueItem,
  AuditOverviewResult,
  ExportChecklistResult,
  InquiryItem,
  ProcessDiagnosisResult,
  exportAuditChecklist,
  fetchAudits,
  fetchInquiries,
  fetchProcessDiagnosis,
  importInquiriesBatch,
  importInquiriesCsv,
  runAudit,
  runAllAudits,
} from "../services/auditApi";

const { Text } = Typography;
const { Dragger } = Upload;

interface AuditWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
  industryPacks: IndustryPackDetail[];
}

interface CrawledPageDetail {
  url: string;
  status_code: number;
  title: string;
  description: string;
  h1_count: number;
  has_viewport: boolean;
  jsonld_types: string[];
  visible_text_chars: number;
  suspected_js_shell: boolean;
}

interface AIBotStatusItem {
  name: string;
  vendor: string;
  ua: string;
  allowed: boolean;
  note: string;
}

interface AuditCheckItem {
  code: string;
  title: string;
  passed: boolean;
  detail: string;
  evidence_urls: string[];
}

export const AuditWorkbench: React.FC<AuditWorkbenchProps> = ({
  tokens,
  activeWorkspace,
  industryPacks,
}) => {
  const [auditOverview, setAuditOverview] = useState<AuditOverviewResult | null>(null);
  const [inquiries, setInquiries] = useState<InquiryItem[]>([]);
  const [diagnosis, setDiagnosis] = useState<ProcessDiagnosisResult | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  const [websiteUrl, setWebsiteUrl] = useState<string>("");
  const [runningDim, setRunningDim] = useState<AuditDimension | null>(null);
  const [selectedDim, setSelectedDim] = useState<AuditDimension>("seo");

  const [manualForm] = Form.useForm<Record<string, unknown>>();
  const [runningAllAudits, setRunningAllAudits] = useState<boolean>(false);
  const [uploadingCsv, setUploadingCsv] = useState<boolean>(false);
  const [pastedInquiries, setPastedInquiries] = useState<string>("");
  const [pasteChannel, setPasteChannel] = useState<string>("微信/企微聊天");
  const [pasteSourceAi, setPasteSourceAi] = useState<string>("");
  const [submittingPaste, setSubmittingPaste] = useState<boolean>(false);

  const [exportModalOpen, setExportModalOpen] = useState<boolean>(false);
  const [exportResult, setExportResult] = useState<ExportChecklistResult | null>(null);
  const [exporting, setExporting] = useState<boolean>(false);

  const activePack = useMemo(
    () =>
      industryPacks.find((p) => p.pack_id === activeWorkspace?.industry_pack) ??
      industryPacks[0] ??
      null,
    [industryPacks, activeWorkspace]
  );

  const severityColorMap: Record<AuditIssueItem["severity"], string> = useMemo(
    () => ({
      critical: tokens.colors.danger,
      high: tokens.colors.warning,
      medium: tokens.colors.primary,
      low: tokens.colors.text_muted,
    }),
    [tokens]
  );

  const refreshAll = useCallback(async () => {
    if (!activeWorkspace) {
      setAuditOverview(null);
      setInquiries([]);
      setDiagnosis(null);
      return;
    }
    setLoading(true);
    try {
      const [auditsData, inqList, diagData] = await Promise.all([
        fetchAudits(activeWorkspace.id),
        fetchInquiries(activeWorkspace.id),
        fetchProcessDiagnosis(activeWorkspace.id),
      ]);
      setAuditOverview(auditsData);
      setInquiries(inqList);
      setDiagnosis(diagData);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载体检与流程数据失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    if (activeWorkspace?.contact_hook?.website) {
      setWebsiteUrl(activeWorkspace.contact_hook.website);
    }
  }, [activeWorkspace]);

  const latestWebsiteAudit = useMemo(() => {
    if (!auditOverview) return null;
    return auditOverview.audits.find((a) => a.dimension === "website") ?? null;
  }, [auditOverview]);

  const websitePages = useMemo(() => {
    const raw = latestWebsiteAudit?.consistency_json?.pages;
    return Array.isArray(raw) ? (raw as CrawledPageDetail[]) : [];
  }, [latestWebsiteAudit]);

  const aiBotStatuses = useMemo(() => {
    const raw = latestWebsiteAudit?.consistency_json?.ai_bot_status;
    return Array.isArray(raw) ? (raw as AIBotStatusItem[]) : [];
  }, [latestWebsiteAudit]);

  const latestIssues = useMemo(() => {
    if (!auditOverview) return [];
    const latestByDim = new Map<AuditDimension, AuditIssueItem[]>();
    for (const rec of auditOverview.audits) {
      if (!latestByDim.has(rec.dimension)) {
        latestByDim.set(rec.dimension, rec.issues_json);
      }
    }
    return Array.from(latestByDim.entries()).flatMap(([dim, items]) =>
      items.map((item) => ({ ...item, _dim: dim }))
    );
  }, [auditOverview]);

  const latestDimensionReports = useMemo(() => {
    if (!auditOverview) return [];
    const labelMap = new Map(
      auditOverview.dimension_summary.map((d) => [d.dimension, d.dimension_label])
    );
    const seen = new Set<AuditDimension>();
    const reports: Array<{
      dimension: AuditDimension;
      dimensionLabel: string;
      score: number | null;
      createdAt: string;
      issueCount: number;
      checkItems: AuditCheckItem[];
    }> = [];
    for (const rec of auditOverview.audits) {
      if (seen.has(rec.dimension)) continue;
      seen.add(rec.dimension);
      const rawItems = rec.consistency_json?.check_items;
      const checkItems = Array.isArray(rawItems) ? (rawItems as AuditCheckItem[]) : [];
      reports.push({
        dimension: rec.dimension,
        dimensionLabel: labelMap.get(rec.dimension) ?? rec.dimension,
        score: rec.score,
        createdAt: rec.created_at,
        issueCount: rec.issues_json.length,
        checkItems,
      });
    }
    return reports;
  }, [auditOverview]);

  const handleRunWebsiteAudit = async () => {
    if (!activeWorkspace) return;
    if (!websiteUrl.trim()) {
      message.warning("请先输入企业真实官网 URL（如 https://www.xxx.com）");
      return;
    }
    setRunningDim("website");
    try {
      const res = await runAudit(activeWorkspace.id, {
        dimension: "website",
        target_url: websiteUrl.trim(),
      });
      message.success(
        `官网体检完成：得分 ${res.score ?? 0} 分，检出 ${res.issues_json.length} 项问题`
      );
      await refreshAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "官网体检失败");
    } finally {
      setRunningDim(null);
    }
  };

  const handleRunAllAudits = async () => {
    if (!activeWorkspace) return;
    setRunningAllAudits(true);
    try {
      const res = await runAllAudits(activeWorkspace.id, websiteUrl.trim() || undefined);
      message.success(
        `全网 6 维体检完成！已成功测定 ${res.audited_dimensions.length} 个维度，综合得分更新为 ${res.overview.overall_score ?? 0} 分`
      );
      await refreshAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "一键全网体检失败");
    } finally {
      setRunningAllAudits(false);
    }
  };

  const handleRunDimensionAudit = async () => {
    if (!activeWorkspace) return;
    const values = await manualForm.validateFields();
    setRunningDim(selectedDim);
    try {
      const res = await runAudit(activeWorkspace.id, {
        dimension: selectedDim,
        metrics: values,
      });
      message.success(
        `维度「${selectedDim}」体检完成：得分 ${res.score ?? 0} 分，检出 ${res.issues_json.length} 项问题`
      );
      await refreshAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "维度体检失败");
    } finally {
      setRunningDim(null);
    }
  };

  const handleCsvUpload: UploadProps["customRequest"] = async (options) => {
    if (!activeWorkspace) {
      options.onError?.(new Error("请先选择工作区"));
      return;
    }
    const file = options.file as File;
    setUploadingCsv(true);
    try {
      const res = await importInquiriesCsv(activeWorkspace.id, file);
      const totalMasked = Object.values(res.masking_stats).reduce((a, b) => a + b, 0);
      message.success(
        `成功导入 ${res.imported_count} 条询盘，已强制屏蔽 ${totalMasked} 处敏感个人/企业信息`
      );
      options.onSuccess?.(res);
      await refreshAll();
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : "CSV 导入失败";
      message.error(errMsg);
      options.onError?.(err instanceof Error ? err : new Error(errMsg));
    } finally {
      setUploadingCsv(false);
    }
  };

  const handlePasteImport = async () => {
    if (!activeWorkspace) return;
    const lines = pastedInquiries
      .split(/\r?\n+/)
      .map((line) => line.trim())
      .filter(Boolean);
    if (lines.length === 0) {
      message.warning("请先粘贴至少一条客户咨询或微信聊天文本");
      return;
    }
    setSubmittingPaste(true);
    try {
      const res = await importInquiriesBatch(
        activeWorkspace.id,
        lines.map((line) => ({
          channel: pasteChannel,
          text: line,
          source_ai: pasteSourceAi || undefined,
        }))
      );
      const totalMasked = Object.values(res.masking_stats).reduce((a, b) => a + b, 0);
      message.success(
        `已脱敏导入 ${res.imported_count} 条询盘文本（自动屏蔽 ${totalMasked} 处敏感信息）`
      );
      setPastedInquiries("");
      await refreshAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "粘贴导入失败");
    } finally {
      setSubmittingPaste(false);
    }
  };

  const handleExportChecklist = async (format: "html" | "markdown") => {
    if (!activeWorkspace) return;
    setExporting(true);
    try {
      const res = await exportAuditChecklist(activeWorkspace.id, format);
      setExportResult(res);
      setExportModalOpen(true);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出诊断清单失败");
    } finally {
      setExporting(false);
    }
  };

  const handleDownloadChecklist = () => {
    if (!exportResult) return;
    const mimeType =
      exportResult.format === "html"
        ? "text/html;charset=utf-8"
        : "text/markdown;charset=utf-8";
    const blob = new Blob([exportResult.content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = exportResult.filename;
    link.click();
    URL.revokeObjectURL(url);
  };

  if (!activeWorkspace) {
    return (
      <Card>
        <Empty description="请先在顶部或「1. 总览」创建并选择一个客户工作区" />
      </Card>
    );
  }

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Card
        size="small"
        extra={
          <Space wrap size={tokens.spacing.sm_px}>
            <Button icon={<ReloadOutlined />} onClick={() => void refreshAll()}>
              刷新数据
            </Button>
            <Button
              type="primary"
              icon={<DownloadOutlined />}
              loading={exporting}
              onClick={() => void handleExportChecklist("html")}
            >
              导出《网络营销体检与获客流程诊断清单》(HTML)
            </Button>
            <Button
              icon={<FileTextOutlined />}
              loading={exporting}
              onClick={() => void handleExportChecklist("markdown")}
            >
              导出 Markdown 版
            </Button>
          </Space>
        }
        title={
          <Space size={tokens.spacing.sm_px}>
            <FileSearchOutlined style={{ color: tokens.colors.primary }} />
            <Text strong>
              综合健康评分：{auditOverview?.overall_score ?? "待体检"}
            </Text>
          </Space>
        }
      >
        <Row gutter={[tokens.spacing.sm_px, tokens.spacing.sm_px]}>
          {(auditOverview?.dimension_summary ?? []).map((item) => (
            <Col xs={12} sm={8} lg={3} key={item.dimension}>
              <Card
                size="small"
                style={{
                  background: tokens.colors.bg_layout,
                  borderRadius: tokens.radius.sm_px,
                }}
              >
                <Statistic
                  title={item.dimension_label}
                  value={item.latest_score ?? "—"}
                  suffix={item.latest_score !== null ? "分" : ""}
                  valueStyle={{
                    color:
                      item.latest_score === null
                        ? tokens.colors.text_muted
                        : item.latest_score >= 80
                          ? tokens.colors.success
                          : item.latest_score >= 60
                            ? tokens.colors.warning
                            : tokens.colors.danger,
                  }}
                />
                <Text type="secondary">问题：{item.issue_count} 项</Text>
              </Card>
            </Col>
          ))}
        </Row>
      </Card>

      <Tabs
        items={[
          {
            key: "ai_runs",
            label: "AI 批量实测与预算闸门（T-07）",
            children: <RunWorkbench tokens={tokens} activeWorkspace={activeWorkspace} />,
          },
          {
            key: "c_calibration",
            label: "C 端 10 题校准台（T-08）",
            children: <CalibrationWorkbench tokens={tokens} activeWorkspace={activeWorkspace} />,
          },
          {
            key: "hallucinations",
            label: "AI 幻觉与负面排雷清单（T-09）",
            children: <HallucinationWorkbench tokens={tokens} activeWorkspace={activeWorkspace} />,
          },
          {
            key: "presence_audit",
            label: "全网 6 维体检（官网 / SEO / B2B / 百科 / 工商 / 自媒体）",
            children: (
              <Space
                direction="vertical"
                size={tokens.spacing.md_px}
                style={{ width: "100%" }}
              >
                <Alert
                  type="info"
                  showIcon
                  message="⚡ 一键全网 6 维体检（官网 / SEO / B2B / 百科 / 工商 / 自媒体 / 流程）"
                  description="自动批量测定企业在主流搜索引擎、行业高权平台（1688/爱采购/盖德化工）、百科与企业自媒体的收录与口径一致性，一键消除所有『未测』。"
                  action={
                    <Button
                      type="primary"
                      icon={<ThunderboltOutlined />}
                      loading={runningAllAudits}
                      onClick={() => void handleRunAllAudits()}
                    >
                      立即一键补齐全网 6 维体检
                    </Button>
                  }
                />
                <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                  <Col xs={24} lg={10}>
                    <Card
                      title={
                        <Space size={tokens.spacing.xs_px}>
                          <GlobalOutlined />
                          <Text strong>1. 官网一键技术体检（TDK / JSON-LD / AI 爬虫）</Text>
                        </Space>
                      }
                    >
                      <Space
                        direction="vertical"
                        size={tokens.spacing.sm_px}
                        style={{ width: "100%" }}
                      >
                        <Input
                          placeholder="输入企业真实可访问官网，如 https://www.baidu.com"
                          value={websiteUrl}
                          onChange={(e) => setWebsiteUrl(e.target.value)}
                        />
                        <Text type="secondary">
                          自动抓取首页及子页，检测标题摘要、结构化名片与 10 大 AI 爬虫放行情况。
                        </Text>
                        <Button
                          type="primary"
                          icon={<ThunderboltOutlined />}
                          loading={runningDim === "website"}
                          onClick={() => void handleRunWebsiteAudit()}
                        >
                          开始抓站体检
                        </Button>
                      </Space>
                    </Card>
                  </Col>

                  <Col xs={24} lg={14}>
                    <Card title="2. SEO / B2B / 百科 / 工商 / 自媒体 / 流程 维度核查录入">
                      <Form form={manualForm} layout="vertical" size="small">
                        <Row gutter={tokens.spacing.sm_px}>
                          <Col span={10}>
                            <Form.Item label="选择体检维度">
                              <Select
                                value={selectedDim}
                                onChange={(val) => {
                                  setSelectedDim(val);
                                  manualForm.resetFields();
                                }}
                                options={[
                                  { value: "seo", label: "搜索引擎收录与品牌词 (SEO)" },
                                  { value: "b2b", label: "高权重 B2B 平台入驻" },
                                  { value: "wiki", label: "百科与权威名录词条" },
                                  { value: "registry", label: "工商信息口径一致性" },
                                  { value: "social", label: "官方自媒体内容矩阵" },
                                  { value: "process", label: "内部获客与跟进流程" },
                                ]}
                              />
                            </Form.Item>
                          </Col>
                          <Col span={14} style={{ paddingTop: tokens.spacing.lg_px }}>
                            <Button
                              type="primary"
                              loading={runningDim === selectedDim}
                              onClick={() => void handleRunDimensionAudit()}
                            >
                              生成本维度体检结论
                            </Button>
                          </Col>
                        </Row>

                        {selectedDim === "seo" && (
                          <Row gutter={tokens.spacing.sm_px}>
                            <Col span={8}>
                              <Form.Item
                                name="brand_indexed"
                                label="品牌词首页正常收录"
                                valuePropName="checked"
                                initialValue={false}
                              >
                                <Switch />
                              </Form.Item>
                            </Col>
                            <Col span={8}>
                              <Form.Item
                                name="has_negative_serp"
                                label="存在负面/同名黑厂混淆"
                                valuePropName="checked"
                                initialValue={false}
                              >
                                <Switch />
                              </Form.Item>
                            </Col>
                            <Col span={8}>
                              <Form.Item name="indexed_pages" label="估测收录页数（达标≥20）" initialValue={0}>
                                <InputNumber min={0} style={{ width: "100%" }} />
                              </Form.Item>
                            </Col>
                          </Row>
                        )}

                        {selectedDim === "b2b" && (
                          <>
                            <Form.Item
                              name="registered_domains"
                              label="已入驻的高权重 B2B 平台"
                              initialValue={[]}
                            >
                              <Checkbox.Group
                                options={(activePack?.platforms.b2b ?? []).map((p) => ({
                                  label: `${p.name} (${p.priority})`,
                                  value: p.domain,
                                }))}
                              />
                            </Form.Item>
                            <Form.Item
                              name="has_fact_conflict"
                              label="B2B 店铺参数与已核验事实卡存在冲突"
                              valuePropName="checked"
                              initialValue={false}
                            >
                              <Switch />
                            </Form.Item>
                          </>
                        )}

                        {selectedDim === "wiki" && (
                          <Row gutter={tokens.spacing.sm_px}>
                            <Col span={12}>
                              <Form.Item
                                name="has_wiki_entry"
                                label="已有百度百科企业词条"
                                valuePropName="checked"
                                initialValue={false}
                              >
                                <Switch />
                              </Form.Item>
                            </Col>
                            <Col span={12}>
                              <Form.Item
                                name="is_outdated"
                                label="词条信息陈旧/缺资质锚点"
                                valuePropName="checked"
                                initialValue={false}
                              >
                                <Switch />
                              </Form.Item>
                            </Col>
                          </Row>
                        )}

                        {selectedDim === "registry" && (
                          <Form.Item
                            name="is_consistent_with_facts"
                            label="企查查/天眼查工商简介与事实卡一致"
                            valuePropName="checked"
                            initialValue={false}
                          >
                            <Switch />
                          </Form.Item>
                        )}

                        {selectedDim === "social" && (
                          <Row gutter={tokens.spacing.sm_px}>
                            <Col span={12}>
                              <Form.Item
                                name="has_official_social"
                                label="已开通公众号/知乎机构号"
                                valuePropName="checked"
                                initialValue={false}
                              >
                                <Switch />
                              </Form.Item>
                            </Col>
                            <Col span={12}>
                              <Form.Item name="monthly_posts" label="近月更新篇数" initialValue={0}>
                                <InputNumber min={0} style={{ width: "100%" }} />
                              </Form.Item>
                            </Col>
                          </Row>
                        )}

                        {selectedDim !== "process" ? (
                          <Form.Item
                            name="evidence_urls"
                            label="证据 / 出处链接 URL（选填，多条请换行，将直接展示在体检清单）"
                          >
                            <Input.TextArea
                              rows={2}
                              placeholder="例如：https://www.baidu.com/s?wd=... 或店铺链接"
                            />
                          </Form.Item>
                        ) : (
                          <Alert
                            type="info"
                            showIcon
                            message="点击「生成本维度体检结论」将自动聚合下方已导入的脱敏询盘响应时效与 AI 渠道统计。"
                          />
                        )}
                      </Form>
                    </Card>
                  </Col>
                </Row>

                {latestWebsiteAudit && (
                  <Card
                    size="small"
                    title={
                      <Space size={tokens.spacing.sm_px}>
                        <RobotOutlined style={{ color: tokens.colors.primary }} />
                        <Text strong>
                          官网实时抓站明细与 10 大 AI 爬虫放行矩阵（目标：{latestWebsiteAudit.target_url}）
                        </Text>
                      </Space>
                    }
                  >
                    <Space
                      direction="vertical"
                      size={tokens.spacing.md_px}
                      style={{ width: "100%" }}
                    >
                      <div>
                        <Text strong>AI 搜索与大模型爬虫 robots 放行状态：</Text>
                        <div style={{ marginTop: tokens.spacing.xs_px }}>
                          {aiBotStatuses.length > 0 ? (
                            <Space wrap size={tokens.spacing.xs_px}>
                              {aiBotStatuses.map((bot) => (
                                <Tag
                                  key={bot.name}
                                  color={bot.allowed ? "success" : "error"}
                                >
                                  {bot.name}（{bot.vendor}）：{bot.note}
                                </Tag>
                              ))}
                            </Space>
                          ) : (
                            <Text type="secondary">
                              官网首页未能连通，尚未获取到 robots.txt 爬虫放行状态。
                            </Text>
                          )}
                        </div>
                      </div>

                      {websitePages.length > 0 && (
                        <Table<CrawledPageDetail>
                          rowKey="url"
                          size="small"
                          pagination={false}
                          dataSource={websitePages}
                          columns={[
                            {
                              title: "已抓取页面链接",
                              dataIndex: "url",
                              render: (u: string) => (
                                <a href={u} target="_blank" rel="noreferrer">
                                  {u}
                                </a>
                              ),
                            },
                            { title: "HTTP", dataIndex: "status_code", width: 70 },
                            { title: "Title 标题", dataIndex: "title", width: 220 },
                            {
                              title: "JSON-LD 结构化名片",
                              dataIndex: "jsonld_types",
                              width: 170,
                              render: (types: string[]) =>
                                types.length > 0 ? (
                                  types.map((t) => (
                                    <Tag key={t} color="blue">
                                      {t}
                                    </Tag>
                                  ))
                                ) : (
                                  <Tag color="warning">缺失</Tag>
                                ),
                            },
                            {
                              title: "可见正文字数",
                              dataIndex: "visible_text_chars",
                              width: 110,
                            },
                            {
                              title: "移动端适配",
                              dataIndex: "has_viewport",
                              width: 100,
                              render: (ok: boolean) =>
                                ok ? <Tag color="success">已适配</Tag> : <Tag color="error">未适配</Tag>,
                            },
                          ]}
                        />
                      )}
                    </Space>
                  </Card>
                )}

                {latestDimensionReports.length > 0 && (
                  <Card
                    size="small"
                    title="各维度逐项体检明细报告（含已通过与未达标项）"
                    extra={
                      <Button
                        size="small"
                        type="link"
                        icon={<FileTextOutlined />}
                        onClick={() => void handleExportChecklist("html")}
                      >
                        查看完整交付报告
                      </Button>
                    }
                  >
                    <Row gutter={[tokens.spacing.sm_px, tokens.spacing.sm_px]}>
                      {latestDimensionReports.map((rep) => (
                        <Col xs={24} md={12} key={rep.dimension}>
                          <Card
                            size="small"
                            style={{
                              borderRadius: tokens.radius.sm_px,
                              border: `1px solid ${tokens.colors.border}`,
                            }}
                            title={
                              <Space size={tokens.spacing.sm_px}>
                                <Text strong>{rep.dimensionLabel}</Text>
                                <Tag
                                  color={
                                    rep.score !== null && rep.score >= 80
                                      ? "success"
                                      : rep.score !== null && rep.score >= 60
                                        ? "warning"
                                        : "error"
                                  }
                                >
                                  {rep.score ?? "—"} 分
                                </Tag>
                              </Space>
                            }
                          >
                            <List
                              size="small"
                              dataSource={rep.checkItems}
                              renderItem={(item) => (
                                <List.Item>
                                  <Space direction="vertical" size={0} style={{ width: "100%" }}>
                                    <Space size={tokens.spacing.xs_px}>
                                      {item.passed ? (
                                        <CheckCircleOutlined style={{ color: tokens.colors.success }} />
                                      ) : (
                                        <CloseCircleOutlined style={{ color: tokens.colors.danger }} />
                                      )}
                                      <Text strong={!item.passed}>{item.title}</Text>
                                    </Space>
                                    <Text type="secondary" style={{ paddingLeft: tokens.spacing.md_px }}>
                                      {item.detail}
                                    </Text>
                                    {item.evidence_urls.length > 0 && (
                                      <Space
                                        wrap
                                        size={tokens.spacing.xs_px}
                                        style={{ paddingLeft: tokens.spacing.md_px }}
                                      >
                                        {item.evidence_urls.map((u) => (
                                          <a key={u} href={u} target="_blank" rel="noreferrer">
                                            <LinkOutlined /> {u}
                                          </a>
                                        ))}
                                      </Space>
                                    )}
                                  </Space>
                                </List.Item>
                              )}
                            />
                          </Card>
                        </Col>
                      ))}
                    </Row>
                  </Card>
                )}

                <Card title={`全网硬伤问题与优化清单（共 ${latestIssues.length} 项）`}>
                  <Table<AuditIssueItem & { _dim?: AuditDimension }>
                    rowKey={(rec) => `${rec._dim ?? rec.dimension}-${rec.code}`}
                    size="small"
                    loading={loading}
                    dataSource={latestIssues}
                    pagination={{ pageSize: 8 }}
                    columns={[
                      {
                        title: "严重度",
                        dataIndex: "severity",
                        width: 90,
                        render: (sev: AuditIssueItem["severity"]) => (
                          <Tag color={severityColorMap[sev]}>{sev}</Tag>
                        ),
                      },
                      {
                        title: "问题说明与业务影响（为什么必须改）",
                        width: 340,
                        render: (_, rec) => (
                          <Space direction="vertical" size={tokens.spacing.xs_px}>
                            <Space size={tokens.spacing.xs_px}>
                              <Text strong>{rec.title}</Text>
                              <Tag>{rec.code}</Tag>
                            </Space>
                            {rec.business_impact && (
                              <Text type="secondary">业务影响：{rec.business_impact}</Text>
                            )}
                          </Space>
                        ),
                      },
                      {
                        title: "实测证据与出处链接",
                        width: 300,
                        render: (_, rec) => (
                          <Space direction="vertical" size={tokens.spacing.xs_px}>
                            <Text>{rec.evidence}</Text>
                            {rec.affected_urls.length > 0 && (
                              <Space direction="vertical" size={0}>
                                {rec.affected_urls.map((u) => (
                                  <a key={u} href={u} target="_blank" rel="noreferrer">
                                    <LinkOutlined /> {u}
                                  </a>
                                ))}
                              </Space>
                            )}
                          </Space>
                        ),
                      },
                      {
                        title: "优化整改建议",
                        dataIndex: "recommendation",
                      },
                    ]}
                  />
                </Card>
              </Space>
            ),
          },
          {
            key: "inquiry_and_process",
            label: "询盘自动脱敏导入与内部流程诊断",
            children: (
              <Space
                direction="vertical"
                size={tokens.spacing.md_px}
                style={{ width: "100%" }}
              >
                <Alert
                  type="success"
                  showIcon
                  icon={<SafetyOutlined />}
                  message="作用说明：① 把脱敏后的真实客户提问沉淀为下一阶段（T-06）GEO 必测题库，避免拍脑袋编问题；② 自动诊断销售响应速度与 AI 线索占比，帮你切入高客单价《获客流程优化 SOP》交付。数据库绝不保存任何明文手机/邮箱/人名/公司名。"
                />

                <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                  <Col xs={12} sm={6}>
                    <Card size="small">
                      <Statistic
                        title="已导入脱敏询盘"
                        value={diagnosis?.total_inquiries ?? 0}
                        suffix="条"
                      />
                    </Card>
                  </Col>
                  <Col xs={12} sm={6}>
                    <Card size="small">
                      <Statistic
                        title={`平均首次响应（SLA ≤ ${diagnosis?.sla_target_mins ?? 30}m）`}
                        value={diagnosis?.avg_first_response_mins ?? "—"}
                        suffix={diagnosis?.avg_first_response_mins !== null ? "分钟" : ""}
                      />
                    </Card>
                  </Col>
                  <Col xs={12} sm={6}>
                    <Card size="small">
                      <Statistic
                        title="历史成交转化率"
                        value={((diagnosis?.conversion_rate ?? 0) * 100).toFixed(1)}
                        suffix="%"
                      />
                    </Card>
                  </Col>
                  <Col xs={12} sm={6}>
                    <Card size="small">
                      <Statistic
                        title="AI 搜索渠道占比"
                        value={((diagnosis?.ai_source_rate ?? 0) * 100).toFixed(1)}
                        suffix="%"
                        valueStyle={{ color: tokens.colors.primary }}
                      />
                    </Card>
                  </Col>
                </Row>

                <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                  <Col xs={24} lg={11}>
                    <Card
                      title="方式 A：直接粘贴微信 / 客服聊天文本（零门槛）"
                      extra={<Text type="secondary">每行一条，一键脱敏</Text>}
                    >
                      <Space
                        direction="vertical"
                        size={tokens.spacing.sm_px}
                        style={{ width: "100%" }}
                      >
                        <Row gutter={tokens.spacing.sm_px}>
                          <Col span={12}>
                            <Select
                              style={{ width: "100%" }}
                              value={pasteChannel}
                              onChange={setPasteChannel}
                              options={[
                                { value: "微信/企微聊天", label: "微信/企微聊天" },
                                { value: "百度爱采购", label: "百度爱采购" },
                                { value: "1688后台", label: "1688后台" },
                                { value: "官网表单", label: "官网表单" },
                              ]}
                            />
                          </Col>
                          <Col span={12}>
                            <Select
                              style={{ width: "100%" }}
                              allowClear
                              placeholder="AI来源（如客户提及）"
                              value={pasteSourceAi || undefined}
                              onChange={(val) => setPasteSourceAi(val ?? "")}
                              options={[
                                { value: "豆包", label: "豆包" },
                                { value: "DeepSeek", label: "DeepSeek" },
                                { value: "腾讯元宝", label: "腾讯元宝" },
                                { value: "通义千问", label: "通义千问" },
                              ]}
                            />
                          </Col>
                        </Row>
                        <Input.TextArea
                          rows={4}
                          value={pastedInquiries}
                          onChange={(e) => setPastedInquiries(e.target.value)}
                          placeholder="直接粘贴客户微信或后台导出原文，例如：我是苏州宏达过滤科技有限公司张伟，手机13812345678，请问啤酒过滤用325目硅藻土一吨多少钱？"
                        />
                        <Button
                          type="primary"
                          icon={<SendOutlined />}
                          loading={submittingPaste}
                          onClick={() => void handlePasteImport()}
                        >
                          一键脱敏入库
                        </Button>
                      </Space>
                    </Card>
                  </Col>

                  <Col xs={24} lg={13}>
                    <Card
                      title="方式 B：上传历史询盘 CSV（支持爱采购/1688导出表）"
                      extra={
                        <Button
                          size="small"
                          icon={<DownloadOutlined />}
                          href={API_ENDPOINTS.INQUIRY_TEMPLATE_CSV}
                          target="_blank"
                        >
                          下载标准 CSV 模板
                        </Button>
                      }
                    >
                      <Dragger
                        name="file"
                        multiple={false}
                        showUploadList={false}
                        accept=".csv"
                        customRequest={handleCsvUpload}
                        disabled={uploadingCsv}
                      >
                        <p className="ant-upload-drag-icon">
                          <InboxOutlined style={{ color: tokens.colors.primary }} />
                        </p>
                        <p className="ant-upload-text">点击或拖拽客户询盘 CSV 文件至此</p>
                        <p className="ant-upload-hint">
                          没有表头也没关系，点右上角「下载标准 CSV 模板」直接用 Excel 填写上传
                        </p>
                      </Dragger>
                    </Card>
                  </Col>
                </Row>

                <Card title="流程优化诊断建议（基于响应 SLA / 跟进次数 / AI 渠道占比自动计算）">
                  <List
                    size="small"
                    dataSource={diagnosis?.recommendations ?? []}
                    renderItem={(rec) => <List.Item>• {rec}</List.Item>}
                  />
                </Card>

                <Card title={`已脱敏询盘台账预览（共 ${inquiries.length} 条）`}>
                  <Table<InquiryItem>
                    rowKey="id"
                    size="small"
                    loading={loading}
                    dataSource={inquiries}
                    pagination={{ pageSize: 8 }}
                    columns={[
                      {
                        title: "来源渠道",
                        dataIndex: "channel",
                        width: 110,
                      },
                      {
                        title: "AI 渠道",
                        dataIndex: "source_ai",
                        width: 100,
                        render: (val: string | null) =>
                          val ? <Tag color="blue">{val}</Tag> : <Text type="secondary">—</Text>,
                      },
                      {
                        title: "首次响应 / 跟进",
                        width: 130,
                        render: (_, rec) => (
                          <Text>
                            {rec.first_response_mins ?? "-"}m / {rec.followup_count}次
                          </Text>
                        ),
                      },
                      {
                        title: "脱敏后询盘正文",
                        dataIndex: "masked_text",
                      },
                      {
                        title: "抽取问题（将流入 T-06 题库）",
                        dataIndex: "extracted_questions",
                        width: 250,
                        render: (qs: string[]) =>
                          qs.length > 0 ? qs.join("；") : <Text type="secondary">无显式问句</Text>,
                      },
                    ]}
                  />
                </Card>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        title={`《网络营销体检与获客流程诊断清单》预览（共 ${exportResult?.issue_count ?? 0} 项硬伤）`}
        open={exportModalOpen}
        width={900}
        onCancel={() => setExportModalOpen(false)}
        footer={[
          <Button key="close" onClick={() => setExportModalOpen(false)}>
            关闭
          </Button>,
          <Button
            key="download"
            type="primary"
            icon={<DownloadOutlined />}
            onClick={handleDownloadChecklist}
          >
            下载清单（{exportResult?.filename}）
          </Button>,
        ]}
      >
        {exportResult && (
          <Space
            direction="vertical"
            size={tokens.spacing.sm_px}
            style={{ width: "100%" }}
          >
            <Text type="secondary">后端存档路径：{exportResult.output_path}</Text>
            {exportResult.format === "html" ? (
              <iframe
                title="audit-checklist-preview"
                srcDoc={exportResult.content}
                style={{
                  width: "100%",
                  height: 460,
                  border: `1px solid ${tokens.colors.border}`,
                  borderRadius: tokens.radius.sm_px,
                }}
              />
            ) : (
              <Input.TextArea value={exportResult.content} rows={18} readOnly />
            )}
          </Space>
        )}
      </Modal>
    </Space>
  );
};
