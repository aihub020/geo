import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Col,
  DatePicker,
  Descriptions,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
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
  ExclamationCircleOutlined,
  FileTextOutlined,
  InboxOutlined,
  PlusOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  SyncOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import { AssetGeneratorPanel } from "./AssetGeneratorPanel";
import { ComplianceGatePanel } from "./ComplianceGatePanel";
import { DirectoryCompilerPanel } from "./DirectoryCompilerPanel";
import {
  ExpiryAlertResult,
  ExportSignoffResult,
  FactCardCreatePayload,
  FactCardItem,
  FactCardStatus,
  ParseStatus,
  SourceDocumentItem,
  createFactCard,
  exportSignoffSheet,
  fetchDocuments,
  fetchExpiryAlerts,
  fetchFactCards,
  parseDocument,
  updateFactCard,
  uploadDocument,
} from "../services/factApi";

const { Text, Paragraph } = Typography;
const { Dragger } = Upload;

export interface FactConfigMeta {
  cert_expiry_warn_days: number;
  max_upload_size_mb: number;
  allowed_extensions: string[];
  allowed_categories: string[];
}

interface FactsWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
  factConfig?: FactConfigMeta;
}

const DEFAULT_FACT_CONFIG: FactConfigMeta = {
  cert_expiry_warn_days: 30,
  max_upload_size_mb: 50,
  allowed_extensions: [".pdf", ".docx", ".txt", ".md"],
  allowed_categories: [
    "product_spec",
    "certification",
    "company_profile",
    "application",
    "process",
    "case_study",
  ],
};

const CATEGORY_LABEL_MAP: Record<string, string> = {
  product_spec: "产品规格参数",
  certification: "资质认证与标准",
  company_profile: "企业概况与产地",
  application: "适用工况与应用",
  process: "生产加工工艺",
  case_study: "客户应用案例",
};

const PARSE_STATUS_META: Record<ParseStatus, { label: string; color: string }> = {
  pending: { label: "待解析", color: "default" },
  parsed: { label: "已解析", color: "success" },
  failed: { label: "解析失败", color: "error" },
};

const FACT_STATUS_META: Record<FactCardStatus, { label: string; color: string }> = {
  draft: { label: "待核验", color: "processing" },
  verified: { label: "已核验", color: "success" },
  client_signed: { label: "客户已签收", color: "purple" },
  rejected: { label: "已驳回", color: "error" },
  expired: { label: "已过期", color: "warning" },
};

interface FactEditFormValues {
  category: string;
  subject: string;
  attribute: string;
  raw_value: string;
  unit?: string;
  source_page?: number;
  source_excerpt?: string;
  expires_at?: dayjs.Dayjs | null;
}

export const FactsWorkbench: React.FC<FactsWorkbenchProps> = ({
  tokens,
  activeWorkspace,
  factConfig,
}) => {
  const effectiveFactConfig = factConfig ?? DEFAULT_FACT_CONFIG;

  const [documents, setDocuments] = useState<SourceDocumentItem[]>([]);
  const [facts, setFacts] = useState<FactCardItem[]>([]);
  const [expiryAlerts, setExpiryAlerts] = useState<ExpiryAlertResult | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [uploading, setUploading] = useState<boolean>(false);
  const [parsingDocId, setParsingDocId] = useState<string | null>(null);

  const [statusFilter, setStatusFilter] = useState<FactCardStatus | "all">("all");
  const [docFilter, setDocFilter] = useState<string>("all");
  const [selectedFactId, setSelectedFactId] = useState<string | null>(null);

  const [editForm] = Form.useForm<FactEditFormValues>();
  const [savingFact, setSavingFact] = useState<boolean>(false);

  const [signModalOpen, setSignModalOpen] = useState<boolean>(false);
  const [signerName, setSignerName] = useState<string>("");

  const [createModalOpen, setCreateModalOpen] = useState<boolean>(false);
  const [createForm] = Form.useForm<FactEditFormValues & { source_doc_id: string }>();

  const [exportModalOpen, setExportModalOpen] = useState<boolean>(false);
  const [exportingFormat, setExportingFormat] = useState<"html" | "markdown">("html");
  const [exportResult, setExportResult] = useState<ExportSignoffResult | null>(null);
  const [exporting, setExporting] = useState<boolean>(false);

  const refreshAll = useCallback(async () => {
    if (!activeWorkspace) {
      setDocuments([]);
      setFacts([]);
      setExpiryAlerts(null);
      setSelectedFactId(null);
      return;
    }
    setLoading(true);
    try {
      const [docList, factList, alertInfo] = await Promise.all([
        fetchDocuments(activeWorkspace.id),
        fetchFactCards(activeWorkspace.id, {
          status: statusFilter === "all" ? undefined : statusFilter,
          source_doc_id: docFilter === "all" ? undefined : docFilter,
        }),
        fetchExpiryAlerts(activeWorkspace.id),
      ]);
      setDocuments(docList);
      setFacts(factList);
      setExpiryAlerts(alertInfo);
      setSelectedFactId((prev) => {
        if (prev && factList.some((item) => item.id === prev)) {
          return prev;
        }
        return factList[0]?.id ?? null;
      });
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载事实库数据失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, statusFilter, docFilter]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  const selectedFact = useMemo(
    () => facts.find((item) => item.id === selectedFactId) ?? null,
    [facts, selectedFactId]
  );

  useEffect(() => {
    if (!selectedFact) {
      editForm.resetFields();
      return;
    }
    editForm.setFieldsValue({
      category: selectedFact.category,
      subject: selectedFact.subject,
      attribute: selectedFact.attribute,
      raw_value: selectedFact.raw_value,
      unit: selectedFact.unit ?? "",
      source_page: selectedFact.source_page ?? undefined,
      source_excerpt: selectedFact.source_excerpt ?? "",
      expires_at: selectedFact.expires_at ? dayjs(selectedFact.expires_at) : null,
    });
  }, [selectedFact, editForm]);

  const stats = useMemo(() => {
    return {
      total: facts.length,
      draft: facts.filter((f) => f.status === "draft").length,
      verified: facts.filter((f) => f.status === "verified").length,
      signed: facts.filter((f) => f.status === "client_signed").length,
    };
  }, [facts]);

  const handleUploadCustomRequest: UploadProps["customRequest"] = async (options) => {
    if (!activeWorkspace) {
      options.onError?.(new Error("请先选择工作区"));
      return;
    }
    const file = options.file as File;
    setUploading(true);
    try {
      const res = await uploadDocument(activeWorkspace.id, file);
      if (res.deduplicated) {
        message.info(`文件「${res.document.filename}」sha256 已存在，自动复用原资料记录`);
      } else {
        message.success(`文件「${res.document.filename}」上传成功`);
      }
      options.onSuccess?.(res);
      await refreshAll();
    } catch (err) {
      const errMsg = err instanceof Error ? err.message : "上传失败";
      message.error(errMsg);
      options.onError?.(err instanceof Error ? err : new Error(errMsg));
    } finally {
      setUploading(false);
    }
  };

  const handleParseDocument = async (doc: SourceDocumentItem) => {
    if (!activeWorkspace) return;
    setParsingDocId(doc.id);
    try {
      const res = await parseDocument(activeWorkspace.id, doc.id, false);
      message.success(
        `「${res.document.filename}」解析完成（${res.document.parser_used ?? "解析器"}），抽取 ${res.extracted_count} 条候选事实卡`
      );
      await refreshAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "文档解析失败");
    } finally {
      setParsingDocId(null);
    }
  };

  const handleSaveFactEdits = async () => {
    if (!activeWorkspace || !selectedFact) return;
    const values = await editForm.validateFields();
    setSavingFact(true);
    try {
      const updated = await updateFactCard(activeWorkspace.id, selectedFact.id, {
        category: values.category,
        subject: values.subject,
        attribute: values.attribute,
        raw_value: values.raw_value,
        unit: values.unit?.trim() ? values.unit.trim() : null,
        source_page: values.source_page ?? null,
        source_excerpt: values.source_excerpt ?? null,
        expires_at: values.expires_at ? values.expires_at.format("YYYY-MM-DD") : null,
      });
      message.success(`已保存修改（v${updated.version}）并重新计算标准归一值`);
      await refreshAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSavingFact(false);
    }
  };

  const handleTransitionStatus = async (
    targetStatus: FactCardStatus,
    explicitSigner?: string
  ) => {
    if (!activeWorkspace || !selectedFact) return;
    setSavingFact(true);
    try {
      await updateFactCard(activeWorkspace.id, selectedFact.id, {
        status: targetStatus,
        signed_by: explicitSigner,
      });
      message.success(`事实卡状态已更新为「${FACT_STATUS_META[targetStatus].label}」`);
      await refreshAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "状态流转失败");
    } finally {
      setSavingFact(false);
    }
  };

  const handleCreateManualFact = async () => {
    if (!activeWorkspace) return;
    const values = await createForm.validateFields();
    setSavingFact(true);
    try {
      const payload: FactCardCreatePayload = {
        category: values.category,
        subject: values.subject,
        attribute: values.attribute,
        raw_value: values.raw_value,
        unit: values.unit?.trim() ? values.unit.trim() : null,
        source_doc_id: values.source_doc_id,
        source_page: values.source_page ?? 1,
        source_excerpt: values.source_excerpt ?? "",
        expires_at: values.expires_at ? values.expires_at.format("YYYY-MM-DD") : null,
      };
      const created = await createFactCard(activeWorkspace.id, payload);
      message.success("已补充草稿事实卡");
      setCreateModalOpen(false);
      createForm.resetFields();
      setSelectedFactId(created.id);
      await refreshAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "新增失败");
    } finally {
      setSavingFact(false);
    }
  };

  const handleExportSignoff = async (format: "html" | "markdown") => {
    if (!activeWorkspace) return;
    setExporting(true);
    setExportingFormat(format);
    try {
      const res = await exportSignoffSheet(activeWorkspace.id, format);
      setExportResult(res);
      setExportModalOpen(true);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出确认单失败");
    } finally {
      setExporting(false);
    }
  };

  const handleDownloadExportedFile = () => {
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
    <Tabs
      defaultActiveKey="facts"
      items={[
        {
          key: "facts",
          label: "资料解析与事实卡核验（T-04）",
          children: (
            <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      {expiryAlerts && (expiryAlerts.expired_count > 0 || expiryAlerts.expiring_soon_count > 0) && (
        <Alert
          type={expiryAlerts.expired_count > 0 ? "error" : "warning"}
          showIcon
          icon={<ExclamationCircleOutlined />}
          message={`资质证书到期预警（预警窗口：${expiryAlerts.warn_days} 天）`}
          description={`已过期 ${expiryAlerts.expired_count} 项（已自动停用并剔除出确认单），未来 ${expiryAlerts.warn_days} 天内即将到期 ${expiryAlerts.expiring_soon_count} 项，请及时向客户催收新证书。`}
        />
      )}

      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic title="当前筛选事实总数" value={stats.total} />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="待核验 (draft)"
              value={stats.draft}
              valueStyle={{ color: tokens.colors.primary }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="已核验 (verified)"
              value={stats.verified}
              valueStyle={{ color: tokens.colors.success }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="客户已签收 (client_signed)"
              value={stats.signed}
              valueStyle={{ color: tokens.colors.warning }}
            />
          </Card>
        </Col>
      </Row>

      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={24} lg={9}>
          <Card
            title="1. 企业资料上传（同工作区 sha256 自动去重）"
            extra={
              <Text type="secondary">
                支持 {effectiveFactConfig.allowed_extensions.join(" / ")}（≤{" "}
                {effectiveFactConfig.max_upload_size_mb} MB）
              </Text>
            }
          >
            <Dragger
              name="file"
              multiple={false}
              showUploadList={false}
              accept={effectiveFactConfig.allowed_extensions.join(",")}
              customRequest={handleUploadCustomRequest}
              disabled={uploading}
            >
              <p className="ant-upload-drag-icon">
                <InboxOutlined style={{ color: tokens.colors.primary }} />
              </p>
              <p className="ant-upload-text">点击或拖拽企业画册、产品规格书、检测报告至此</p>
              <p className="ant-upload-hint">
                Word / Markdown 实时抽取参数表；PDF 扫描件由 Docling + RapidOCR 识别页码与表格
              </p>
            </Dragger>
          </Card>
        </Col>

        <Col xs={24} lg={15}>
          <Card
            title={`2. 已上传资料与解析进度（${documents.length} 份）`}
            extra={
              <Button icon={<ReloadOutlined />} size="small" onClick={() => void refreshAll()}>
                刷新列表
              </Button>
            }
          >
            <Table<SourceDocumentItem>
              rowKey="id"
              size="small"
              loading={loading}
              dataSource={documents}
              pagination={{ pageSize: 4 }}
              columns={[
                {
                  title: "文件名",
                  dataIndex: "filename",
                  render: (val: string, record) => (
                    <Space direction="vertical" size={0}>
                      <Text strong>{val}</Text>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        SHA256: {record.sha256.slice(0, 12)}...
                      </Text>
                    </Space>
                  ),
                },
                {
                  title: "解析状态",
                  dataIndex: "parse_status",
                  render: (statusVal: ParseStatus, record) => {
                    const meta = PARSE_STATUS_META[statusVal];
                    return (
                      <Space direction="vertical" size={0}>
                        <Tag color={meta.color}>{meta.label}</Tag>
                        {record.error_msg && (
                          <Text type="danger" style={{ fontSize: 12 }}>
                            {record.error_msg}
                          </Text>
                        )}
                      </Space>
                    );
                  },
                },
                {
                  title: "解析引擎 / 页数",
                  render: (_, record) => (
                    <Text>
                      {record.parser_used ?? "—"} / {record.page_count ?? "-"} 页
                    </Text>
                  ),
                },
                {
                  title: "关联事实",
                  dataIndex: "fact_count",
                  render: (cnt: number) => <Tag color="blue">{cnt} 条</Tag>,
                },
                {
                  title: "操作",
                  render: (_, record) => (
                    <Button
                      size="small"
                      type="primary"
                      ghost
                      icon={<SyncOutlined spin={parsingDocId === record.id} />}
                      loading={parsingDocId === record.id}
                      onClick={() => void handleParseDocument(record)}
                    >
                      {record.parse_status === "parsed" ? "重新解析" : "开始解析"}
                    </Button>
                  ),
                },
              ]}
            />
          </Card>
        </Col>
      </Row>

      <Card
        title="3. 事实卡左右对照核验台"
        extra={
          <Space wrap size={tokens.spacing.sm_px}>
            <Select
              style={{ width: 140 }}
              value={statusFilter}
              onChange={(val) => setStatusFilter(val)}
              options={[
                { value: "all", label: "全部状态" },
                { value: "draft", label: "待核验 (draft)" },
                { value: "verified", label: "已核验 (verified)" },
                { value: "client_signed", label: "已签收 (signed)" },
                { value: "rejected", label: "已驳回 (rejected)" },
                { value: "expired", label: "已过期 (expired)" },
              ]}
            />
            <Select
              style={{ width: 180 }}
              value={docFilter}
              onChange={(val) => setDocFilter(val)}
              options={[
                { value: "all", label: "全部来源资料" },
                ...documents.map((d) => ({ value: d.id, label: d.filename })),
              ]}
            />
            <Button
              icon={<PlusOutlined />}
              disabled={documents.length === 0}
              onClick={() => {
                createForm.setFieldsValue({
                  category: effectiveFactConfig.allowed_categories[0],
                  source_doc_id: documents[0]?.id,
                  source_page: 1,
                });
                setCreateModalOpen(true);
              }}
            >
              人工补录
            </Button>
            <Button
              type="primary"
              icon={<DownloadOutlined />}
              loading={exporting && exportingFormat === "html"}
              onClick={() => void handleExportSignoff("html")}
            >
              导出《客户事实确认单》(HTML)
            </Button>
            <Button
              icon={<FileTextOutlined />}
              loading={exporting && exportingFormat === "markdown"}
              onClick={() => void handleExportSignoff("markdown")}
            >
              导出 Markdown 版
            </Button>
          </Space>
        }
      >
        <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
          <Col xs={24} lg={13}>
            <Table<FactCardItem>
              rowKey="id"
              size="small"
              loading={loading}
              dataSource={facts}
              pagination={{ pageSize: 8 }}
              onRow={(record) => ({
                onClick: () => setSelectedFactId(record.id),
                style: {
                  cursor: "pointer",
                  backgroundColor:
                    record.id === selectedFactId ? tokens.colors.bg_layout : undefined,
                },
              })}
              columns={[
                {
                  title: "主体 / 牌号",
                  dataIndex: "subject",
                  width: 110,
                  render: (val: string) => <Text strong>{val}</Text>,
                },
                {
                  title: "属性指标",
                  dataIndex: "attribute",
                  width: 120,
                  render: (val: string, record) => (
                    <Space direction="vertical" size={0}>
                      <Text>{val}</Text>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {CATEGORY_LABEL_MAP[record.category] ?? record.category}
                      </Text>
                    </Space>
                  ),
                },
                {
                  title: "原文值 / 标准归一",
                  render: (_, record) => (
                    <Space direction="vertical" size={0}>
                      <Text>
                        {record.raw_value}
                        {record.unit ? ` (${record.unit})` : ""}
                      </Text>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {record.normalized_value !== null
                          ? `标准：${record.normalized_value} ${record.normalized_unit ?? ""}`
                          : "非数值 / 文本事实"}
                      </Text>
                    </Space>
                  ),
                },
                {
                  title: "页码",
                  dataIndex: "source_page",
                  width: 70,
                  render: (p: number | null) => (p ? `P.${p}` : "—"),
                },
                {
                  title: "状态",
                  dataIndex: "status",
                  width: 110,
                  render: (st: FactCardStatus, record) => {
                    const meta = FACT_STATUS_META[st];
                    return (
                      <Space direction="vertical" size={0}>
                        <Tag color={meta.color}>{meta.label}</Tag>
                        {record.is_expiring_soon && (
                          <Tag color="warning">剩 {record.days_until_expiry} 天</Tag>
                        )}
                      </Space>
                    );
                  },
                },
              ]}
            />
          </Col>

          <Col xs={24} lg={11}>
            {selectedFact ? (
              <Card
                size="small"
                style={{
                  border: `1px solid ${tokens.colors.border}`,
                  borderRadius: tokens.radius.md_px,
                }}
                title={
                  <Space size={tokens.spacing.sm_px}>
                    <SafetyCertificateOutlined style={{ color: tokens.colors.primary }} />
                    <Text strong>
                      核验详情（v{selectedFact.version}）
                    </Text>
                    <Tag color={FACT_STATUS_META[selectedFact.status].color}>
                      {FACT_STATUS_META[selectedFact.status].label}
                    </Tag>
                  </Space>
                }
              >
                <Space
                  direction="vertical"
                  size={tokens.spacing.sm_px}
                  style={{ width: "100%" }}
                >
                  <Descriptions column={1} size="small" bordered>
                    <Descriptions.Item label="来源文件与页码">
                      {selectedFact.source_filename}（第 {selectedFact.source_page ?? "-"} 页）
                    </Descriptions.Item>
                    <Descriptions.Item label="原文摘录溯源">
                      <Paragraph
                        style={{
                          marginBottom: 0,
                          background: tokens.colors.bg_layout,
                          padding: tokens.spacing.sm_px,
                          borderRadius: tokens.radius.sm_px,
                        }}
                      >
                        {selectedFact.source_excerpt || "暂无原文摘录"}
                      </Paragraph>
                    </Descriptions.Item>
                    <Descriptions.Item label="标准归一结果">
                      {selectedFact.normalized_value !== null ? (
                        <Tag color="blue">
                          {selectedFact.normalized_value} {selectedFact.normalized_unit ?? ""}
                        </Tag>
                      ) : (
                        <Text type="secondary">非数值型事实卡（保留原文校验）</Text>
                      )}
                    </Descriptions.Item>
                    {selectedFact.signed_by && (
                      <Descriptions.Item label="客户签收留痕">
                        {selectedFact.signed_by}（{selectedFact.signed_at}）
                      </Descriptions.Item>
                    )}
                  </Descriptions>

                  <Form form={editForm} layout="vertical" size="small">
                    <Row gutter={tokens.spacing.sm_px}>
                      <Col span={12}>
                        <Form.Item
                          name="category"
                          label="分类"
                          rules={[{ required: true }]}
                        >
                          <Select
                            options={effectiveFactConfig.allowed_categories.map((c) => ({
                              value: c,
                              label: CATEGORY_LABEL_MAP[c] ?? c,
                            }))}
                          />
                        </Form.Item>
                      </Col>
                      <Col span={12}>
                        <Form.Item
                          name="subject"
                          label="主体 / 牌号"
                          rules={[{ required: true }]}
                        >
                          <Input />
                        </Form.Item>
                      </Col>
                    </Row>

                    <Row gutter={tokens.spacing.sm_px}>
                      <Col span={12}>
                        <Form.Item
                          name="attribute"
                          label="属性指标"
                          rules={[{ required: true }]}
                        >
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col span={6}>
                        <Form.Item
                          name="raw_value"
                          label="原文值"
                          rules={[{ required: true }]}
                        >
                          <Input />
                        </Form.Item>
                      </Col>
                      <Col span={6}>
                        <Form.Item name="unit" label="单位">
                          <Input placeholder="如 Darcy / 目" />
                        </Form.Item>
                      </Col>
                    </Row>

                    <Row gutter={tokens.spacing.sm_px}>
                      <Col span={10}>
                        <Form.Item name="source_page" label="出处页码">
                          <InputNumber min={1} style={{ width: "100%" }} />
                        </Form.Item>
                      </Col>
                      <Col span={14}>
                        <Form.Item name="expires_at" label="证书到期日">
                          <DatePicker style={{ width: "100%" }} />
                        </Form.Item>
                      </Col>
                    </Row>

                    <Form.Item name="source_excerpt" label="原文摘录">
                      <Input.TextArea rows={2} />
                    </Form.Item>
                  </Form>

                  <Space wrap size={tokens.spacing.sm_px}>
                    <Button
                      loading={savingFact}
                      onClick={() => void handleSaveFactEdits()}
                    >
                      保存修改并重算归一值
                    </Button>
                    {(selectedFact.status === "draft" ||
                      selectedFact.status === "rejected" ||
                      selectedFact.status === "expired") && (
                      <Button
                        type="primary"
                        icon={<CheckCircleOutlined />}
                        loading={savingFact}
                        onClick={() =>
                          void handleTransitionStatus(
                            selectedFact.status === "draft" ? "verified" : "draft"
                          )
                        }
                      >
                        {selectedFact.status === "draft" ? "核验通过" : "退回待核验"}
                      </Button>
                    )}
                    {selectedFact.status === "verified" && (
                      <Button
                        type="primary"
                        icon={<SafetyCertificateOutlined />}
                        loading={savingFact}
                        onClick={() => {
                          setSignerName("");
                          setSignModalOpen(true);
                        }}
                      >
                        客户签收确认
                      </Button>
                    )}
                    {(selectedFact.status === "draft" ||
                      selectedFact.status === "verified") && (
                      <Button
                        danger
                        icon={<CloseCircleOutlined />}
                        loading={savingFact}
                        onClick={() => void handleTransitionStatus("rejected")}
                      >
                        驳回作废
                      </Button>
                    )}
                  </Space>
                </Space>
              </Card>
            ) : (
              <Card size="small">
                <Empty description="请在左侧选择一条事实卡进行原文对照核验" />
              </Card>
            )}
          </Col>
        </Row>
      </Card>

      <Modal
        title="登记客户签收人"
        open={signModalOpen}
        onCancel={() => setSignModalOpen(false)}
        onOk={() => {
          if (!signerName.trim()) {
            message.warning("请填写客户签收人姓名");
            return;
          }
          setSignModalOpen(false);
          void handleTransitionStatus("client_signed", signerName.trim());
        }}
      >
        <Input
          placeholder="请输入客户方确认人姓名（如：王厂长 / 李经理）"
          value={signerName}
          onChange={(e) => setSignerName(e.target.value)}
        />
      </Modal>

      <Modal
        title="人工补录事实卡"
        open={createModalOpen}
        onCancel={() => setCreateModalOpen(false)}
        onOk={() => void handleCreateManualFact()}
        confirmLoading={savingFact}
      >
        <Form form={createForm} layout="vertical">
          <Form.Item
            name="source_doc_id"
            label="关联来源资料"
            rules={[{ required: true }]}
          >
            <Select
              options={documents.map((d) => ({ value: d.id, label: d.filename }))}
            />
          </Form.Item>
          <Form.Item name="category" label="分类" rules={[{ required: true }]}>
            <Select
              options={effectiveFactConfig.allowed_categories.map((c) => ({
                value: c,
                label: CATEGORY_LABEL_MAP[c] ?? c,
              }))}
            />
          </Form.Item>
          <Form.Item name="subject" label="主体 / 牌号" rules={[{ required: true }]}>
            <Input placeholder="如 型号A-200 或 企业主体名称" />
          </Form.Item>
          <Form.Item name="attribute" label="属性指标" rules={[{ required: true }]}>
            <Input placeholder="如 加工精度 / 耐温范围 / ISO认证" />
          </Form.Item>
          <Row gutter={tokens.spacing.sm_px}>
            <Col span={14}>
              <Form.Item name="raw_value" label="原文数值" rules={[{ required: true }]}>
                <Input placeholder="如 ±0.05 或 120" />
              </Form.Item>
            </Col>
            <Col span={10}>
              <Form.Item name="unit" label="单位">
                <Input placeholder="如 mm / 袋/分钟 / ℃" />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={tokens.spacing.sm_px}>
            <Col span={10}>
              <Form.Item name="source_page" label="出处页码">
                <InputNumber min={1} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
            <Col span={14}>
              <Form.Item name="expires_at" label="证书有效期">
                <DatePicker style={{ width: "100%" }} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="source_excerpt" label="原文摘录">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={`《客户事实确认单》导出预览（共 ${exportResult?.fact_count ?? 0} 条有效事实）`}
        open={exportModalOpen}
        width={880}
        onCancel={() => setExportModalOpen(false)}
        footer={[
          <Button key="close" onClick={() => setExportModalOpen(false)}>
            关闭
          </Button>,
          <Button
            key="download"
            type="primary"
            icon={<DownloadOutlined />}
            onClick={handleDownloadExportedFile}
          >
            下载文件（{exportResult?.filename}）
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
                title="fact-signoff-preview"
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
          ),
        },
        {
          key: "compliance",
          label: "合规闸门与资产安检（T-14）",
          children: (
            <ComplianceGatePanel
              tokens={tokens}
              activeWorkspace={activeWorkspace}
            />
          ),
        },
        {
          key: "asset_generator",
          label: "资产编译向导（T-15）",
          children: (
            <AssetGeneratorPanel
              tokens={tokens}
              activeWorkspace={activeWorkspace}
            />
          ),
        },
        {
          key: "directory_preview",
          label: "L1 档案库静态编译（T-16）",
          children: (
            <DirectoryCompilerPanel
              tokens={tokens}
              activeWorkspace={activeWorkspace}
            />
          ),
        },
      ]}
    />
  );
};
