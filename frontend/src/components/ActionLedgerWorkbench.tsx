import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  AutoComplete,
  Button,
  Card,
  Col,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Statistic,
  Switch,
  Table,
  Tag,
  Tooltip,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import {
  CheckCircleOutlined,
  CopyOutlined,
  DeleteOutlined,
  EditOutlined,
  EyeOutlined,
  LinkOutlined,
  PlusOutlined,
  RadarChartOutlined,
  ReloadOutlined,
  SendOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import {
  type ActionLedgerMetaResult,
  type ActionLogItem,
  type ActionLogListResult,
  createActionLog,
  deleteActionLog,
  fetchActionLedgerMeta,
  fetchActionLogs,
  syncActionLogCitations,
  updateActionLog,
} from "../services/actionApi";
import {
  type DirectoryStatusResult,
  type GeneratedAssetItem,
  fetchWorkspaceAssetDetail,
  fetchWorkspaceDirectory,
  updateDirectoryIndexSubmission,
} from "../services/assetApi";
import { type QuestionItem, fetchQuestions } from "../services/questionApi";
import type { WorkspaceItem } from "../services/workspaceApi";

const { Text, Paragraph } = Typography;

interface ActionLedgerWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
}

const ASSET_TYPE_DEFAULT_ACTION: Record<string, string> = {
  directory_page: "l1_directory_publish",
  article: "l2_article_publish",
  site_fix_pack: "l3_site_fix",
  marketing_plan: "other_action",
  process_sop: "other_action",
};

const ASSET_TYPE_LABELS: Record<string, string> = {
  article: "行业选型稿件",
  site_fix_pack: "官网改造包",
  marketing_plan: "网络营销规划书",
  process_sop: "获客流程 SOP",
  directory_page: "L1 档案页",
  audit_report_fast: "快速体检报告",
  audit_report_deep: "深度体检报告",
  monthly_report: "月度考核报告",
};

function formatDateTimeInputValue(iso: string | null | undefined): string {
  const d = iso ? new Date(iso) : new Date();
  if (Number.isNaN(d.getTime())) {
    return new Date().toISOString().slice(0, 16);
  }
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function formatDisplayTime(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", { hour12: false });
}

export const ActionLedgerWorkbench: React.FC<ActionLedgerWorkbenchProps> = ({
  tokens,
  activeWorkspace,
}) => {
  const [meta, setMeta] = useState<ActionLedgerMetaResult | null>(null);
  const [listData, setListData] = useState<ActionLogListResult | null>(null);
  const [directoryData, setDirectoryData] = useState<DirectoryStatusResult | null>(null);
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [syncing, setSyncing] = useState<boolean>(false);

  const [filterActionType, setFilterActionType] = useState<string | undefined>(undefined);
  const [filterIndexSubmitted, setFilterIndexSubmitted] = useState<string>("all");

  // 登记 / 编辑弹窗
  const [modalOpen, setModalOpen] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [editingLog, setEditingLog] = useState<ActionLogItem | null>(null);
  const [selectedReadyAsset, setSelectedReadyAsset] = useState<GeneratedAssetItem | null>(null);
  const [form] = Form.useForm();

  // 正文预览抽屉
  const [previewAsset, setPreviewAsset] = useState<GeneratedAssetItem | null>(null);
  const [loadingPreview, setLoadingPreview] = useState<boolean>(false);

  // 引用命中明细弹窗
  const [hitDetailLog, setHitDetailLog] = useState<ActionLogItem | null>(null);

  const loadAll = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const indexFilter =
        filterIndexSubmitted === "yes"
          ? true
          : filterIndexSubmitted === "no"
            ? false
            : undefined;
      const [metaRes, logsRes, qsRes, dirRes] = await Promise.all([
        fetchActionLedgerMeta(activeWorkspace.id),
        fetchActionLogs(activeWorkspace.id, {
          action_type: filterActionType,
          index_submitted: indexFilter,
        }),
        fetchQuestions(activeWorkspace.id),
        fetchWorkspaceDirectory(activeWorkspace.id).catch(() => null),
      ]);
      setMeta(metaRes);
      setListData(logsRes);
      setQuestions(qsRes);
      setDirectoryData(dirRes);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "加载执行台账失败";
      message.error(msg);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, filterActionType, filterIndexSubmitted]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleCopyAssetContent = async (asset: GeneratedAssetItem) => {
    if (!activeWorkspace) return;
    try {
      const detail = await fetchWorkspaceAssetDetail(activeWorkspace.id, asset.id);
      const text = detail.content || "";
      if (!text.trim()) {
        message.warning("该资产暂无可复制的正文内容");
        return;
      }
      await navigator.clipboard.writeText(text);
      message.success(`已复制「${detail.title}」正文到剪贴板，请直接粘贴至目标平台发布`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "复制正文失败";
      message.error(msg);
    }
  };

  const handleOpenPreview = async (asset: GeneratedAssetItem) => {
    if (!activeWorkspace) return;
    setLoadingPreview(true);
    try {
      const detail = await fetchWorkspaceAssetDetail(activeWorkspace.id, asset.id);
      setPreviewAsset(detail);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "读取资产正文失败";
      message.error(msg);
    } finally {
      setLoadingPreview(false);
    }
  };

  const openCreateModalForAsset = (asset: GeneratedAssetItem) => {
    setEditingLog(null);
    setSelectedReadyAsset(asset);
    form.resetFields();
    form.setFieldsValue({
      action_type: ASSET_TYPE_DEFAULT_ACTION[asset.asset_type] ?? "l2_article_publish",
      platform: meta?.platforms.find((p) => p.category === "media_and_associations")?.name ?? "",
      published_url: "",
      published_at: formatDateTimeInputValue(null),
      question_ids: [],
      index_submitted: false,
    });
    setModalOpen(true);
  };

  const openCreateStandaloneModal = () => {
    setEditingLog(null);
    setSelectedReadyAsset(null);
    form.resetFields();
    form.setFieldsValue({
      action_type: meta?.action_types[0]?.key ?? "l1_directory_publish",
      platform: meta?.platforms[0]?.name ?? "",
      published_url: directoryData?.public_url ?? "",
      published_at: formatDateTimeInputValue(null),
      question_ids: [],
      index_submitted: false,
    });
    setModalOpen(true);
  };

  const openEditModal = (log: ActionLogItem) => {
    setEditingLog(log);
    setSelectedReadyAsset(null);
    form.resetFields();
    form.setFieldsValue({
      action_type: log.action_type,
      platform: log.platform,
      published_url: log.published_url,
      published_at: formatDateTimeInputValue(log.published_at),
      question_ids: log.question_ids,
      index_submitted: log.index_submitted,
    });
    setModalOpen(true);
  };

  const handleSubmitModal = async () => {
    if (!activeWorkspace) return;
    try {
      const values = await form.validateFields();
      setSubmitting(true);
      const publishedAtIso = values.published_at
        ? new Date(values.published_at).toISOString()
        : new Date().toISOString();

      if (editingLog) {
        await updateActionLog(activeWorkspace.id, editingLog.id, {
          action_type: values.action_type,
          platform: values.platform,
          published_url: values.published_url,
          published_at: publishedAtIso,
          question_ids: values.question_ids ?? [],
          index_submitted: Boolean(values.index_submitted),
        });
        message.success("执行台账已更新并自动刷新引用命中匹配");
      } else {
        const res = await createActionLog(activeWorkspace.id, {
          action_type: values.action_type,
          platform: values.platform,
          published_url: values.published_url,
          published_at: publishedAtIso,
          question_ids: values.question_ids ?? [],
          asset_id: selectedReadyAsset?.id ?? null,
          index_submitted: Boolean(values.index_submitted),
        });
        if (selectedReadyAsset && res.asset_status === "published") {
          message.success(
            `已登记发布 URL，资产「${selectedReadyAsset.title}」已自动流转为已发布（published）`
          );
        } else {
          message.success("已登记执行台账并完成 AI 引用命中匹配");
        }
      }
      setModalOpen(false);
      await loadAll();
    } catch (err) {
      if (err && typeof err === "object" && "errorFields" in err) {
        return;
      }
      const msg = err instanceof Error ? err.message : "保存执行台账失败";
      message.error(msg);
    } finally {
      setSubmitting(false);
    }
  };

  const handleToggleIndexSubmitted = async (log: ActionLogItem, checked: boolean) => {
    if (!activeWorkspace) return;
    try {
      await updateActionLog(activeWorkspace.id, log.id, { index_submitted: checked });
      message.success(checked ? "已标记为已提交搜索引擎索引" : "已取消索引提交标记");
      await loadAll();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "更新索引提交状态失败";
      message.error(msg);
    }
  };

  const handleDeleteLog = async (log: ActionLogItem) => {
    if (!activeWorkspace) return;
    try {
      await deleteActionLog(activeWorkspace.id, log.id);
      message.success("已删除该条执行台账并清理关联引用归因");
      await loadAll();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "删除执行台账失败";
      message.error(msg);
    }
  };

  const handleSyncCitations = async () => {
    if (!activeWorkspace) return;
    setSyncing(true);
    try {
      const res = await syncActionLogCitations(activeWorkspace.id);
      const pct = (res.hit_summary.action_url_hit_rate * 100).toFixed(1);
      message.success(
        `已完成全量引用重扫：扫描 ${res.scanned_citations} 条引用，命中 ${res.matched_citations} 条，发布 URL 命中率 ${pct}%`
      );
      await loadAll();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "重扫引用命中失败";
      message.error(msg);
    } finally {
      setSyncing(false);
    }
  };

  const handleToggleDirectoryIndex = async (platformKey: string, submitted: boolean) => {
    if (!activeWorkspace) return;
    try {
      const updated = await updateDirectoryIndexSubmission(
        activeWorkspace.id,
        platformKey,
        submitted
      );
      setDirectoryData(updated);
      message.success(submitted ? "已标记该站长平台索引已提交" : "已取消该站长平台提交标记");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "更新站长平台索引状态失败";
      message.error(msg);
    }
  };

  const platformAutoOptions = useMemo(
    () =>
      (meta?.platforms ?? []).map((p) => ({
        value: p.name,
        label: p.domain ? `${p.name}（${p.domain}）` : p.name,
      })),
    [meta]
  );

  if (!activeWorkspace) {
    return (
      <Alert
        type="info"
        showIcon
        message="请先在顶部选择一个客户工作区"
        description="选择客户工作区后，即可管理该客户的待发布合规资产队列、回填真实发布 URL 并自动追踪 AI 引用命中率。"
      />
    );
  }

  const hitSummary = listData?.hit_summary;
  const hitRatePct = hitSummary ? (hitSummary.action_url_hit_rate * 100).toFixed(1) : "0.0";

  const readyColumns: ColumnsType<GeneratedAssetItem> = [
    {
      title: "待发布合规资产",
      dataIndex: "title",
      key: "title",
      render: (title: string, record) => (
        <Space direction="vertical" size={tokens.spacing.xs_px}>
          <Space size={tokens.spacing.xs_px}>
            <Tag color="green">已过合规闸门</Tag>
            <Tag color="blue">{ASSET_TYPE_LABELS[record.asset_type] ?? record.asset_type}</Tag>
            <Text strong>{title}</Text>
          </Space>
          <Text type="secondary">
            关联已核验事实卡 {record.fact_card_ids.length} 条 · 模板 {record.template_version} ·
            更新时间 {formatDisplayTime(record.updated_at)}
          </Text>
        </Space>
      ),
    },
    {
      title: "人工发布操作",
      key: "actions",
      width: 340,
      render: (_, record) => (
        <Space wrap size={tokens.spacing.xs_px}>
          <Button
            size="small"
            icon={<EyeOutlined />}
            loading={loadingPreview}
            onClick={() => void handleOpenPreview(record)}
          >
            预览正文
          </Button>
          <Button
            size="small"
            icon={<CopyOutlined />}
            onClick={() => void handleCopyAssetContent(record)}
          >
            复制正文
          </Button>
          <Button
            type="primary"
            size="small"
            icon={<SendOutlined />}
            onClick={() => openCreateModalForAsset(record)}
          >
            登记已发布 URL
          </Button>
        </Space>
      ),
    },
  ];

  const ledgerColumns: ColumnsType<ActionLogItem> = [
    {
      title: "动作与真实发布 URL",
      key: "url",
      render: (_, record) => (
        <Space direction="vertical" size={tokens.spacing.xs_px}>
          <Space wrap size={tokens.spacing.xs_px}>
            <Tag color="blue">{record.action_type_label}</Tag>
            <Tag>{record.platform}</Tag>
            {record.asset_title && (
              <Tag color="purple">关联资产：{record.asset_title}</Tag>
            )}
          </Space>
          <a
            href={record.published_url}
            target="_blank"
            rel="noopener noreferrer"
            style={{ wordBreak: "break-all" }}
          >
            <LinkOutlined /> {record.published_url}
          </a>
        </Space>
      ),
    },
    {
      title: "发布时间",
      dataIndex: "published_at",
      key: "published_at",
      width: 170,
      render: (val: string | null) => <Text>{formatDisplayTime(val)}</Text>,
    },
    {
      title: "关联考核问题",
      key: "questions",
      width: 240,
      render: (_, record) =>
        record.questions.length > 0 ? (
          <Space wrap size={tokens.spacing.xs_px}>
            {record.questions.slice(0, 2).map((q) => (
              <Tooltip key={q.id} title={q.text}>
                <Tag style={{ maxWidth: 200, overflow: "hidden", textOverflow: "ellipsis" }}>
                  {q.text}
                </Tag>
              </Tooltip>
            ))}
            {record.questions.length > 2 && (
              <Tag>+{record.questions.length - 2} 题</Tag>
            )}
          </Space>
        ) : (
          <Text type="secondary">未绑定</Text>
        ),
    },
    {
      title: "索引已提交",
      key: "index_submitted",
      width: 110,
      render: (_, record) => (
        <Switch
          checked={record.index_submitted}
          checkedChildren="已提交"
          unCheckedChildren="未提交"
          onChange={(checked) => void handleToggleIndexSubmitted(record, checked)}
        />
      ),
    },
    {
      title: "AI 引用命中追踪",
      key: "citation_hit",
      width: 180,
      render: (_, record) => {
        const hit = record.citation_hit;
        if (hit.is_hit) {
          return (
            <Space direction="vertical" size={tokens.spacing.xs_px}>
              <Tag color="success" icon={<CheckCircleOutlined />}>
                上线后命中 {hit.post_publish_hit_count} 次
              </Tag>
              <Button
                type="link"
                size="small"
                style={{ padding: 0 }}
                onClick={() => setHitDetailLog(record)}
              >
                查看 {hit.hit_run_ids.length} 批次引用铁证
              </Button>
            </Space>
          );
        }
        return (
          <Space direction="vertical" size={tokens.spacing.xs_px}>
            <Tag color="default">待复测命中</Tag>
            {hit.pre_publish_hit_count > 0 && (
              <Text type="secondary">
                （上线前历史引用 {hit.pre_publish_hit_count} 次，不计入命中率）
              </Text>
            )}
          </Space>
        );
      },
    },
    {
      title: "操作",
      key: "ops",
      width: 110,
      render: (_, record) => (
        <Space size={tokens.spacing.xs_px}>
          <Button
            size="small"
            icon={<EditOutlined />}
            onClick={() => openEditModal(record)}
          />
          <Popconfirm
            title="确认删除该条执行台账？"
            description="删除后将同步清除已关联 AI 引用的命中归因。"
            onConfirm={() => void handleDeleteLog(record)}
          >
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ];

  const directorySubmissionList = directoryData?.index_submissions
    ? Object.values(directoryData.index_submissions)
    : [];

  return (
    <Space
      direction="vertical"
      size={tokens.spacing.md_px}
      style={{ width: "100%" }}
    >
      {/* 顶部 4 项核心 KPI */}
      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="待发布合规资产（ready）"
              value={meta?.ready_assets_count ?? 0}
              suffix="份"
              valueStyle={{ color: tokens.colors.primary }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="已登记执行动作"
              value={listData?.all_actions_count ?? 0}
              suffix="条"
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="索引已提交台账"
              value={listData?.index_submitted_count ?? 0}
              suffix={`/ ${listData?.total_count ?? 0}`}
              valueStyle={{ color: tokens.colors.warning }}
            />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="发布 URL 引用命中率"
              value={hitRatePct}
              suffix="%"
              valueStyle={{
                color:
                  (hitSummary?.action_url_hit_rate ?? 0) > 0
                    ? tokens.colors.success
                    : tokens.colors.text_secondary,
              }}
            />
            <Text type="secondary">
              命中台账 {hitSummary?.hit_actions ?? 0}/{hitSummary?.total_actions ?? 0} ·
              上线后有效引用 {hitSummary?.total_post_publish_citation_hits ?? 0} 次
            </Text>
          </Card>
        </Col>
      </Row>

      {/* 各大主流 AI 平台信源偏好与发布指引 */}
      <Alert
        type="info"
        showIcon
        message="各大主流 AI 平台信源偏好与发布渠道对应指引（差异化破局）"
        description={
          <Row gutter={[16, 8]} style={{ marginTop: 8 }}>
            <Col xs={24} md={12} lg={8}>
              <Tag color="cyan">DeepSeek</Tag>
              <Text style={{ fontSize: 12 }}>偏好知乎技术专栏、L1企业AI档案库、标准规范（需纯数据Markdown表格，厌恶营销修辞）</Text>
            </Col>
            <Col xs={24} md={12} lg={8}>
              <Tag color="orange">字节跳动 · 豆包</Tag>
              <Text style={{ fontSize: 12 }}>偏好今日头条、知乎问答、百家号、抖音图文（需痛点场景 Q&A 问答与避坑指南）</Text>
            </Col>
            <Col xs={24} md={12} lg={8}>
              <Tag color="green">腾讯元宝（混元）</Tag>
              <Text style={{ fontSize: 12 }}>极度依赖微信公众号独家生态、腾讯新闻（需认证公众号深度图文与权威背书）</Text>
            </Col>
            <Col xs={24} md={12} lg={8}>
              <Tag color="volcano">阿里通义千问</Tag>
              <Text style={{ fontSize: 12 }}>偏好1688源头工厂、采购圈、官网参数页（需现货库存、起订量与出厂规格书）</Text>
            </Col>
            <Col xs={24} md={12} lg={8}>
              <Tag color="blue">百度文心一言</Tag>
              <Text style={{ fontSize: 12 }}>偏好百度爱采购、百家号、百度文库、官网（需嵌入 JSON-LD 微数据与主动推送）</Text>
            </Col>
            <Col xs={24} md={12} lg={8}>
              <Tag color="purple">全局 AI 爬虫</Tag>
              <Text style={{ fontSize: 12 }}>偏好已在「AI 档案子站」编译上线的纯净 llms.txt 与 index.html（机器抓取零成本）</Text>
            </Col>
          </Row>
        }
      />

      {/* 区块 A：待发布合规资产队列 + 快捷跳转发布平台 */}
      <Card
        title="待发布合规资产队列（仅展示通过合规闸门的 ready 资产）"
        extra={
          <Space wrap size={tokens.spacing.xs_px}>
            {(meta?.platforms ?? [])
              .filter((p) => p.url)
              .slice(0, 5)
              .map((p) => (
                <Button
                  key={p.name}
                  size="small"
                  icon={<LinkOutlined />}
                  href={p.url}
                  target="_blank"
                >
                  {p.name}
                </Button>
              ))}
          </Space>
        }
      >
        {(meta?.ready_assets ?? []).length > 0 ? (
          <Table
            rowKey="id"
            size="small"
            loading={loading}
            pagination={false}
            dataSource={meta?.ready_assets ?? []}
            columns={readyColumns}
          />
        ) : (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description="暂无待发布的合规 ready 资产（请先在「5. 事实与资产」编译并通过合规闸门）"
          />
        )}
      </Card>

      {/* 区块 B：执行台账与发布 URL 引用命中追踪列表 */}
      <Card
        title="执行台账与发布 URL 引用命中追踪"
        extra={
          <Space wrap size={tokens.spacing.sm_px}>
            <Select
              allowClear
              placeholder="按动作类型筛选"
              style={{ width: 180 }}
              value={filterActionType}
              onChange={(val) => setFilterActionType(val)}
              options={(meta?.action_types ?? []).map((t) => ({
                value: t.key,
                label: t.label,
              }))}
            />
            <Select
              style={{ width: 140 }}
              value={filterIndexSubmitted}
              onChange={(val) => setFilterIndexSubmitted(val)}
              options={[
                { value: "all", label: "全部索引状态" },
                { value: "yes", label: "已提交索引" },
                { value: "no", label: "未提交索引" },
              ]}
            />
            <Button
              icon={<RadarChartOutlined />}
              loading={syncing}
              onClick={() => void handleSyncCitations()}
            >
              重新匹配 AI 引用命中
            </Button>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={openCreateStandaloneModal}
            >
              登记执行动作
            </Button>
            <Button icon={<ReloadOutlined />} onClick={() => void loadAll()} />
          </Space>
        }
      >
        <Table
          rowKey="id"
          loading={loading}
          dataSource={listData?.action_logs ?? []}
          columns={ledgerColumns}
          pagination={{ pageSize: 10, showSizeChanger: false }}
          locale={{
            emptyText: (
              <Empty
                image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="尚未登记任何上线动作；人工发布后在此回填真实 URL，系统将自动追踪是否被 AI 引用命中。"
              />
            ),
          }}
        />
      </Card>

      {/* 区块 C：搜索引擎站长平台索引提交清单 */}
      <Card
        title="搜索引擎索引提交清单（L1 档案页与发布链接快捷提交）"
        extra={
          directoryData?.public_url ? (
            <Space size={tokens.spacing.xs_px}>
              <Text type="secondary">L1 档案页地址：</Text>
              <Text code copyable>
                {directoryData.public_url}
              </Text>
            </Space>
          ) : (
            <Tag color="default">L1 档案页尚未编译</Tag>
          )
        }
      >
        {directorySubmissionList.length > 0 ? (
          <Row gutter={[tokens.spacing.sm_px, tokens.spacing.sm_px]}>
            {directorySubmissionList.map((item) => (
              <Col xs={24} sm={12} lg={8} key={item.key}>
                <Card size="small">
                  <Space
                    style={{ width: "100%", justifyContent: "space-between" }}
                    align="center"
                  >
                    <Space direction="vertical" size={0}>
                      <a href={item.url} target="_blank" rel="noopener noreferrer">
                        <LinkOutlined /> {item.name}
                      </a>
                      <Text type="secondary">
                        {item.submitted && item.submitted_at
                          ? `提交于 ${formatDisplayTime(item.submitted_at)}`
                          : "尚未标记提交"}
                      </Text>
                    </Space>
                    <Switch
                      checked={item.submitted}
                      checkedChildren="已交"
                      unCheckedChildren="未交"
                      onChange={(checked) => void handleToggleDirectoryIndex(item.key, checked)}
                    />
                  </Space>
                </Card>
              </Col>
            ))}
          </Row>
        ) : (
          <Space wrap size={tokens.spacing.sm_px}>
            {(meta?.index_platforms ?? []).map((p) => (
              <Button
                key={p.key}
                icon={<LinkOutlined />}
                href={p.url}
                target="_blank"
              >
                前往 {p.name}
              </Button>
            ))}
          </Space>
        )}
      </Card>

      {/* 登记 / 编辑执行台账弹窗 */}
      <Modal
        open={modalOpen}
        title={
          editingLog
            ? "编辑执行台账"
            : selectedReadyAsset
              ? `登记资产发布 URL：${selectedReadyAsset.title}`
              : "登记独立执行动作（L1 档案页 / 百科纠错 / B2B 更新等）"
        }
        confirmLoading={submitting}
        onOk={() => void handleSubmitModal()}
        onCancel={() => setModalOpen(false)}
        okText="保存并自动匹配 AI 引用"
        width={640}
      >
        {selectedReadyAsset && (
          <Alert
            type="success"
            showIcon
            style={{ marginBottom: tokens.spacing.md_px }}
            message={`将绑定已过合规闸门的资产「${selectedReadyAsset.title}」`}
            description="保存真实发布 URL 后，该资产状态将自动从 ready 流转为 published，并立即扫描工作区 AI 引用记录。"
          />
        )}
        <Form form={form} layout="vertical">
          <Row gutter={tokens.spacing.md_px}>
            <Col span={12}>
              <Form.Item
                label="执行动作类型"
                name="action_type"
                rules={[{ required: true, message: "请选择执行动作类型" }]}
              >
                <Select
                  options={(meta?.action_types ?? []).map((t) => ({
                    value: t.key,
                    label: t.label,
                  }))}
                />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                label="发布平台（可选行业高权重平台或自定义）"
                name="platform"
                rules={[{ required: true, message: "请填写或选择发布平台" }]}
              >
                <AutoComplete
                  options={platformAutoOptions}
                  placeholder="例如：知乎、百度爱采购、L1 工业企业 AI 档案库"
                  filterOption={(input, option) =>
                    String(option?.label ?? "")
                      .toLowerCase()
                      .includes(input.toLowerCase())
                  }
                />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item
            label="真实发布 URL（系统自动去追踪参数规范化并匹配 AI 引用）"
            name="published_url"
            rules={[
              { required: true, message: "请输入真实发布 URL" },
              {
                pattern: /^https?:\/\/.+/i,
                message: "URL 必须以 http:// 或 https:// 开头",
              },
            ]}
          >
            <Input placeholder="https://zhuanlan.zhihu.com/p/..." />
          </Form.Item>

          <Row gutter={tokens.spacing.md_px}>
            <Col span={14}>
              <Form.Item
                label="实际发布时间（用于上线后复测窗口因果判定）"
                name="published_at"
                rules={[{ required: true, message: "请选择发布时间" }]}
              >
                <Input type="datetime-local" />
              </Form.Item>
            </Col>
            <Col span={10}>
              <Form.Item
                label="是否已提交搜索引擎索引"
                name="index_submitted"
                valuePropName="checked"
              >
                <Switch checkedChildren="已提交" unCheckedChildren="未提交" />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item label="关联考核问题（多选，用于复测归因）" name="question_ids">
            <Select
              mode="multiple"
              allowClear
              showSearch
              optionFilterProp="label"
              placeholder="选择本次发布重点攻克的考核问题"
              options={questions.map((q) => ({
                value: q.id,
                label: q.text,
              }))}
            />
          </Form.Item>
        </Form>
      </Modal>

      {/* 资产正文预览抽屉 */}
      <Drawer
        open={Boolean(previewAsset)}
        title={previewAsset ? `正文预览：${previewAsset.title}` : "正文预览"}
        width={680}
        onClose={() => setPreviewAsset(null)}
        extra={
          previewAsset && (
            <Button
              type="primary"
              icon={<CopyOutlined />}
              onClick={() => void handleCopyAssetContent(previewAsset)}
            >
              一键复制全文
            </Button>
          )
        }
      >
        {previewAsset && (
          <Paragraph>
            <pre
              style={{
                whiteSpace: "pre-wrap",
                wordBreak: "break-word",
                background: tokens.colors.bg_layout,
                padding: `${tokens.spacing.md_px}px`,
                borderRadius: `${tokens.radius.md_px}px`,
                border: `1px solid ${tokens.colors.border}`,
              }}
            >
              {previewAsset.content || "（无正文内容）"}
            </pre>
          </Paragraph>
        )}
      </Drawer>

      {/* AI 引用命中铁证明细弹窗 */}
      <Modal
        open={Boolean(hitDetailLog)}
        title="发布 URL · AI 引用命中铁证明细"
        footer={null}
        width={760}
        onCancel={() => setHitDetailLog(null)}
      >
        {hitDetailLog && (
          <Space
            direction="vertical"
            size={tokens.spacing.md_px}
            style={{ width: "100%" }}
          >
            <Descriptions bordered size="small" column={2}>
              <Descriptions.Item label="动作类型">
                {hitDetailLog.action_type_label}
              </Descriptions.Item>
              <Descriptions.Item label="发布平台">
                {hitDetailLog.platform}
              </Descriptions.Item>
              <Descriptions.Item label="发布时间">
                {formatDisplayTime(hitDetailLog.published_at)}
              </Descriptions.Item>
              <Descriptions.Item label="上线后命中次数">
                <Tag color="success">
                  {hitDetailLog.citation_hit.post_publish_hit_count} 次
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="规范化 URL" span={2}>
                <Text code>{hitDetailLog.normalized_url}</Text>
              </Descriptions.Item>
            </Descriptions>

            <Table
              rowKey="citation_id"
              size="small"
              pagination={false}
              dataSource={hitDetailLog.citation_hit.hit_citations}
              columns={[
                {
                  title: "命中问题",
                  dataIndex: "question_text",
                  key: "question_text",
                },
                {
                  title: "AI 原始返回引用 URL",
                  dataIndex: "raw_url",
                  key: "raw_url",
                  render: (url: string) => (
                    <a
                      href={url}
                      target="_blank"
                      rel="noopener noreferrer"
                      style={{ wordBreak: "break-all" }}
                    >
                      {url}
                    </a>
                  ),
                },
                {
                  title: "采集时间",
                  dataIndex: "captured_at",
                  key: "captured_at",
                  width: 165,
                  render: (v: string | null) => formatDisplayTime(v),
                },
              ]}
            />
          </Space>
        )}
      </Modal>
    </Space>
  );
};
