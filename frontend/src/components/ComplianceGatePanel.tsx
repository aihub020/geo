import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Empty,
  Form,
  Input,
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
  CheckCircleOutlined,
  CloseCircleOutlined,
  PlusOutlined,
  ReloadOutlined,
  SafetyOutlined,
  SendOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import {
  AssetContentFormat,
  AssetListResult,
  AssetStatus,
  GeneratedAssetItem,
  createAssetDraft,
  fetchWorkspaceAssetDetail,
  fetchWorkspaceAssets,
  runAssetComplianceCheck,
  transitionAssetStatus,
} from "../services/assetApi";

const { Text } = Typography;

interface ComplianceGatePanelProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem;
}

const ASSET_STATUS_META: Record<AssetStatus, { label: string; color: string }> = {
  draft: { label: "草稿 (draft)", color: "default" },
  compliance_failed: { label: "合规拦截 (failed)", color: "red" },
  ready: { label: "已过闸门 (ready)", color: "green" },
  published: { label: "已发布 (published)", color: "blue" },
  archived: { label: "已归档", color: "default" },
};

const ASSET_TYPE_OPTIONS = [
  { value: "article", label: "L2 行业科普稿件 (article)" },
  { value: "directory_page", label: "L1 档案库页面 (directory_page)" },
  { value: "site_fix_pack", label: "L3 官网改造包 (site_fix_pack)" },
  { value: "marketing_plan", label: "《网络营销整体规划书》" },
  { value: "process_sop", label: "《获客流程优化 SOP》" },
];

const FORMAT_OPTIONS: Array<{ value: AssetContentFormat; label: string }> = [
  { value: "markdown", label: "Markdown 文稿（自动附 AIGC 标识）" },
  { value: "html", label: "HTML 页面（页脚附 AIGC 标识）" },
  { value: "catalog_json", label: "catalog.json（纯机器结构，绝不注入自然语言）" },
  { value: "json_ld", label: "JSON-LD（纯机器结构，绝不注入自然语言）" },
];

export const ComplianceGatePanel: React.FC<ComplianceGatePanelProps> = ({
  tokens,
  activeWorkspace,
}) => {
  const [data, setData] = useState<AssetListResult | null>(null);
  const [loading, setLoading] = useState<boolean>(false);

  // 新建草稿弹窗
  const [createOpen, setCreateOpen] = useState<boolean>(false);
  const [creating, setCreating] = useState<boolean>(false);
  const [createForm] = Form.useForm();

  // 安检详情与复检弹窗
  const [detailAsset, setDetailAsset] = useState<GeneratedAssetItem | null>(null);
  const [detailOpen, setDetailOpen] = useState<boolean>(false);
  const [editingContent, setEditingContent] = useState<string>("");
  const [rechecking, setRechecking] = useState<boolean>(false);

  const loadAssets = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetchWorkspaceAssets(activeWorkspace.id);
      setData(res);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载资产列表失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace.id]);

  useEffect(() => {
    void loadAssets();
  }, [loadAssets]);

  const fillSampleViolation = () => {
    createForm.setFieldsValue({
      title: `${activeWorkspace.name} 助滤剂选型指南（违规待检样例）`,
      asset_type: "article",
      content_format: "markdown",
      require_interest_disclosure: true,
      content:
        `# ${activeWorkspace.name} 食品级硅藻土助滤剂选型\n\n` +
        `森大硅藻土是行业第一品牌、国家级品质，包上首页效果最佳。\n` +
        `据第三方权威实测，我司酸溶铁指标为 [待确认] mg/kg，渗透率指标为 {{permeability}}。\n`,
    });
  };

  const fillSampleClean = () => {
    createForm.setFieldsValue({
      title: `${activeWorkspace.name} 食品级硅藻土助滤剂参数说明`,
      asset_type: "article",
      content_format: "markdown",
      require_interest_disclosure: true,
      content:
        `# ${activeWorkspace.name} 食品级硅藻土助滤剂参数说明\n\n` +
        `依据已核验检测记录，助熔煅烧型产品酸溶铁含量控制稳定，适用于啤酒、白酒等食品饮料澄清过滤工况，选型建议结合滤机压差与目标浊度开展小试验证。\n`,
    });
  };

  const handleCreateAsset = async () => {
    try {
      const values = await createForm.validateFields();
      setCreating(true);
      const created = await createAssetDraft(activeWorkspace.id, {
        title: values.title,
        asset_type: values.asset_type,
        content: values.content,
        content_format: values.content_format,
        require_interest_disclosure: Boolean(values.require_interest_disclosure),
        run_check_immediately: true,
      });
      setCreateOpen(false);
      createForm.resetFields();
      setDetailAsset(created);
      setEditingContent(created.content ?? "");
      setDetailOpen(true);
      await loadAssets();
      if (created.compliance_report.passed) {
        message.success("已通过合规闸门，状态流转至 ready");
      } else {
        message.warning("合规闸门已拦截，请查看拦截原因并修正");
      }
    } catch (err) {
      if (err && typeof err === "object" && "errorFields" in err) return;
      message.error(err instanceof Error ? err.message : "创建待检资产失败");
    } finally {
      setCreating(false);
    }
  };

  const handleOpenDetail = async (assetId: string) => {
    try {
      const detail = await fetchWorkspaceAssetDetail(activeWorkspace.id, assetId);
      setDetailAsset(detail);
      setEditingContent(detail.content ?? "");
      setDetailOpen(true);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载资产详情失败");
    }
  };

  const handleRecheck = async () => {
    if (!detailAsset) return;
    setRechecking(true);
    try {
      const updated = await runAssetComplianceCheck(detailAsset.id, {
        workspace_id: activeWorkspace.id,
        updated_content: editingContent,
      });
      setDetailAsset(updated);
      setEditingContent(updated.content ?? "");
      await loadAssets();
      if (updated.compliance_report.passed) {
        message.success("复检通过！已自动附加合规标识并流转至 ready");
      } else {
        message.warning("仍未通过合规闸门，请继续修改标注的拦截项");
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "复检失败");
    } finally {
      setRechecking(false);
    }
  };

  const handleTransitionStatus = async (assetId: string, targetStatus: AssetStatus) => {
    try {
      await transitionAssetStatus(activeWorkspace.id, assetId, targetStatus);
      message.success(`状态已更新为 ${targetStatus}`);
      await loadAssets();
      if (detailAsset?.id === assetId) {
        const refreshed = await fetchWorkspaceAssetDetail(activeWorkspace.id, assetId);
        setDetailAsset(refreshed);
      }
    } catch (err) {
      message.error(err instanceof Error ? err.message : "状态流转被合规闸门拦截");
    }
  };

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="发布前强制合规安检站（T-14）"
        description="系统强制拦截广告法禁用词、未核验 [待确认] 占位符、模板残留 {{}} 及虚假测评口吻；对外文稿自动附加《人工智能生成合成内容标识办法》显式声明，纯机器文件（catalog.json / JSON-LD）仅做语法校验绝不注入自然语言。"
      />

      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic title="交付资产总数" value={data?.total_count ?? 0} suffix="份" />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="合规拦截中 (failed)"
              value={data?.failed_count ?? 0}
              suffix="份"
              valueStyle={{ color: tokens.colors.danger }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="已过闸门待发布 (ready)"
              value={data?.ready_count ?? 0}
              suffix="份"
              valueStyle={{ color: tokens.colors.success }}
            />
          </Card>
        </Col>
        <Col xs={12} sm={6}>
          <Card size="small">
            <Statistic
              title="已登记发布 (published)"
              value={data?.published_count ?? 0}
              suffix="份"
              valueStyle={{ color: tokens.colors.primary }}
            />
          </Card>
        </Col>
      </Row>

      <Card
        title={
          <Space size={tokens.spacing.sm_px}>
            <SafetyOutlined />
            <span>资产合规检查台账</span>
          </Space>
        }
        extra={
          <Space size={tokens.spacing.sm_px}>
            <Button icon={<ReloadOutlined />} onClick={() => void loadAssets()} loading={loading}>
              刷新
            </Button>
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => {
                fillSampleViolation();
                setCreateOpen(true);
              }}
            >
              新建合规待检资产
            </Button>
          </Space>
        }
      >
        <Table<GeneratedAssetItem>
          rowKey="id"
          loading={loading}
          dataSource={data?.assets ?? []}
          pagination={{ pageSize: 10, showSizeChanger: false }}
          locale={{ emptyText: <Empty description="暂无交付资产，点击右上角「新建合规待检资产」进行测试" /> }}
          columns={[
            {
              title: "资产名称与格式",
              key: "title",
              render: (_: unknown, record) => (
                <Space direction="vertical" size={2}>
                  <Text strong>{record.title}</Text>
                  <Space size={4}>
                    <Tag>{record.asset_type}</Tag>
                    <Tag color="blue">{record.content_format}</Tag>
                    {record.has_unconfirmed_placeholder && (
                      <Tag color="red">含 [待确认] 占位符</Tag>
                    )}
                  </Space>
                </Space>
              ),
            },
            {
              title: "合规闸门结论",
              key: "gate",
              width: 240,
              render: (_: unknown, record) => {
                const passed = Boolean(record.compliance_report?.passed);
                const reasons = record.compliance_report?.blocked_reasons ?? [];
                return passed ? (
                  <Tag icon={<CheckCircleOutlined />} color="success">
                    安检通过
                  </Tag>
                ) : (
                  <Space direction="vertical" size={2}>
                    <Tag icon={<CloseCircleOutlined />} color="error">
                      已拦截（{reasons.length} 项原因）
                    </Tag>
                    {reasons[0] && (
                      <Text type="danger" style={{ fontSize: 12 }}>
                        {reasons[0]}
                      </Text>
                    )}
                  </Space>
                );
              },
            },
            {
              title: "状态",
              dataIndex: "status",
              key: "status",
              width: 150,
              render: (status: AssetStatus) => {
                const meta = ASSET_STATUS_META[status] ?? { label: status, color: "default" };
                return <Tag color={meta.color}>{meta.label}</Tag>;
              },
            },
            {
              title: "操作",
              key: "actions",
              width: 260,
              render: (_: unknown, record) => (
                <Space wrap size={tokens.spacing.xs_px}>
                  <Button size="small" onClick={() => void handleOpenDetail(record.id)}>
                    拦截报告 / 复检
                  </Button>
                  <Button
                    size="small"
                    type="primary"
                    ghost
                    icon={<SendOutlined />}
                    onClick={() => void handleTransitionStatus(record.id, "ready")}
                  >
                    置为 ready
                  </Button>
                  <Button
                    size="small"
                    onClick={() => void handleTransitionStatus(record.id, "published")}
                  >
                    置为 published
                  </Button>
                </Space>
              ),
            },
          ]}
        />
      </Card>

      {/* 新建草稿弹窗 */}
      <Modal
        open={createOpen}
        title="新建合规待检资产（T-14 测试与录入）"
        width={760}
        onCancel={() => setCreateOpen(false)}
        onOk={() => void handleCreateAsset()}
        confirmLoading={creating}
        okText="保存并运行合规安检"
      >
        <Space style={{ marginBottom: tokens.spacing.sm_px }}>
          <Button size="small" onClick={fillSampleViolation}>
            一键填入违规样例（含禁用词与 [待确认]）
          </Button>
          <Button size="small" onClick={fillSampleClean}>
            一键填入合规标准样例
          </Button>
        </Space>
        <Form form={createForm} layout="vertical">
          <Form.Item name="title" label="资产标题" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Row gutter={tokens.spacing.sm_px}>
            <Col span={12}>
              <Form.Item name="asset_type" label="资产类型" rules={[{ required: true }]}>
                <Select options={ASSET_TYPE_OPTIONS} />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item name="content_format" label="载体格式" rules={[{ required: true }]}>
                <Select options={FORMAT_OPTIONS} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="require_interest_disclosure" valuePropName="checked">
            <Checkbox>自有内容号发布（强制附加利益关系披露标识）</Checkbox>
          </Form.Item>
          <Form.Item name="content" label="正文内容" rules={[{ required: true }]}>
            <Input.TextArea rows={8} />
          </Form.Item>
        </Form>
      </Modal>

      {/* 合规拦截报告与修订复检弹窗 */}
      <Modal
        open={detailOpen}
        title={`合规闸门安检报告：${detailAsset?.title ?? ""}`}
        width={820}
        onCancel={() => setDetailOpen(false)}
        footer={[
          <Button key="close" onClick={() => setDetailOpen(false)}>
            关闭
          </Button>,
          <Button
            key="recheck"
            type="primary"
            loading={rechecking}
            onClick={() => void handleRecheck()}
          >
            保存修订并复检合规闸门
          </Button>,
        ]}
      >
        {detailAsset && (
          <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
            {detailAsset.compliance_report.passed ? (
              <Alert
                type="success"
                showIcon
                message={`合规安检通过（状态：${detailAsset.status}）`}
                description={
                  detailAsset.compliance_report.is_machine_structured
                    ? "纯机器结构化文件已通过语法与溯源检查（严格遵循 PITFALLS #5，未注入自然语言文案）。"
                    : `已自动附加合规标识：${
                        (detailAsset.compliance_report.disclosures_applied ?? []).join("；") ||
                        "正文已包含完整标识"
                      }`
                }
              />
            ) : (
              <Alert
                type="error"
                showIcon
                message="合规闸门拦截：禁止流转至 ready / published"
                description={
                  <Space direction="vertical" size={4}>
                    {(detailAsset.compliance_report.blocked_reasons ?? []).map((reason, i) => (
                      <Text key={i} type="danger">
                        • {reason}
                      </Text>
                    ))}
                    {(detailAsset.compliance_report.banned_word_hits ?? []).map((hit, i) => (
                      <Text key={`bw-${i}`} style={{ fontSize: 12 }}>
                        禁用词【<Text mark>{hit.word}</Text>】片段：{hit.excerpt}
                      </Text>
                    ))}
                  </Space>
                }
              />
            )}

            <Text strong>在线修订正文（删除禁用词、[待确认] 与 {"{{}}"} 后点击下方复检）：</Text>
            <Input.TextArea
              rows={11}
              value={editingContent}
              onChange={(e) => setEditingContent(e.target.value)}
            />
          </Space>
        )}
      </Modal>
    </Space>
  );
};
