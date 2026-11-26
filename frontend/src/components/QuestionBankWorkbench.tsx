import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Col,
  Collapse,
  Empty,
  Form,
  Input,
  InputNumber,
  List,
  Modal,
  Popconfirm,
  Progress,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  message,
} from "antd";
import {
  ApartmentOutlined,
  CheckCircleOutlined,
  DeleteOutlined,
  ExclamationCircleOutlined,
  LockOutlined,
  MergeCellsOutlined,
  PlusOutlined,
  RadarChartOutlined,
  ReloadOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { IndustryPackDetail, WorkspaceItem } from "../services/workspaceApi";
import {
  BuyerRole,
  QuestionConfigMeta,
  QuestionIntent,
  QuestionItem,
  QuestionQuadrant,
  QuestionSetGroup,
  QuestionSetItem,
  QuestionSetValidationResult,
  QuestionSourceType,
  classifyQuadrants,
  clusterQuestions,
  createQuestion,
  deleteQuestion,
  fetchQuestionSets,
  fetchQuestions,
  freezeQuestionSet,
  mergeQuestionCluster,
  mineQuestions,
  updateQuestion,
  validateQuestionSet,
} from "../services/questionApi";

const { Text, Paragraph } = Typography;
const { TextArea } = Input;

interface QuestionBankWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
  industryPacks: IndustryPackDetail[];
  questionConfig?: QuestionConfigMeta;
}

const INTENT_LABELS: Record<QuestionIntent, string> = {
  selection: "选型对比参数",
  comparison: "工艺/产地对比",
  troubleshooting: "故障/异常排查",
  supplier: "厂家/源头推荐",
  pricing: "价格/成本咨询",
  compliance: "资质/合规检测",
};

const ROLE_LABELS: Record<BuyerRole, string> = {
  engineer: "技术/工艺工程师",
  procurement: "采购人员",
  boss: "老板/决策人",
  unknown: "未识别角色",
};

const SOURCE_LABELS: Record<QuestionSourceType, string> = {
  inquiry: "脱敏询盘抽取",
  sales_form: "销售问卷导入",
  suggest: "搜索联想词",
  qa: "问答平台线索",
  ai_followup: "AI 追问线索",
  tender: "招标技术条款",
  competitor: "竞品问答线索",
  llm_expand: "行业包模板裂变",
};

const QUADRANT_META: Record<
  QuestionQuadrant,
  { title: string; subtitle: string; strategy: string; badgeStatus: "success" | "warning" | "error" | "default" | "processing" }
> = {
  blue_ocean: {
    title: "蓝海区（优先抢占）",
    subtitle: "高需求 + 头部垄断弱 + 几乎无品牌独占",
    strategy: "优先通过 L1 企业档案页与高密度事实语料快速建立首个权威信源。",
    badgeStatus: "success",
  },
  competitor_steal: {
    title: "同行偷家区（重点反攻）",
    subtitle: "高需求 + 我方低可见度 + 竞品高频霸榜",
    strategy: "拆解竞品被 AI 引用的信源 URL，在同类 L2 平台与 L1 补齐参数对比证据。",
    badgeStatus: "warning",
  },
  red_ocean: {
    title: "红海区（长尾防御）",
    subtitle: "高需求 + 多强混战或头部权威已占满引用位",
    strategy: "避免硬刚宽泛大词，拆解具体工况、认证标准与地域长尾问题切入。",
    badgeStatus: "error",
  },
  drop: {
    title: "放弃区（暂缓投入）",
    subtitle: "低需求或缺乏商业转化意图",
    strategy: "移出核心考核题库，节省后续模型采样预算与内容生产精力。",
    badgeStatus: "default",
  },
  unclassified: {
    title: "待分级（含品牌题/未归类）",
    subtitle: "品牌词题不参与非品牌商机四象限竞争评级",
    strategy: "点击「一键商机四象限分级」自动归类全部非品牌商机题。",
    badgeStatus: "processing",
  },
};

export const QuestionBankWorkbench: React.FC<QuestionBankWorkbenchProps> = ({
  tokens,
  activeWorkspace,
  industryPacks,
  questionConfig,
}) => {
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [questionSets, setQuestionSets] = useState<QuestionSetItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);

  // 筛选状态
  const [filterIntent, setFilterIntent] = useState<QuestionIntent | undefined>(undefined);
  const [filterQuadrant, setFilterQuadrant] = useState<QuestionQuadrant | undefined>(undefined);
  const [searchKeyword, setSearchKeyword] = useState<string>("");

  // 挖掘与导入表单状态
  const [includeInquiries, setIncludeInquiries] = useState<boolean>(true);
  const [salesFormInput, setSalesFormInput] = useState<string>("");
  const [expandFromPack, setExpandFromPack] = useState<boolean>(true);
  const [selectedIntents, setSelectedIntents] = useState<QuestionIntent[]>([]);
  const [selectedProducts, setSelectedProducts] = useState<string[]>([]);
  const [selectedApps, setSelectedApps] = useState<string[]>([]);
  const [expandRegion, setExpandRegion] = useState<string>("");
  const [expandCondition, setExpandCondition] = useState<string>("");
  const [maxExpand, setMaxExpand] = useState<number>(
    questionConfig?.max_template_expand_default ?? 30
  );
  const [manualForm] = Form.useForm();

  // 聚类合并多选
  const [selectedRowKeys, setSelectedRowKeys] = useState<string[]>([]);

  // 考核题库分组与实时校验
  const [groupAssignments, setGroupAssignments] = useState<Record<string, QuestionSetGroup | "none">>({});
  const [validation, setValidation] = useState<QuestionSetValidationResult | null>(null);
  const [freezeModalOpen, setFreezeModalOpen] = useState<boolean>(false);
  const [versionTag, setVersionTag] = useState<string>("v1.0-baseline");

  const activePack = useMemo(
    () => industryPacks.find((p) => p.pack_id === activeWorkspace?.industry_pack),
    [industryPacks, activeWorkspace?.industry_pack]
  );

  const controlRatioMin = questionConfig?.control_ratio_min ?? 0.3;

  const loadAllData = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [qList, setList] = await Promise.all([
        fetchQuestions(activeWorkspace.id),
        fetchQuestionSets(activeWorkspace.id),
      ]);
      setQuestions(qList);
      setQuestionSets(setList);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载问题库失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    setSelectedRowKeys([]);
    setGroupAssignments({});
    setValidation(null);
    if (activeWorkspace) {
      void loadAllData();
    } else {
      setQuestions([]);
      setQuestionSets([]);
    }
  }, [activeWorkspace, loadAllData]);

  // 实时委托后端纯函数校验题库分组（确保唯一计算源原则）
  const assignedItemsPayload = useMemo(() => {
    return Object.entries(groupAssignments)
      .filter(([, grp]) => grp !== "none")
      .map(([question_id, grp]) => ({
        question_id,
        group: grp as QuestionSetGroup,
      }));
  }, [groupAssignments]);

  useEffect(() => {
    if (!activeWorkspace) return;
    if (assignedItemsPayload.length === 0) {
      setValidation(null);
      return;
    }
    let cancelled = false;
    void validateQuestionSet(activeWorkspace.id, assignedItemsPayload)
      .then((res) => {
        if (!cancelled) setValidation(res);
      })
      .catch(() => {
        if (!cancelled) setValidation(null);
      });
    return () => {
      cancelled = true;
    };
  }, [activeWorkspace, assignedItemsPayload]);

  const filteredQuestions = useMemo(() => {
    return questions.filter((q) => {
      if (filterIntent && q.intent !== filterIntent) return false;
      if (filterQuadrant && q.quadrant !== filterQuadrant) return false;
      if (searchKeyword.trim() && !q.text.toLowerCase().includes(searchKeyword.trim().toLowerCase())) {
        return false;
      }
      return true;
    });
  }, [questions, filterIntent, filterQuadrant, searchKeyword]);

  const clusterColorMap = useMemo(() => {
    const palette = [
      tokens.colors.primary,
      tokens.colors.success,
      tokens.colors.warning,
      tokens.colors.primary_hover,
    ];
    const map = new Map<string, { index: number; color: string }>();
    let seq = 1;
    questions.forEach((q) => {
      if (q.cluster_id && !map.has(q.cluster_id)) {
        map.set(q.cluster_id, {
          index: seq,
          color: palette[(seq - 1) % palette.length],
        });
        seq += 1;
      }
    });
    return map;
  }, [questions, tokens]);

  const quadrantStats = useMemo(() => {
    const counts: Record<QuestionQuadrant, QuestionItem[]> = {
      blue_ocean: [],
      competitor_steal: [],
      red_ocean: [],
      drop: [],
      unclassified: [],
    };
    questions.forEach((q) => {
      counts[q.quadrant].push(q);
    });
    return counts;
  }, [questions]);

  if (!activeWorkspace) {
    return (
      <Card>
        <Empty description="请先在顶部或总览页选择或创建一个客户工作区（如「森大硅藻土」）" />
      </Card>
    );
  }

  const handleMineQuestions = async () => {
    const salesLines = salesFormInput
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    if (!includeInquiries && salesLines.length === 0 && !expandFromPack) {
      message.warning("请至少勾选一种挖掘来源或输入销售常见提问");
      return;
    }
    setSubmitting(true);
    try {
      const res = await mineQuestions(activeWorkspace.id, {
        include_inquiries: includeInquiries,
        sales_form_texts: salesLines,
        expand_from_pack: expandFromPack,
        intents: selectedIntents.length > 0 ? selectedIntents : undefined,
        products: selectedProducts.length > 0 ? selectedProducts : undefined,
        applications: selectedApps.length > 0 ? selectedApps : undefined,
        region: expandRegion.trim() || undefined,
        condition: expandCondition.trim() || undefined,
        max_expand: maxExpand,
      });
      const maskedCount = Object.values(res.masking_stats || {}).reduce((acc, v) => acc + v, 0);
      message.success(
        `挖掘完成：新增 ${res.created_count} 题，去重跳过 ${res.skipped_duplicate_count} 题` +
          (maskedCount > 0 ? `（已自动脱敏 ${maskedCount} 处敏感信息）` : "")
      );
      setSalesFormInput("");
      await loadAllData();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "问题挖掘失败");
    } finally {
      setSubmitting(false);
    }
  };

  const handleCreateManual = async (values: {
    text: string;
    intent?: QuestionIntent;
    buyer_role?: BuyerRole;
    region?: string;
    condition?: string;
  }) => {
    setSubmitting(true);
    try {
      await createQuestion(activeWorkspace.id, values);
      message.success("已新增问题并完成品牌词与意图自动标注");
      manualForm.resetFields();
      await loadAllData();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "新增问题失败");
    } finally {
      setSubmitting(false);
    }
  };

  const handleClusterAll = async () => {
    setSubmitting(true);
    try {
      const res = await clusterQuestions(activeWorkspace.id);
      message.success(
        `同义聚类完成：共 ${res.cluster_count} 个问题簇，归并 ${res.clustered_questions} 道相似题`
      );
      await loadAllData();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "同义聚类失败");
    } finally {
      setSubmitting(false);
    }
  };

  const handleMergeSelected = async () => {
    if (selectedRowKeys.length < 2) {
      message.warning("请至少勾选 2 道同义问题再合并");
      return;
    }
    setSubmitting(true);
    try {
      const res = await mergeQuestionCluster(activeWorkspace.id, selectedRowKeys);
      message.success(`已将 ${res.merged_count} 道题目合并至同一个同义簇`);
      setSelectedRowKeys([]);
      await loadAllData();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "合并问题簇失败");
    } finally {
      setSubmitting(false);
    }
  };

  const handleClassifyQuadrants = async () => {
    setSubmitting(true);
    try {
      const res = await classifyQuadrants(activeWorkspace.id);
      message.success(`已完成 ${res.classified_non_branded} 道非品牌商机题的四象限分级`);
      await loadAllData();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "四象限分级失败");
    } finally {
      setSubmitting(false);
    }
  };

  const handleQuickQuadrantChange = async (questionId: string, quadrant: QuestionQuadrant) => {
    try {
      await updateQuestion(activeWorkspace.id, questionId, { quadrant });
      setQuestions((prev) => prev.map((q) => (q.id === questionId ? { ...q, quadrant } : q)));
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新象限失败");
    }
  };

  const handleQuickIntentChange = async (questionId: string, intent: QuestionIntent) => {
    try {
      await updateQuestion(activeWorkspace.id, questionId, { intent });
      setQuestions((prev) => prev.map((q) => (q.id === questionId ? { ...q, intent } : q)));
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新意图失败");
    }
  };

  const handleDeleteQuestion = async (questionId: string) => {
    try {
      await deleteQuestion(activeWorkspace.id, questionId);
      message.success("已删除问题");
      setGroupAssignments((prev) => {
        const next = { ...prev };
        delete next[questionId];
        return next;
      });
      await loadAllData();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "删除失败");
    }
  };

  const handleAutoRecommendSet = () => {
    const candidates = questions.filter((q) => !q.is_branded && q.quadrant !== "drop");
    if (candidates.length < 2) {
      message.warning("可用的非品牌高价值商机题不足 2 题，请先挖掘或取消放弃区过滤");
      return;
    }
    const ordered = [...candidates].sort((a, b) => {
      const rank = { blue_ocean: 0, competitor_steal: 1, red_ocean: 2, unclassified: 3, drop: 4 };
      return rank[a.quadrant] - rank[b.quadrant];
    });
    const controlCount = Math.max(1, Math.ceil(ordered.length * (controlRatioMin / (1 + controlRatioMin))));
    const treatmentCount = ordered.length - controlCount;
    const nextMap: Record<string, QuestionSetGroup | "none"> = {};
    ordered.forEach((q, idx) => {
      nextMap[q.id] = idx < treatmentCount ? "treatment" : "control";
    });
    setGroupAssignments(nextMap);
    message.info(`已自动分配：实验组 ${treatmentCount} 题、对照组 ${controlCount} 题，请核对后冻结`);
  };

  const handleConfirmFreeze = async () => {
    if (!versionTag.trim()) {
      message.warning("请填写题库版本号（例如 v1.0-baseline）");
      return;
    }
    setSubmitting(true);
    try {
      const frozen = await freezeQuestionSet(
        activeWorkspace.id,
        versionTag.trim(),
        assignedItemsPayload
      );
      message.success(`考核题库「${frozen.version_tag}」已永久冻结，共 ${frozen.items_snapshot.length} 题`);
      setFreezeModalOpen(false);
      setGroupAssignments({});
      setValidation(null);
      await loadAllData();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "冻结题库失败");
    } finally {
      setSubmitting(false);
    }
  };

  const controlPercent = validation
    ? Math.min(100, Math.round((validation.control_ratio / controlRatioMin) * 100))
    : 0;

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      {/* 顶部概览KPI条 */}
      <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic title="当前题库总量" value={questions.length} suffix="题" />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="蓝海 + 同行偷家高潜题"
              value={quadrantStats.blue_ocean.length + quadrantStats.competitor_steal.length}
              valueStyle={{ color: tokens.colors.success }}
              suffix="题"
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="品牌词题（禁入考核组）"
              value={questions.filter((q) => q.is_branded).length}
              valueStyle={{ color: tokens.colors.warning }}
              suffix="题"
            />
          </Card>
        </Col>
        <Col xs={12} md={6}>
          <Card size="small">
            <Statistic
              title="已冻结不可变题库版本"
              value={questionSets.length}
              valueStyle={{ color: tokens.colors.primary }}
              suffix="个"
            />
          </Card>
        </Col>
      </Row>

      <Tabs
        defaultActiveKey="mine"
        items={[
          {
            key: "mine",
            label: "1. 问题挖掘与多源导入",
            children: (
              <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                <Col xs={24} lg={14}>
                  <Card
                    title="多源问题挖掘与行业包裂变向导（零付费离线生成）"
                    extra={
                      <Button
                        type="primary"
                        icon={<ThunderboltOutlined />}
                        loading={submitting}
                        onClick={() => void handleMineQuestions()}
                      >
                        执行挖掘与入库
                      </Button>
                    }
                  >
                    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
                      <Checkbox
                        checked={includeInquiries}
                        onChange={(e) => setIncludeInquiries(e.target.checked)}
                      >
                        <Text strong>来源一：从已导入的脱敏询盘中抽取真实提问</Text>
                        <Text type="secondary">（最高优先级，贴近采购真实语言）</Text>
                      </Checkbox>

                      <div>
                        <Text strong>来源二：粘贴销售 / 技术团队「客户最常问的 20 个问题」</Text>
                        <Paragraph type="secondary" style={{ marginBottom: tokens.spacing.xs_px }}>
                          每行一题，提交后将自动通过 PII 脱敏引擎屏蔽手机号、邮箱、人名与客户公司名。
                        </Paragraph>
                        <TextArea
                          rows={4}
                          value={salesFormInput}
                          onChange={(e) => setSalesFormInput(e.target.value)}
                          placeholder={
                            "示例：\n啤酒过滤用助熔煅烧硅藻土渗透率选多少合适？\n森大硅藻土食品级检测报告有吗？"
                          }
                        />
                      </div>

                      <div
                        style={{
                          padding: tokens.spacing.md_px,
                          background: tokens.colors.bg_layout,
                          borderRadius: tokens.radius.md_px,
                          border: `1px solid ${tokens.colors.border}`,
                        }}
                      >
                        <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
                          <Checkbox
                            checked={expandFromPack}
                            onChange={(e) => setExpandFromPack(e.target.checked)}
                          >
                            <Text strong>
                              来源三：基于行业包「{activePack?.name ?? activeWorkspace.industry_pack}」模板裂变
                            </Text>
                          </Checkbox>
                          {expandFromPack && (
                            <Row gutter={[tokens.spacing.sm_px, tokens.spacing.sm_px]}>
                              <Col xs={24} sm={12}>
                                <Text type="secondary">限定意图（不选则覆盖全 6 类）</Text>
                                <Select
                                  mode="multiple"
                                  allowClear
                                  style={{ width: "100%" }}
                                  placeholder="全部意图"
                                  value={selectedIntents}
                                  onChange={setSelectedIntents}
                                  options={Object.entries(INTENT_LABELS).map(([k, v]) => ({
                                    value: k,
                                    label: v,
                                  }))}
                                />
                              </Col>
                              <Col xs={24} sm={12}>
                                <Text type="secondary">限定核心产品词</Text>
                                <Select
                                  mode="multiple"
                                  allowClear
                                  style={{ width: "100%" }}
                                  placeholder="默认遍历行业包产品词"
                                  value={selectedProducts}
                                  onChange={setSelectedProducts}
                                  options={(activePack?.seed_keywords.products ?? []).map((p) => ({
                                    value: p,
                                    label: p,
                                  }))}
                                />
                              </Col>
                              <Col xs={24} sm={12}>
                                <Text type="secondary">限定下游应用场景</Text>
                                <Select
                                  mode="multiple"
                                  allowClear
                                  style={{ width: "100%" }}
                                  placeholder="默认遍历行业包应用场景"
                                  value={selectedApps}
                                  onChange={setSelectedApps}
                                  options={(activePack?.seed_keywords.applications ?? []).map((a) => ({
                                    value: a,
                                    label: a,
                                  }))}
                                />
                              </Col>
                              <Col xs={12} sm={6}>
                                <Text type="secondary">指定地域</Text>
                                <Input
                                  placeholder="如：华南"
                                  value={expandRegion}
                                  onChange={(e) => setExpandRegion(e.target.value)}
                                />
                              </Col>
                              <Col xs={12} sm={6}>
                                <Text type="secondary">单次裂变上限</Text>
                                <InputNumber
                                  min={1}
                                  max={200}
                                  style={{ width: "100%" }}
                                  value={maxExpand}
                                  onChange={(val) => setMaxExpand(val ?? 30)}
                                />
                              </Col>
                              <Col xs={24}>
                                <Text type="secondary">指定工况关键词（可选）</Text>
                                <Input
                                  placeholder="如：高温强酸过滤 / 医药抗生素发酵液澄清"
                                  value={expandCondition}
                                  onChange={(e) => setExpandCondition(e.target.value)}
                                />
                              </Col>
                            </Row>
                          )}
                        </Space>
                      </div>
                    </Space>
                  </Card>
                </Col>

                <Col xs={24} lg={10}>
                  <Card title="手工单条补充（自动标品牌词与意图）">
                    <Form form={manualForm} layout="vertical" onFinish={(v) => void handleCreateManual(v)}>
                      <Form.Item
                        name="text"
                        label="客户提问正文"
                        rules={[{ required: true, message: "请输入至少 5 个字符的问题正文" }]}
                      >
                        <TextArea rows={3} placeholder="输入采购商或工程师常问的问题..." />
                      </Form.Item>
                      <Row gutter={tokens.spacing.sm_px}>
                        <Col span={12}>
                          <Form.Item name="intent" label="提问意图（留空自动识别）">
                            <Select
                              allowClear
                              placeholder="自动识别"
                              options={Object.entries(INTENT_LABELS).map(([k, v]) => ({
                                value: k,
                                label: v,
                              }))}
                            />
                          </Form.Item>
                        </Col>
                        <Col span={12}>
                          <Form.Item name="buyer_role" label="采购角色（留空自动识别）">
                            <Select
                              allowClear
                              placeholder="自动识别"
                              options={Object.entries(ROLE_LABELS).map(([k, v]) => ({
                                value: k,
                                label: v,
                              }))}
                            />
                          </Form.Item>
                        </Col>
                      </Row>
                      <Row gutter={tokens.spacing.sm_px}>
                        <Col span={12}>
                          <Form.Item name="region" label="地域（可选）">
                            <Input placeholder="如：东莞 / 吉林临江" />
                          </Form.Item>
                        </Col>
                        <Col span={12}>
                          <Form.Item name="condition" label="工况（可选）">
                            <Input placeholder="如：啤酒过滤" />
                          </Form.Item>
                        </Col>
                      </Row>
                      <Button type="primary" htmlType="submit" icon={<PlusOutlined />} loading={submitting}>
                        添加到问题库
                      </Button>
                    </Form>
                  </Card>
                </Col>
              </Row>
            ),
          },
          {
            key: "cluster",
            label: `2. 同义聚类与问题清洗 (${questions.length})`,
            children: (
              <Card
                title="问题库总表与同义归簇"
                extra={
                  <Space wrap>
                    <Input.Search
                      allowClear
                      placeholder="搜索题干关键字"
                      style={{ width: 200 }}
                      value={searchKeyword}
                      onChange={(e) => setSearchKeyword(e.target.value)}
                    />
                    <Select
                      allowClear
                      placeholder="按意图筛选"
                      style={{ width: 150 }}
                      value={filterIntent}
                      onChange={setFilterIntent}
                      options={Object.entries(INTENT_LABELS).map(([k, v]) => ({
                        value: k,
                        label: v,
                      }))}
                    />
                    <Select
                      allowClear
                      placeholder="按象限筛选"
                      style={{ width: 160 }}
                      value={filterQuadrant}
                      onChange={setFilterQuadrant}
                      options={Object.entries(QUADRANT_META).map(([k, v]) => ({
                        value: k,
                        label: v.title,
                      }))}
                    />
                    <Button
                      icon={<ApartmentOutlined />}
                      loading={submitting}
                      onClick={() => void handleClusterAll()}
                    >
                      一键同义聚类
                    </Button>
                    <Button
                      icon={<MergeCellsOutlined />}
                      disabled={selectedRowKeys.length < 2}
                      loading={submitting}
                      onClick={() => void handleMergeSelected()}
                    >
                      合并所选簇 ({selectedRowKeys.length})
                    </Button>
                    <Button icon={<ReloadOutlined />} onClick={() => void loadAllData()}>
                      刷新
                    </Button>
                  </Space>
                }
              >
                <Table<QuestionItem>
                  rowKey="id"
                  size="small"
                  loading={loading}
                  dataSource={filteredQuestions}
                  rowSelection={{
                    selectedRowKeys,
                    onChange: (keys) => setSelectedRowKeys(keys.map(String)),
                  }}
                  pagination={{ pageSize: 12 }}
                  columns={[
                    {
                      title: "问题正文与属性标注",
                      dataIndex: "text",
                      render: (val: string, record) => {
                        const cInfo = record.cluster_id ? clusterColorMap.get(record.cluster_id) : null;
                        return (
                          <Space direction="vertical" size={tokens.spacing.xs_px}>
                            <Text strong>{val}</Text>
                            <Space size={tokens.spacing.xs_px} wrap>
                              <Tag>{SOURCE_LABELS[record.source_type]}</Tag>
                              {record.is_branded ? (
                                <Tag color="red">含品牌词（禁入考核组）</Tag>
                              ) : (
                                <Tag color="green">非品牌商机题</Tag>
                              )}
                              {cInfo && <Tag color={cInfo.color}>同义簇 #{cInfo.index}</Tag>}
                              {record.condition && <Tag color="cyan">工况：{record.condition}</Tag>}
                              {record.region && <Tag color="geekblue">地域：{record.region}</Tag>}
                            </Space>
                          </Space>
                        );
                      },
                    },
                    {
                      title: "意图（可微调）",
                      dataIndex: "intent",
                      width: 155,
                      render: (val: QuestionIntent, record) => (
                        <Select
                          size="small"
                          style={{ width: "100%" }}
                          value={val}
                          onChange={(nextVal) => void handleQuickIntentChange(record.id, nextVal)}
                          options={Object.entries(INTENT_LABELS).map(([k, label]) => ({
                            value: k,
                            label,
                          }))}
                        />
                      ),
                    },
                    {
                      title: "采购角色",
                      dataIndex: "buyer_role",
                      width: 130,
                      render: (val: BuyerRole) => <Text type="secondary">{ROLE_LABELS[val]}</Text>,
                    },
                    {
                      title: "商机四象限",
                      dataIndex: "quadrant",
                      width: 170,
                      render: (val: QuestionQuadrant, record) => (
                        <Select
                          size="small"
                          style={{ width: "100%" }}
                          value={val}
                          disabled={record.is_branded}
                          onChange={(nextVal) => void handleQuickQuadrantChange(record.id, nextVal)}
                          options={Object.entries(QUADRANT_META).map(([k, meta]) => ({
                            value: k,
                            label: meta.title,
                          }))}
                        />
                      ),
                    },
                    {
                      title: "操作",
                      width: 72,
                      render: (_: unknown, record) => (
                        <Popconfirm
                          title="确认删除该问题？"
                          onConfirm={() => void handleDeleteQuestion(record.id)}
                        >
                          <Button type="text" danger size="small" icon={<DeleteOutlined />} />
                        </Popconfirm>
                      ),
                    },
                  ]}
                />
              </Card>
            ),
          },
          {
            key: "quadrant",
            label: "3. 商机四象限矩阵",
            children: (
              <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
                <Card
                  size="small"
                  title="商机四象限作战矩阵（含 OQ-02 多强混战红海防误判规则）"
                  extra={
                    <Button
                      type="primary"
                      icon={<RadarChartOutlined />}
                      loading={submitting}
                      onClick={() => void handleClassifyQuadrants()}
                    >
                      一键自动四象限分级
                    </Button>
                  }
                >
                  <Text type="secondary">
                    当前阈值：需求分 ≥ {questionConfig?.quadrant_thresholds.demand_mid ?? 0.5}、
                    集中度 HHI &lt; {questionConfig?.quadrant_thresholds.hhi_mid ?? 0.25} 且平均每条回答提及品牌数 &lt;{" "}
                    {questionConfig?.quadrant_thresholds.avg_brands_blue_ocean_max ?? 1.5} 个才判为「真蓝海」。
                  </Text>
                </Card>

                <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                  {(["blue_ocean", "competitor_steal", "red_ocean", "drop"] as QuestionQuadrant[]).map(
                    (qKey) => {
                      const meta = QUADRANT_META[qKey];
                      const items = quadrantStats[qKey];
                      return (
                        <Col xs={24} md={12} key={qKey}>
                          <Card
                            title={
                              <Space>
                                <Badge status={meta.badgeStatus} />
                                <Text strong>{meta.title}</Text>
                                <Tag>{items.length} 题</Tag>
                              </Space>
                            }
                            style={{ height: "100%" }}
                          >
                            <Paragraph type="secondary" style={{ marginBottom: tokens.spacing.xs_px }}>
                              判定特征：{meta.subtitle}
                            </Paragraph>
                            <Alert
                              type={
                                qKey === "blue_ocean"
                                  ? "success"
                                  : qKey === "competitor_steal"
                                    ? "warning"
                                    : qKey === "red_ocean"
                                      ? "error"
                                      : "info"
                              }
                              message={meta.strategy}
                              style={{ marginBottom: tokens.spacing.sm_px }}
                            />
                            <List
                              size="small"
                              dataSource={items.slice(0, 8)}
                              locale={{ emptyText: "暂无该象限题目（可点击上方一键分级）" }}
                              renderItem={(item) => (
                                <List.Item>
                                  <Space style={{ width: "100%", justifyContent: "space-between" }}>
                                    <Text ellipsis style={{ maxWidth: 320 }}>
                                      {item.text}
                                    </Text>
                                    <Tag>{INTENT_LABELS[item.intent]}</Tag>
                                  </Space>
                                </List.Item>
                              )}
                            />
                            {items.length > 8 && (
                              <Text type="secondary">仅预览前 8 题，共 {items.length} 题</Text>
                            )}
                          </Card>
                        </Col>
                      );
                    }
                  )}
                </Row>
              </Space>
            ),
          },
          {
            key: "freeze",
            label: `4. 考核题库冻结 (${questionSets.length})`,
            children: (
              <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
                <Card
                  title="考核题库设计校验与冻结台"
                  extra={
                    <Space>
                      <Button onClick={handleAutoRecommendSet}>智能预分配（高潜入实验组）</Button>
                      <Button
                        type="primary"
                        danger
                        icon={<LockOutlined />}
                        disabled={!validation?.is_valid || assignedItemsPayload.length === 0}
                        onClick={() => setFreezeModalOpen(true)}
                      >
                        冻结考核题库
                      </Button>
                    </Space>
                  }
                >
                  <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
                    <Row gutter={[tokens.spacing.md_px, tokens.spacing.sm_px]} align="middle">
                      <Col xs={24} md={8}>
                        <Text strong>
                          对照组比例校验（要求 ≥ {Math.round(controlRatioMin * 100)}%）：
                        </Text>
                        <Progress
                          percent={controlPercent}
                          status={validation?.is_valid ? "success" : "exception"}
                          format={() =>
                            validation
                              ? `${validation.control_count} / ${validation.required_control_min} 题 (${Math.round(
                                  validation.control_ratio * 100
                                )}%)`
                              : "未勾选"
                          }
                        />
                      </Col>
                      <Col xs={24} md={16}>
                        <Space size={tokens.spacing.lg_px} wrap>
                          <Text>实验组：{validation?.treatment_count ?? 0} 题</Text>
                          <Text>对照组：{validation?.control_count ?? 0} 题</Text>
                          <Text>探索组：{validation?.explore_count ?? 0} 题</Text>
                        </Space>
                      </Col>
                    </Row>

                    {validation && !validation.is_valid && (
                      <Alert
                        type="error"
                        showIcon
                        message="尚未达到冻结红线要求"
                        description={validation.errors.join("；")}
                      />
                    )}
                    {validation && validation.is_valid && validation.warnings.length > 0 && (
                      <Alert
                        type="warning"
                        showIcon
                        message="意图分布提示"
                        description={validation.warnings.join("；")}
                      />
                    )}
                    {validation && validation.is_valid && validation.warnings.length === 0 && (
                      <Alert
                        type="success"
                        showIcon
                        icon={<CheckCircleOutlined />}
                        message="实验组与对照组比例及意图分布校验全部通过，可立即冻结"
                      />
                    )}

                    <Table<QuestionItem>
                      rowKey="id"
                      size="small"
                      dataSource={questions}
                      pagination={{ pageSize: 10 }}
                      columns={[
                        {
                          title: "考核分组选择",
                          width: 220,
                          render: (_: unknown, record) => (
                            <Select<QuestionSetGroup | "none">
                              size="small"
                              style={{ width: "100%" }}
                              value={groupAssignments[record.id] ?? "none"}
                              onChange={(val) =>
                                setGroupAssignments((prev) => ({ ...prev, [record.id]: val }))
                              }
                              options={[
                                { value: "none", label: "不入选本轮考核" },
                                {
                                  value: "treatment",
                                  label: "实验组（重点优化）",
                                  disabled: record.is_branded,
                                },
                                {
                                  value: "control",
                                  label: "对照组（不优化对标）",
                                  disabled: record.is_branded,
                                },
                                { value: "explore", label: "探索组（自由观测）" },
                              ]}
                            />
                          ),
                        },
                        {
                          title: "题目正文",
                          dataIndex: "text",
                          render: (val: string, record) => (
                            <Space size={tokens.spacing.xs_px}>
                              <Text>{val}</Text>
                              {record.is_branded && <Tag color="red">品牌词（仅限探索组/不入选）</Tag>}
                            </Space>
                          ),
                        },
                        {
                          title: "意图",
                          dataIndex: "intent",
                          width: 130,
                          render: (val: QuestionIntent) => <Tag>{INTENT_LABELS[val]}</Tag>,
                        },
                        {
                          title: "四象限",
                          dataIndex: "quadrant",
                          width: 160,
                          render: (val: QuestionQuadrant) => <Tag>{QUADRANT_META[val].title}</Tag>,
                        },
                      ]}
                    />
                  </Space>
                </Card>

                <Card title="已冻结不可变题库版本（只读存证）">
                  {questionSets.length === 0 ? (
                    <Empty description="尚未冻结任何考核题库版本" />
                  ) : (
                    <Collapse
                      items={questionSets.map((qs) => ({
                        key: qs.id,
                        label: (
                          <Space>
                            <LockOutlined style={{ color: tokens.colors.primary }} />
                            <Text strong>{qs.version_tag}</Text>
                            <Tag color="blue">已冻结不可改</Tag>
                            <Text type="secondary">
                              共 {qs.items_snapshot.length} 题 · 冻结于{" "}
                              {qs.frozen_at ? new Date(qs.frozen_at).toLocaleString() : "-"}
                            </Text>
                          </Space>
                        ),
                        children: (
                          <List
                            size="small"
                            dataSource={qs.items_snapshot}
                            renderItem={(snap) => (
                              <List.Item>
                                <Space>
                                  <Tag
                                    color={
                                      snap.group === "treatment"
                                        ? "blue"
                                        : snap.group === "control"
                                          ? "purple"
                                          : "default"
                                    }
                                  >
                                    {snap.group === "treatment"
                                      ? "实验组"
                                      : snap.group === "control"
                                        ? "对照组"
                                        : "探索组"}
                                  </Tag>
                                  <Text>{snap.text}</Text>
                                  <Tag>{INTENT_LABELS[snap.intent]}</Tag>
                                </Space>
                              </List.Item>
                            )}
                          />
                        ),
                      }))}
                    />
                  )}
                </Card>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        title={
          <Space>
            <ExclamationCircleOutlined style={{ color: tokens.colors.warning }} />
            <span>二次确认：冻结不可变考核题库</span>
          </Space>
        }
        open={freezeModalOpen}
        onCancel={() => setFreezeModalOpen(false)}
        onOk={() => void handleConfirmFreeze()}
        confirmLoading={submitting}
        okText="确认永久冻结"
        okButtonProps={{ danger: true }}
      >
        <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
          <Alert
            type="warning"
            showIcon
            message="题库一旦冻结，系统底层将永久锁定，严禁任何修改或删除！"
            description="用于保障基线实测与后期复测（DiD 双重差分）在同一套标准题库上公平对比。若后续需换题，只能新建下一版本题库。"
          />
          <div>
            <Text strong>题库版本标签（例如 v1.0-baseline）：</Text>
            <Input
              style={{ marginTop: tokens.spacing.xs_px }}
              value={versionTag}
              onChange={(e) => setVersionTag(e.target.value)}
              maxLength={32}
            />
          </div>
          {validation && (
            <Text type="secondary">
              本次共锁定 {validation.total_count} 题（实验组 {validation.treatment_count} 题、对照组{" "}
              {validation.control_count} 题、探索组 {validation.explore_count} 题）。
            </Text>
          )}
        </Space>
      </Modal>
    </Space>
  );
};
