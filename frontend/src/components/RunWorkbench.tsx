import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Badge,
  Button,
  Card,
  Checkbox,
  Col,
  Descriptions,
  Drawer,
  Empty,
  InputNumber,
  List,
  Modal,
  Progress,
  Radio,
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
  CalculatorOutlined,
  CheckCircleOutlined,
  ExclamationCircleOutlined,
  EyeOutlined,
  PlayCircleOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  SecurityScanOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { WorkspaceItem } from "../services/workspaceApi";
import { QuestionSetItem, fetchQuestionSets } from "../services/questionApi";
import { judgeRun } from "../services/judgeApi";
import {
  BudgetSummary,
  ChannelSummaryItem,
  ExecutionMode,
  MonitoringRunItem,
  RunDetailResult,
  RunEstimateResult,
  RunType,
  createAndExecuteRun,
  estimateRun,
  fetchBudgetSummary,
  fetchChannels,
  fetchRunDetail,
  fetchRuns,
} from "../services/runApi";

const { Text, Paragraph } = Typography;

interface RunWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
}

const RUN_TYPE_LABELS: Record<RunType, string> = {
  baseline: "优化前摸底（基线）",
  retest: "优化后复测（对比）",
  explore: "蓝海探索采样",
  calibration: "C 端校准",
};

const STATUS_META: Record<
  string,
  { label: string; color: string; badge: "success" | "error" | "warning" | "processing" | "default" }
> = {
  completed: { label: "已完成（健康）", color: "green", badge: "success" },
  suspected_outage: { label: "疑似通道故障（不入报表）", color: "orange", badge: "warning" },
  budget_rejected: { label: "预算超限已拦截", color: "red", badge: "error" },
  running: { label: "采集中", color: "blue", badge: "processing" },
  failed: { label: "执行失败", color: "red", badge: "error" },
  judge_bug_blocked: { label: "指标异常阻断", color: "red", badge: "error" },
};

export const RunWorkbench: React.FC<RunWorkbenchProps> = ({ tokens, activeWorkspace }) => {
  const [channels, setChannels] = useState<ChannelSummaryItem[]>([]);
  const [questionSets, setQuestionSets] = useState<QuestionSetItem[]>([]);
  const [budget, setBudget] = useState<BudgetSummary | null>(null);
  const [runs, setRuns] = useState<MonitoringRunItem[]>([]);
  const [loading, setLoading] = useState<boolean>(false);

  const [selectedSetId, setSelectedSetId] = useState<string | undefined>(undefined);
  const [selectedChannelKey, setSelectedChannelKey] = useState<string | undefined>(undefined);
  const [runType, setRunType] = useState<RunType>("baseline");
  const [repeats, setRepeats] = useState<number>(5);
  const [executionMode, setExecutionMode] = useState<ExecutionMode>("mock");
  const [confirmLiveCost, setConfirmLiveCost] = useState<boolean>(false);

  const [estimate, setEstimate] = useState<RunEstimateResult | null>(null);
  const [estimating, setEstimating] = useState<boolean>(false);
  const [executing, setExecuting] = useState<boolean>(false);
  const [liveConfirmModalOpen, setLiveConfirmModalOpen] = useState<boolean>(false);

  const [detailDrawerOpen, setDetailDrawerOpen] = useState<boolean>(false);
  const [runDetail, setRunDetail] = useState<RunDetailResult | null>(null);
  const [loadingDetail, setLoadingDetail] = useState<boolean>(false);
  const [judgingRunId, setJudgingRunId] = useState<string | null>(null);

  const apiChannels = useMemo(
    () => channels.filter((ch) => ch.is_active && ch.kind === "api_proxy"),
    [channels]
  );

  const loadAll = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [chList, setList, budgetData, runList] = await Promise.all([
        fetchChannels(),
        fetchQuestionSets(activeWorkspace.id),
        fetchBudgetSummary(activeWorkspace.id),
        fetchRuns(activeWorkspace.id),
      ]);
      setChannels(chList);
      setQuestionSets(setList);
      setBudget(budgetData);
      setRuns(runList);

      const frozenList = setList.filter((s) => s.is_frozen);
      setSelectedSetId((curr) =>
        curr && frozenList.some((s) => s.id === curr) ? curr : frozenList[0]?.id
      );
      const validApiChannels = chList.filter(
        (ch) => ch.is_active && ch.kind === "api_proxy"
      );
      setSelectedChannelKey((curr) =>
        curr && validApiChannels.some((c) => c.channel_key === curr)
          ? curr
          : validApiChannels[0]?.channel_key
      );
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载实测与预算信息失败");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    setEstimate(null);
    setConfirmLiveCost(false);
    if (activeWorkspace) {
      void loadAll();
    }
  }, [activeWorkspace, loadAll]);

  const handleEstimate = useCallback(async () => {
    if (!activeWorkspace || !selectedSetId || !selectedChannelKey) return;
    setEstimating(true);
    try {
      const res = await estimateRun(activeWorkspace.id, {
        question_set_id: selectedSetId,
        channel_key: selectedChannelKey,
        repeats,
      });
      setEstimate(res);
    } catch (err) {
      setEstimate(null);
      message.error(err instanceof Error ? err.message : "费用预估失败");
    } finally {
      setEstimating(false);
    }
  }, [activeWorkspace, selectedSetId, selectedChannelKey, repeats]);

  useEffect(() => {
    if (activeWorkspace && selectedSetId && selectedChannelKey) {
      void handleEstimate();
    }
  }, [activeWorkspace, selectedSetId, selectedChannelKey, repeats, handleEstimate]);

  const doExecuteRun = async (confirmedLive: boolean) => {
    if (!activeWorkspace || !selectedSetId || !selectedChannelKey) return;
    setExecuting(true);
    try {
      const res = await createAndExecuteRun(activeWorkspace.id, {
        question_set_id: selectedSetId,
        channel_key: selectedChannelKey,
        run_type: runType,
        repeats,
        execution_mode: executionMode,
        confirm_live_cost: confirmedLive,
      });
      if (res.status === "suspected_outage") {
        message.warning("采集完成，但检测到通道指标骤降，已自动标为「疑似通道故障」不入报表");
      } else if (res.status === "completed") {
        // 采样完成后自动串联本地判定，无需人工二次补点
        try {
          const judgeRes = await judgeRun(res.id);
          message.success(
            `采集并判定完成！实计 ¥${res.actual_cost_cny.toFixed(4)}；我方曝光 ${Math.round(
              judgeRes.self_metrics.exposure_rate * 100
            )}% / 提及 ${Math.round(judgeRes.self_metrics.mention_rate * 100)}% / 推荐 ${Math.round(
              judgeRes.self_metrics.recommendation_rate * 100
            )}%，检出 ${judgeRes.conflict_count} 处幻觉冲突`
          );
        } catch (judgeErr) {
          message.warning(
            `采集已存证（¥${res.actual_cost_cny.toFixed(4)}），自动判定失败，可在下方手工重试：${
              judgeErr instanceof Error ? judgeErr.message : "未知错误"
            }`
          );
        }
      } else {
        message.success(`采集完成！已保存不可变回答存证，实际计费 ¥${res.actual_cost_cny.toFixed(4)}`);
      }
      setLiveConfirmModalOpen(false);
      setConfirmLiveCost(false);
      await loadAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "发起批量实测失败");
      await loadAll();
    } finally {
      setExecuting(false);
    }
  };

  const handleClickRun = () => {
    if (executionMode === "live") {
      setLiveConfirmModalOpen(true);
      return;
    }
    void doExecuteRun(false);
  };

  const handleOpenDetail = async (runId: string) => {
    if (!activeWorkspace) return;
    setDetailDrawerOpen(true);
    setLoadingDetail(true);
    try {
      const detail = await fetchRunDetail(activeWorkspace.id, runId);
      setRunDetail(detail);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载原始回答存证失败");
      setDetailDrawerOpen(false);
    } finally {
      setLoadingDetail(false);
    }
  };

  const handleJudgeRun = async (runId: string) => {
    setJudgingRunId(runId);
    try {
      const res = await judgeRun(runId);
      message.success(
        `判定完成（${res.judge_version}）：我方曝光 ${Math.round(
          res.self_metrics.exposure_rate * 100
        )}% / 提及 ${Math.round(res.self_metrics.mention_rate * 100)}% / 推荐 ${Math.round(
          res.self_metrics.recommendation_rate * 100
        )}%，检出 ${res.conflict_count} 处幻觉冲突、${res.negative_count} 条负面风险`
      );
      await loadAll();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "判定排雷失败");
    } finally {
      setJudgingRunId(null);
    }
  };

  if (!activeWorkspace) {
    return <Empty description="请先选择客户工作区" />;
  }

  const budgetPercent = budget ? Math.min(100, Math.round(budget.usage_ratio * 100)) : 0;

  return (
    <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
      {/* 1. 本月预算与费用看板 */}
      <Card
        size="small"
        title="本月 AI 实测预算闸门"
        extra={
          <Button icon={<ReloadOutlined />} size="small" onClick={() => void loadAll()}>
            刷新预算与通道
          </Button>
        }
      >
        <Row gutter={[tokens.spacing.md_px, tokens.spacing.sm_px]} align="middle">
          <Col xs={12} sm={6}>
            <Statistic
              title="月度预算上限"
              value={budget?.monthly_budget_cny ?? 0}
              precision={2}
              prefix="¥"
            />
          </Col>
          <Col xs={12} sm={6}>
            <Statistic
              title="本月已消耗"
              value={budget?.monthly_spent_cny ?? 0}
              precision={4}
              prefix="¥"
              valueStyle={{
                color: budgetPercent >= 90 ? tokens.colors.danger : tokens.colors.primary,
              }}
            />
          </Col>
          <Col xs={12} sm={6}>
            <Statistic
              title="剩余可用额度"
              value={budget?.remaining_budget_cny ?? 0}
              precision={4}
              prefix="¥"
              valueStyle={{ color: tokens.colors.success }}
            />
          </Col>
          <Col xs={12} sm={6}>
            <Text type="secondary">本月预算使用率（{budget?.run_count_this_month ?? 0} 个有效批次）</Text>
            <Progress
              percent={budgetPercent}
              status={budgetPercent >= 95 ? "exception" : "active"}
            />
          </Col>
        </Row>
      </Card>

      {/* 2. 发起实测弹窗/卡片 + 必显预估费用与 MDE 提示 */}
      <Card
        title="发起冻结题库批量实测（默认免费离线演练，防误扣费）"
        extra={
          <Space>
            <Button
              icon={<CalculatorOutlined />}
              loading={estimating}
              disabled={!selectedSetId || !selectedChannelKey}
              onClick={() => void handleEstimate()}
            >
              重新算费与 MDE
            </Button>
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              loading={executing}
              disabled={!selectedSetId || !selectedChannelKey || estimate?.would_exceed_budget}
              onClick={handleClickRun}
            >
              {executionMode === "mock" ? "免费模拟跑一轮" : "确认发起真实在线实测"}
            </Button>
          </Space>
        }
      >
        {questionSets.filter((s) => s.is_frozen).length === 0 ? (
          <Alert
            type="warning"
            showIcon
            message="当前客户尚未冻结任何考核题库"
            description="请先前往左侧「3. 问题库 → 4. 考核题库冻结」，锁存一套考核试卷后再回来开考 AI。"
          />
        ) : (
          <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
            <Row gutter={[tokens.spacing.md_px, tokens.spacing.sm_px]}>
              <Col xs={24} md={7}>
                <Text strong>1. 选择已冻结考卷</Text>
                <Select
                  style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
                  value={selectedSetId}
                  onChange={setSelectedSetId}
                  options={questionSets
                    .filter((s) => s.is_frozen)
                    .map((s) => ({
                      value: s.id,
                      label: `${s.version_tag}（${s.items_snapshot.length} 题）`,
                    }))}
                />
              </Col>
              <Col xs={24} md={7}>
                <Text strong>2. 选择 AI 采集通道</Text>
                <Select
                  style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
                  value={selectedChannelKey}
                  onChange={setSelectedChannelKey}
                  options={apiChannels.map((ch) => ({
                    value: ch.channel_key,
                    label: `${ch.name}（约 ¥${ch.estimated_unit_cost_cny}/次）`,
                  }))}
                />
              </Col>
              <Col xs={12} md={5}>
                <Text strong>3. 批次用途</Text>
                <Select<RunType>
                  style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
                  value={runType}
                  onChange={setRunType}
                  options={[
                    { value: "baseline", label: RUN_TYPE_LABELS.baseline },
                    { value: "retest", label: RUN_TYPE_LABELS.retest },
                    { value: "explore", label: RUN_TYPE_LABELS.explore },
                  ]}
                />
              </Col>
              <Col xs={12} md={5}>
                <Text strong>4. 每题重复提问次数</Text>
                <InputNumber
                  min={1}
                  max={20}
                  style={{ width: "100%", marginTop: tokens.spacing.xs_px }}
                  value={repeats}
                  onChange={(val) => setRepeats(val ?? 3)}
                />
              </Col>
            </Row>

            <div
              style={{
                padding: tokens.spacing.sm_px,
                background: tokens.colors.bg_layout,
                borderRadius: tokens.radius.md_px,
                border: `1px solid ${tokens.colors.border}`,
              }}
            >
              <Space wrap size={tokens.spacing.md_px}>
                <Text strong>执行模式：</Text>
                <Radio.Group
                  value={executionMode}
                  onChange={(e) => {
                    setExecutionMode(e.target.value as ExecutionMode);
                    setConfirmLiveCost(false);
                  }}
                >
                  <Radio value="mock">离线模拟演练（0 元实付，用阶段 0 真实样本回放）</Radio>
                  <Radio value="live">真实在线 API（需配好 .env Key 且二次确认扣费）</Radio>
                </Radio.Group>
              </Space>
            </div>

            {estimate && (
              <Row gutter={[tokens.spacing.md_px, tokens.spacing.sm_px]}>
                <Col xs={24} md={10}>
                  <Alert
                    type={estimate.would_exceed_budget ? "error" : "info"}
                    showIcon
                    message={
                      estimate.would_exceed_budget
                        ? `预算超限拦截：预估 ¥${estimate.estimated_cost_cny.toFixed(4)} > 剩余 ¥${estimate.remaining_budget_cny.toFixed(4)}`
                        : `费用预估：共 ${estimate.total_calls} 次提问，预估消耗 ¥${estimate.estimated_cost_cny.toFixed(4)}（占月预算后剩余 ¥${Math.max(0, estimate.remaining_budget_cny - estimate.estimated_cost_cny).toFixed(4)}）`
                    }
                    description={`通道指纹：${estimate.channel_fingerprint.slice(0, 12)}...（用于监控模型是否静默升级）`}
                  />
                </Col>
                <Col xs={24} md={14}>
                  <Alert
                    type={
                      estimate.mde_snapshot.adequacy === "strong"
                        ? "success"
                        : estimate.mde_snapshot.adequacy === "moderate"
                          ? "info"
                          : "warning"
                    }
                    showIcon
                    message={`MDE 样本检测力提示（考核题 ${estimate.eval_question_count} 题）`}
                    description={estimate.mde_snapshot.message}
                  />
                </Col>
              </Row>
            )}
          </Space>
        )}
      </Card>

      {/* 3. 历史采集批次列表 */}
      <Card title="采集批次台账与通道健康监控">
        <Table<MonitoringRunItem>
          rowKey="id"
          size="small"
          loading={loading}
          dataSource={runs}
          pagination={{ pageSize: 8 }}
          locale={{ emptyText: "暂无采集批次记录，请点击上方按钮试跑一轮" }}
          columns={[
            {
              title: "采集时间",
              dataIndex: "created_at",
              width: 170,
              render: (v: string) => new Date(v).toLocaleString(),
            },
            {
              title: "考卷版本 / 用途",
              render: (_, rec) => (
                <Space direction="vertical" size={0}>
                  <Text strong>{rec.question_set_version ?? rec.question_set_id.slice(0, 8)}</Text>
                  <Text type="secondary">{RUN_TYPE_LABELS[rec.run_type]}</Text>
                </Space>
              ),
            },
            {
              title: "采集通道",
              render: (_, rec) => (
                <Space direction="vertical" size={0}>
                  <Text>{rec.channel_name ?? rec.channel_key}</Text>
                  <Tag>
                    {rec.health_metrics?.execution_mode === "live" ? "真实在线 API" : "离线模拟演练"}
                  </Tag>
                </Space>
              ),
            },
            {
              title: "通道健康状态",
              dataIndex: "status",
              render: (st: string, rec) => {
                const meta = STATUS_META[st] ?? {
                  label: st,
                  color: "default",
                  badge: "default" as const,
                };
                return (
                  <Space direction="vertical" size={0}>
                    <Badge status={meta.badge} text={<Tag color={meta.color}>{meta.label}</Tag>} />
                    {rec.health_metrics?.outage_check?.drop_reasons?.map((reason, idx) => (
                      <Text key={idx} type="danger">
                        {reason}
                      </Text>
                    ))}
                  </Space>
                );
              },
            },
            {
              title: "有效样本 / 联网率",
              render: (_, rec) => {
                const hm = rec.health_metrics;
                if (!hm || hm.total_records === undefined) return <Text type="secondary">-</Text>;
                return (
                  <Text>
                    {hm.valid_records}/{hm.total_records} 条有效 · 联网{" "}
                    {Math.round((hm.search_trigger_rate ?? 0) * 100)}%
                  </Text>
                );
              },
            },
            {
              title: "费用（预估/实花）",
              render: (_, rec) => (
                <Text>
                  ¥{rec.estimated_cost_cny.toFixed(4)} / ¥{rec.actual_cost_cny.toFixed(4)}
                </Text>
              ),
            },
            {
              title: "操作与存证",
              width: 210,
              render: (_, rec) => (
                <Space>
                  <Button
                    size="small"
                    type="primary"
                    icon={<SecurityScanOutlined />}
                    loading={judgingRunId === rec.id}
                    disabled={rec.status === "budget_rejected"}
                    onClick={() => void handleJudgeRun(rec.id)}
                  >
                    判定排雷
                  </Button>
                  <Button
                    size="small"
                    icon={<EyeOutlined />}
                    disabled={rec.status === "budget_rejected"}
                    onClick={() => void handleOpenDetail(rec.id)}
                  >
                    抽查
                  </Button>
                </Space>
              ),
            },
          ]}
        />
      </Card>

      {/* 在线实测费用二次确认弹窗 */}
      <Modal
        title={
          <Space>
            <ExclamationCircleOutlined style={{ color: tokens.colors.warning }} />
            <span>真实在线 AI 接口调用二次确认</span>
          </Space>
        }
        open={liveConfirmModalOpen}
        onCancel={() => setLiveConfirmModalOpen(false)}
        onOk={() => void doExecuteRun(confirmLiveCost)}
        okButtonProps={{ disabled: !confirmLiveCost }}
        confirmLoading={executing}
        okText="确认扣费并调用真实 API"
      >
        <Space direction="vertical" size={tokens.spacing.sm_px} style={{ width: "100%" }}>
          <Alert
            type="warning"
            showIcon
            message="即将调用外部收费大模型接口"
            description={`通道：${estimate?.channel_name ?? selectedChannelKey}，共 ${estimate?.total_calls ?? 0} 次请求，预估账单约 ¥${estimate?.estimated_cost_cny.toFixed(4) ?? "0.0000"}。`}
          />
          <Checkbox
            checked={confirmLiveCost}
            onChange={(e) => setConfirmLiveCost(e.target.checked)}
          >
            我已知晓本次调用将消耗真实 API 额度并确认发起实测
          </Checkbox>
        </Space>
      </Modal>

      {/* 批次原始存证与引用 URL 抽查抽屉 */}
      <Drawer
        title="AI 原始回答不可变存证与真实引用网址"
        width={760}
        open={detailDrawerOpen}
        onClose={() => setDetailDrawerOpen(false)}
      >
        {loadingDetail || !runDetail ? (
          <Text type="secondary">正在加载原始回答存证...</Text>
        ) : (
          <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
            <Descriptions size="small" bordered column={2}>
              <Descriptions.Item label="通道">{runDetail.run.channel_name}</Descriptions.Item>
              <Descriptions.Item label="考卷版本">{runDetail.run.question_set_version}</Descriptions.Item>
              <Descriptions.Item label="通道指纹">
                {runDetail.run.channel_fingerprint.slice(0, 16)}...
              </Descriptions.Item>
              <Descriptions.Item label="状态">
                <Tag color={STATUS_META[runDetail.run.status]?.color ?? "default"}>
                  {STATUS_META[runDetail.run.status]?.label ?? runDetail.run.status}
                </Tag>
              </Descriptions.Item>
            </Descriptions>

            <List
              dataSource={runDetail.answer_records}
              renderItem={(rec) => (
                <List.Item>
                  <Card size="small" style={{ width: "100%" }}>
                    <Space direction="vertical" size={tokens.spacing.xs_px} style={{ width: "100%" }}>
                      <Space wrap style={{ justifyContent: "space-between", width: "100%" }}>
                        <Text strong>
                          [第 {rec.repeat_index} 次] {rec.question_text}
                        </Text>
                        <Space>
                          {rec.is_valid ? (
                            <Tag icon={<CheckCircleOutlined />} color="success">
                              有效样本
                            </Tag>
                          ) : (
                            <Tag icon={<WarningOutlined />} color="error">
                              无效：{rec.invalid_reason}
                            </Tag>
                          )}
                          <Tag color={rec.search_triggered ? "blue" : "default"}>
                            {rec.search_triggered ? "已触发联网" : "未联网"}
                          </Tag>
                        </Space>
                      </Space>
                      <Paragraph
                        style={{
                          marginBottom: tokens.spacing.xs_px,
                          background: tokens.colors.bg_layout,
                          padding: tokens.spacing.sm_px,
                          borderRadius: tokens.radius.sm_px,
                        }}
                      >
                        {rec.answer_text || "（无正文返回）"}
                      </Paragraph>
                      {rec.citations.length > 0 && (
                        <div>
                          <Text type="secondary">AI 返回的真实引用网页（{rec.citations.length} 条）：</Text>
                          <Space wrap size={tokens.spacing.xs_px} style={{ marginTop: tokens.spacing.xs_px }}>
                            {rec.citations.map((c) => (
                              <a key={c.id} href={c.raw_url} target="_blank" rel="noreferrer">
                                <Tag color="geekblue">{c.domain || c.normalized_url}</Tag>
                              </a>
                            ))}
                          </Space>
                        </div>
                      )}
                      <Text type="secondary">
                        <SafetyCertificateOutlined /> SHA256 不可变存证：{rec.response_sha256.slice(0, 24)}...
                      </Text>
                    </Space>
                  </Card>
                </List.Item>
              )}
            />
          </Space>
        )}
      </Drawer>
    </Space>
  );
};
