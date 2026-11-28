import React, { useState } from "react";
import {
  Button,
  Card,
  Col,
  Descriptions,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Row,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import {
  DeleteOutlined,
  EditOutlined,
  PlusOutlined,
  SafetyCertificateOutlined,
  ThunderboltOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import {
  ConflictCheckResult,
  EntityItem,
  EntityPayload,
  EntityRole,
  IndustryPackDetail,
  WorkspaceCreatePayload,
  WorkspaceItem,
  WorkspaceTier,
  bootstrapBenchmarkEntities,
  createEntity,
  createWorkspace,
  deleteEntity,
  deleteWorkspace,
  updateEntity,
  updateWorkspace,
} from "../services/workspaceApi";

const { Text } = Typography;

const TIER_LABELS: Record<WorkspaceTier, string> = {
  audit: "体检版 (audit)",
  managed: "托管版 (managed)",
  exclusive: "排他版 (exclusive)",
};

const ROLE_LABELS: Record<EntityRole, string> = {
  self: "我方目标企业",
  competitor: "同业竞品",
};

interface OverviewWorkbenchProps {
  tokens: ThemeTokens;
  workspaces: WorkspaceItem[];
  activeWorkspace: WorkspaceItem | null;
  industryPacks: IndustryPackDetail[];
  entities: EntityItem[];
  conflictResult: ConflictCheckResult | null;
  loadingEntities: boolean;
  onSelectWorkspace: (workspaceId: string) => void;
  onRefreshWorkspaces: (preferredId?: string) => Promise<void>;
  onRefreshEntities: (workspaceId: string) => Promise<void>;
  onRefreshConflict: (workspaceId: string) => Promise<void>;
}

interface WorkspaceFormValues {
  name: string;
  custom_industry_label?: string;
  industry_pack: string;
  tier: WorkspaceTier;
  is_exclusive: boolean;
  products: string[];
  regionsText: string;
  monthly_budget_cny?: number;
  contact_name?: string;
  phone?: string;
  wechat?: string;
  email?: string;
  website?: string;
  cta_text?: string;
}

interface EntityFormValues {
  name: string;
  role: EntityRole;
  aliasesText: string;
  negativeAliasesText: string;
  domainsText: string;
}

function splitCommaOrLine(raw?: string): string[] {
  if (!raw) {
    return [];
  }
  return raw
    .split(/[,，\n]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

export const OverviewWorkbench: React.FC<OverviewWorkbenchProps> = ({
  tokens,
  workspaces,
  activeWorkspace,
  industryPacks,
  entities,
  conflictResult,
  loadingEntities,
  onSelectWorkspace,
  onRefreshWorkspaces,
  onRefreshEntities,
  onRefreshConflict,
}) => {
  const [wsModalOpen, setWsModalOpen] = useState(false);
  const [editingWorkspace, setEditingWorkspace] = useState<WorkspaceItem | null>(null);
  const [wsSubmitting, setWsSubmitting] = useState(false);
  const [wsForm] = Form.useForm<WorkspaceFormValues>();

  const [entityModalOpen, setEntityModalOpen] = useState(false);
  const [editingEntity, setEditingEntity] = useState<EntityItem | null>(null);
  const [entitySubmitting, setEntitySubmitting] = useState(false);
  const [bootstrapping, setBootstrapping] = useState(false);
  const [entityForm] = Form.useForm<EntityFormValues>();

  const selectedPackId = Form.useWatch("industry_pack", wsForm);
  const activePack =
    industryPacks.find(
      (p) => p.pack_id === (activeWorkspace?.industry_pack ?? industryPacks[0]?.pack_id)
    ) ?? null;
  const modalPack =
    industryPacks.find((p) => p.pack_id === (selectedPackId ?? industryPacks[0]?.pack_id)) ??
    activePack;

  const openCreateWorkspace = () => {
    setEditingWorkspace(null);
    const defaultPack =
      industryPacks.find((p) => p.pack_id === "general_b2b")?.pack_id ??
      industryPacks[0]?.pack_id ??
      "general_b2b";
    wsForm.setFieldsValue({
      name: "",
      custom_industry_label: "",
      industry_pack: defaultPack,
      tier: "audit",
      is_exclusive: false,
      products: [],
      regionsText: "",
      monthly_budget_cny: 300,
      contact_name: "",
      phone: "",
      wechat: "",
      email: "",
      website: "",
      cta_text: "预约免费样品寄送与选型咨询",
    });
    setWsModalOpen(true);
  };

  const openEditWorkspace = (ws: WorkspaceItem) => {
    setEditingWorkspace(ws);
    wsForm.setFieldsValue({
      name: ws.name,
      custom_industry_label: String(ws.whitelabel_config?.custom_industry_label ?? ""),
      industry_pack: ws.industry_pack,
      tier: ws.tier,
      is_exclusive: ws.is_exclusive,
      products: ws.exclusive_scope?.products ?? [],
      regionsText: (ws.exclusive_scope?.regions ?? []).join(", "),
      monthly_budget_cny: Number(ws.monthly_budget_cny),
      contact_name: ws.contact_hook?.contact_name ?? "",
      phone: ws.contact_hook?.phone ?? "",
      wechat: ws.contact_hook?.wechat ?? "",
      email: ws.contact_hook?.email ?? "",
      website: ws.contact_hook?.website ?? "",
      cta_text: ws.contact_hook?.cta_text ?? "",
    });
    setWsModalOpen(true);
  };

  const handleWorkspaceSubmit = async () => {
    try {
      const values = await wsForm.validateFields();
      setWsSubmitting(true);
      const prevWl = editingWorkspace?.whitelabel_config ?? {};
      const payload: WorkspaceCreatePayload = {
        name: values.name.trim(),
        industry_pack: values.industry_pack,
        tier: values.tier,
        is_exclusive: Boolean(values.is_exclusive),
        exclusive_scope: {
          products: values.products ?? [],
          regions: splitCommaOrLine(values.regionsText),
        },
        monthly_budget_cny: values.monthly_budget_cny,
        contact_hook: {
          contact_name: values.contact_name?.trim() ?? "",
          phone: values.phone?.trim() ?? "",
          wechat: values.wechat?.trim() ?? "",
          email: values.email?.trim() ?? "",
          website: values.website?.trim() ?? "",
          cta_text: values.cta_text?.trim() ?? "",
        },
        whitelabel_config: {
          ...prevWl,
          custom_industry_label: values.custom_industry_label?.trim() ?? "",
        },
      };

      if (editingWorkspace) {
        const updated = await updateWorkspace(editingWorkspace.id, payload);
        message.success(`已更新工作区「${updated.name}」`);
        setWsModalOpen(false);
        await onRefreshWorkspaces(updated.id);
      } else {
        const created = await createWorkspace(payload);
        message.success(`已创建工作区「${created.name}」`);
        setWsModalOpen(false);
        await onRefreshWorkspaces(created.id);
      }
    } catch (err) {
      if (err instanceof Error) {
        message.error(err.message);
      }
    } finally {
      setWsSubmitting(false);
    }
  };

  const handleDeleteWorkspace = async (ws: WorkspaceItem) => {
    try {
      await deleteWorkspace(ws.id);
      message.success(`已删除工作区「${ws.name}」`);
      await onRefreshWorkspaces();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "删除工作区失败");
    }
  };

  const openCreateEntity = () => {
    setEditingEntity(null);
    entityForm.setFieldsValue({
      name: "",
      role: "competitor",
      aliasesText: "",
      negativeAliasesText: "",
      domainsText: "",
    });
    setEntityModalOpen(true);
  };

  const openEditEntity = (entity: EntityItem) => {
    setEditingEntity(entity);
    entityForm.setFieldsValue({
      name: entity.name,
      role: entity.role,
      aliasesText: entity.aliases.join(", "),
      negativeAliasesText: entity.negative_aliases.join(", "),
      domainsText: entity.domains.join(", "),
    });
    setEntityModalOpen(true);
  };

  const handleEntitySubmit = async () => {
    if (!activeWorkspace) {
      return;
    }
    try {
      const values = await entityForm.validateFields();
      setEntitySubmitting(true);
      const payload: EntityPayload = {
        name: values.name.trim(),
        role: values.role,
        aliases: splitCommaOrLine(values.aliasesText),
        negative_aliases: splitCommaOrLine(values.negativeAliasesText),
        domains: splitCommaOrLine(values.domainsText),
        anchors: editingEntity?.anchors ?? {},
      };
      if (editingEntity) {
        await updateEntity(activeWorkspace.id, editingEntity.id, payload);
        message.success(`已更新实体「${payload.name}」`);
      } else {
        await createEntity(activeWorkspace.id, payload);
        message.success(`已新增实体「${payload.name}」`);
      }
      setEntityModalOpen(false);
      await onRefreshEntities(activeWorkspace.id);
    } catch (err) {
      if (err instanceof Error) {
        message.error(err.message);
      }
    } finally {
      setEntitySubmitting(false);
    }
  };

  const handleDeleteEntity = async (entity: EntityItem) => {
    if (!activeWorkspace) {
      return;
    }
    try {
      await deleteEntity(activeWorkspace.id, entity.id);
      message.success(`已删除实体「${entity.name}」`);
      await onRefreshEntities(activeWorkspace.id);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "删除实体失败");
    }
  };

  const handleBootstrapBenchmark = async () => {
    if (!activeWorkspace) {
      return;
    }
    setBootstrapping(true);
    try {
      const result = await bootstrapBenchmarkEntities(activeWorkspace.id);
      message.success(
        `标杆导入完成：新增 ${result.created_count} 个实体，已跳过重复 ${result.skipped_count} 个`
      );
      await onRefreshEntities(activeWorkspace.id);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导入行业标杆失败");
    } finally {
      setBootstrapping(false);
    }
  };

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={24} lg={14}>
          <Card
            title="当前客户工作区与排他配置"
            extra={
              <Space size={tokens.spacing.sm_px}>
                <Button
                  type="primary"
                  icon={<PlusOutlined />}
                  onClick={openCreateWorkspace}
                >
                  新建客户工作区
                </Button>
                {activeWorkspace && (
                  <>
                    <Button
                      icon={<EditOutlined />}
                      onClick={() => openEditWorkspace(activeWorkspace)}
                    >
                      编辑
                    </Button>
                    <Button
                      icon={<WarningOutlined />}
                      onClick={() => void onRefreshConflict(activeWorkspace.id)}
                    >
                      检测冲突
                    </Button>
                    <Popconfirm
                      title={`确认删除工作区「${activeWorkspace.name}」？`}
                      onConfirm={() => void handleDeleteWorkspace(activeWorkspace)}
                      okText="确认删除"
                      cancelText="取消"
                    >
                      <Button danger icon={<DeleteOutlined />}>
                        删除
                      </Button>
                    </Popconfirm>
                  </>
                )}
              </Space>
            }
          >
            {activeWorkspace ? (
              <Descriptions column={2} size="small" bordered>
                <Descriptions.Item label="客户名称">
                  <Text strong>{activeWorkspace.name}</Text>
                </Descriptions.Item>
                <Descriptions.Item label="绑定行业包">
                  <Tag color="blue">{activeWorkspace.industry_pack}</Tag>
                </Descriptions.Item>
                <Descriptions.Item label="服务套餐">
                  {TIER_LABELS[activeWorkspace.tier]}
                </Descriptions.Item>
                <Descriptions.Item label="月度预算上限">
                  ¥{Number(activeWorkspace.monthly_budget_cny).toFixed(2)}
                </Descriptions.Item>
                <Descriptions.Item label="排他状态" span={2}>
                  <Space wrap size={tokens.spacing.xs_px}>
                    <Tag color={activeWorkspace.is_exclusive ? "volcano" : "default"}>
                      {activeWorkspace.is_exclusive ? "已开启排他保护" : "非排他普通套餐"}
                    </Tag>
                    {conflictResult?.has_conflict ? (
                      <Tag color="error">
                        发现 {conflictResult.conflicts.length} 项同业排他冲突
                      </Tag>
                    ) : (
                      <Tag color="success">无排他冲突</Tag>
                    )}
                  </Space>
                </Descriptions.Item>
                <Descriptions.Item label="排他核心品类词" span={2}>
                  {activeWorkspace.exclusive_scope?.products?.length ? (
                    <Space wrap size={tokens.spacing.xs_px}>
                      {activeWorkspace.exclusive_scope.products.map((prod) => (
                        <Tag key={prod}>{prod}</Tag>
                      ))}
                    </Space>
                  ) : (
                    <Text type="secondary">未限定（视为覆盖全品类）</Text>
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="排他覆盖地域" span={2}>
                  {activeWorkspace.exclusive_scope?.regions?.length ? (
                    <Space wrap size={tokens.spacing.xs_px}>
                      {activeWorkspace.exclusive_scope.regions.map((region) => (
                        <Tag key={region}>{region}</Tag>
                      ))}
                    </Space>
                  ) : (
                    <Text type="secondary">未限定（视为全国范围）</Text>
                  )}
                </Descriptions.Item>
                <Descriptions.Item label="L1 联系钩子" span={2}>
                  {activeWorkspace.contact_hook?.phone ||
                  activeWorkspace.contact_hook?.wechat ||
                  activeWorkspace.contact_hook?.contact_name ? (
                    <Space wrap size={tokens.spacing.sm_px}>
                      {activeWorkspace.contact_hook.contact_name && (
                        <Text>联系人：{activeWorkspace.contact_hook.contact_name}</Text>
                      )}
                      {activeWorkspace.contact_hook.phone && (
                        <Text>电话：{activeWorkspace.contact_hook.phone}</Text>
                      )}
                      {activeWorkspace.contact_hook.wechat && (
                        <Text>微信：{activeWorkspace.contact_hook.wechat}</Text>
                      )}
                    </Space>
                  ) : (
                    <Text type="secondary">尚未填写联系钩子</Text>
                  )}
                </Descriptions.Item>
              </Descriptions>
            ) : (
              <Empty
                description="尚未创建客户工作区，请点击右上角「新建客户工作区」开始"
              />
            )}
          </Card>
        </Col>

        <Col xs={24} lg={10}>
          <Card title={`全部客户工作区（${workspaces.length} 家）`}>
            <Table<WorkspaceItem>
              size="small"
              rowKey="id"
              pagination={false}
              dataSource={workspaces}
              onRow={(record) => ({
                onClick: () => onSelectWorkspace(record.id),
                style: {
                  cursor: "pointer",
                  background:
                    record.id === activeWorkspace?.id
                      ? tokens.colors.bg_layout
                      : undefined,
                },
              })}
              columns={[
                {
                  title: "工作区名称",
                  dataIndex: "name",
                  key: "name",
                  render: (val: string, record) => (
                    <Space size={tokens.spacing.xs_px}>
                      <Text strong={record.id === activeWorkspace?.id}>{val}</Text>
                      {record.is_exclusive && <Tag color="volcano">排他</Tag>}
                    </Space>
                  ),
                },
                {
                  title: "核心品类",
                  key: "products",
                  render: (_, record) =>
                    record.exclusive_scope?.products?.slice(0, 2).join("、") || "全品类",
                },
              ]}
            />
          </Card>
        </Col>
      </Row>

      <Card
        title={
          activeWorkspace
            ? `追踪实体管理（我方与竞品）— ${activeWorkspace.name}`
            : "追踪实体管理（请先选择工作区）"
        }
        extra={
          activeWorkspace && (
            <Space size={tokens.spacing.sm_px}>
              <Button
                icon={<ThunderboltOutlined />}
                loading={bootstrapping}
                onClick={() => void handleBootstrapBenchmark()}
              >
                一键导入行业标杆（{activePack?.benchmark_enterprise?.brand_name ?? "标杆"} + 竞品）
              </Button>
              <Button
                type="primary"
                icon={<PlusOutlined />}
                onClick={openCreateEntity}
              >
                新增实体
              </Button>
            </Space>
          )
        }
      >
        {activeWorkspace ? (
          <Table<EntityItem>
            rowKey="id"
            loading={loadingEntities}
            dataSource={entities}
            pagination={false}
            columns={[
              {
                title: "实体名称",
                dataIndex: "name",
                key: "name",
                render: (val: string) => <Text strong>{val}</Text>,
              },
              {
                title: "角色",
                dataIndex: "role",
                key: "role",
                width: 130,
                render: (role: EntityRole) => (
                  <Tag color={role === "self" ? "blue" : "default"}>
                    {ROLE_LABELS[role]}
                  </Tag>
                ),
              },
              {
                title: "正向别名 / 关联主体",
                dataIndex: "aliases",
                key: "aliases",
                render: (aliases: string[]) =>
                  aliases.length ? (
                    <Space wrap size={tokens.spacing.xs_px}>
                      {aliases.map((a) => (
                        <Tag key={a} color="green">
                          {a}
                        </Tag>
                      ))}
                    </Space>
                  ) : (
                    <Text type="secondary">-</Text>
                  ),
              },
              {
                title: "负向排除别名（同名防误判）",
                dataIndex: "negative_aliases",
                key: "negative_aliases",
                render: (neg: string[]) =>
                  neg.length ? (
                    <Space wrap size={tokens.spacing.xs_px}>
                      {neg.map((item) => (
                        <Tag key={item} color="red">
                          {item}
                        </Tag>
                      ))}
                    </Space>
                  ) : (
                    <Text type="secondary">-</Text>
                  ),
              },
              {
                title: "官网域名",
                dataIndex: "domains",
                key: "domains",
                render: (domains: string[]) =>
                  domains.length ? domains.join(", ") : <Text type="secondary">-</Text>,
              },
              {
                title: "操作",
                key: "actions",
                width: 150,
                render: (_, record) => (
                  <Space size={tokens.spacing.xs_px}>
                    <Button
                      size="small"
                      icon={<EditOutlined />}
                      onClick={() => openEditEntity(record)}
                    >
                      编辑
                    </Button>
                    <Popconfirm
                      title={`确认删除实体「${record.name}」？`}
                      onConfirm={() => void handleDeleteEntity(record)}
                      okText="删除"
                      cancelText="取消"
                    >
                      <Button size="small" danger icon={<DeleteOutlined />} />
                    </Popconfirm>
                  </Space>
                ),
              },
            ]}
          />
        ) : (
          <Empty description="暂无选中工作区" />
        )}
      </Card>

      {activePack && (
        <Card
          title={
            <Space size={tokens.spacing.sm_px}>
              <SafetyCertificateOutlined />
              <span>行业包底座：{activePack.name}（v{activePack.version}）</span>
            </Space>
          }
        >
          <Descriptions column={2} size="small" bordered>
            <Descriptions.Item label="内测标杆企业">
              {activePack.benchmark_enterprise?.brand_name ?? "-"}
            </Descriptions.Item>
            <Descriptions.Item label="行业核心 CAS 锚点">
              {activePack.entity_anchors.cas_numbers
                .map((c) => `${c.code}（${c.label}）`)
                .join("；")}
            </Descriptions.Item>
            <Descriptions.Item label="种子产品词" span={2}>
              <Space wrap size={tokens.spacing.xs_px}>
                {activePack.seed_keywords.products.map((kw) => (
                  <Tag key={kw}>{kw}</Tag>
                ))}
              </Space>
            </Descriptions.Item>
            <Descriptions.Item label="核心物理参数" span={2}>
              <Space wrap size={tokens.spacing.xs_px}>
                {activePack.units.key_parameters.map((p) => (
                  <Tag key={p.name} color="geekblue">
                    {p.name}（{p.canonical_unit}，容差 ±{Math.round(p.tolerance * 100)}%）
                  </Tag>
                ))}
              </Space>
            </Descriptions.Item>
          </Descriptions>
        </Card>
      )}

      <Modal
        title={editingWorkspace ? "编辑客户工作区" : "新建客户工作区"}
        open={wsModalOpen}
        onCancel={() => setWsModalOpen(false)}
        onOk={() => void handleWorkspaceSubmit()}
        confirmLoading={wsSubmitting}
        width={680}
        destroyOnClose
      >
        <Form form={wsForm} layout="vertical">
          <Row gutter={tokens.spacing.md_px}>
            <Col span={12}>
              <Form.Item
                label="工作区 / 企业名称"
                name="name"
                rules={[{ required: true, message: "请输入客户企业名称" }]}
              >
                <Input placeholder="如：华东特种陶瓷材料厂 / 星辰包装机械" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item
                label="所属行业（自由输入任意行业）"
                name="custom_industry_label"
              >
                <Input placeholder="如：特种陶瓷 / 智能包装机械 / 工业阀门" />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item
            label="底层词典插件（默认通用工业 B2B，按需可选外挂行业词典）"
            name="industry_pack"
            rules={[{ required: true, message: "请选择词典插件" }]}
          >
            <Select
              options={industryPacks.map((p) => ({
                value: p.pack_id,
                label: `${p.name} (${p.pack_id})`,
              }))}
            />
          </Form.Item>

          <Row gutter={tokens.spacing.md_px}>
            <Col span={8}>
              <Form.Item label="服务套餐" name="tier">
                <Select
                  options={[
                    { value: "audit", label: "体检版 (audit)" },
                    { value: "managed", label: "托管版 (managed)" },
                    { value: "exclusive", label: "排他版 (exclusive)" },
                  ]}
                />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item label="月度 API 预算（元）" name="monthly_budget_cny">
                <InputNumber min={1} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item
                label="勾选排他保护"
                name="is_exclusive"
                valuePropName="checked"
              >
                <Switch checkedChildren="排他" unCheckedChildren="普通" />
              </Form.Item>
            </Col>
          </Row>

          <Form.Item
            label="主营核心产品 / 品类词（自由输入后按回车，不限行业）"
            name="products"
          >
            <Select
              mode="tags"
              tokenSeparators={[",", "，", "、"]}
              placeholder="自由输入核心产品词后按回车，如：氧化铝陶瓷滤芯、高速给袋包装机"
              options={
                modalPack?.pack_id === "general_b2b"
                  ? []
                  : (modalPack?.seed_keywords.products ?? []).map((item) => ({
                      value: item,
                      label: item,
                    }))
              }
            />
          </Form.Item>

          <Form.Item
            label="排他覆盖地域（逗号分隔，留空视为全国）"
            name="regionsText"
          >
            <Input placeholder="如：华南, 华东（留空代表全国排他）" />
          </Form.Item>

          <Row gutter={tokens.spacing.md_px}>
            <Col span={8}>
              <Form.Item label="L1 联系人" name="contact_name">
                <Input placeholder="如：张经理" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item label="联系电话" name="phone">
                <Input placeholder="如：400-xxx-xxxx" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item label="微信号" name="wechat">
                <Input placeholder="企业微信号" />
              </Form.Item>
            </Col>
          </Row>
        </Form>
      </Modal>

      <Modal
        title={editingEntity ? "编辑追踪实体" : "新增追踪实体"}
        open={entityModalOpen}
        onCancel={() => setEntityModalOpen(false)}
        onOk={() => void handleEntitySubmit()}
        confirmLoading={entitySubmitting}
        destroyOnClose
      >
        <Form form={entityForm} layout="vertical">
          <Form.Item
            label="实体全称 / 品牌名"
            name="name"
            rules={[{ required: true, message: "请输入实体名称" }]}
          >
            <Input placeholder="如：森大硅藻土" />
          </Form.Item>
          <Form.Item
            label="实体角色"
            name="role"
            rules={[{ required: true, message: "请选择角色" }]}
          >
            <Select
              options={[
                { value: "self", label: "我方目标企业" },
                { value: "competitor", label: "同业竞品" },
              ]}
            />
          </Form.Item>
          <Form.Item
            label="正向别名 / 关联主体（逗号或换行分隔）"
            name="aliasesText"
          >
            <Input.TextArea
              rows={2}
              placeholder="如：森大, 东莞市森大硅藻土材料有限公司"
            />
          </Form.Item>
          <Form.Item
            label="负向排除别名（防止同名他厂误判，逗号或换行分隔）"
            name="negativeAliasesText"
          >
            <Input.TextArea
              rows={2}
              placeholder="如：某同名贸易行"
            />
          </Form.Item>
          <Form.Item
            label="官网或核心域名（逗号分隔）"
            name="domainsText"
          >
            <Input placeholder="如：example.com" />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
};
