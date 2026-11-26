import React, { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Col,
  Empty,
  Input,
  Radio,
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
  CloudDownloadOutlined,
  LinkOutlined,
  LockOutlined,
  RadarChartOutlined,
  ReloadOutlined,
  UnlockOutlined,
} from "@ant-design/icons";
import type { ThemeTokens } from "../config/themeConfig";
import type { IndustryPackDetail, WorkspaceItem } from "../services/workspaceApi";
import {
  MarketSignalItem,
  SignalFetchMode,
  SignalFetchResult,
  SignalListResult,
  SignalProviderMeta,
  fetchSignalProviders,
  fetchSignalsList,
  triggerSignalFetch,
} from "../services/signalApi";
import { TopicTrendsPanel } from "./TopicTrendsPanel";
import { OpportunityCardsPanel } from "./OpportunityCardsPanel";

const { Text } = Typography;

interface BlueOceanWorkbenchProps {
  tokens: ThemeTokens;
  activeWorkspace: WorkspaceItem | null;
  industryPacks: IndustryPackDetail[];
}

const PROVIDER_COLOR_MAP: Record<string, string> = {
  openalex: "blue",
  rsshub: "purple",
  changedetection: "cyan",
  suggest: "gold",
  competitor_sov_spike: "red",
};

const PROVIDER_LABEL_MAP: Record<string, string> = {
  openalex: "OpenAlex 论文",
  rsshub: "RSSHub 政策/公告",
  changedetection: "页面变更监控",
  suggest: "搜索联想词",
  competitor_sov_spike: "竞品声量异动",
};

export const BlueOceanWorkbench: React.FC<BlueOceanWorkbenchProps> = ({
  tokens,
  activeWorkspace,
  industryPacks,
}) => {
  const [providers, setProviders] = useState<SignalProviderMeta[]>([]);
  const [selectedProviders, setSelectedProviders] = useState<string[]>([]);
  const [fetchMode, setFetchMode] = useState<SignalFetchMode>("mock");
  const [selectedPackId, setSelectedPackId] = useState<string>(
    activeWorkspace?.industry_pack ?? industryPacks[0]?.pack_id ?? "diatomite"
  );

  const [fetching, setFetching] = useState<boolean>(false);
  const [lastFetchResult, setLastFetchResult] = useState<SignalFetchResult | null>(null);

  const [listData, setListData] = useState<SignalListResult | null>(null);
  const [loadingList, setLoadingList] = useState<boolean>(false);

  // 列表筛选条件
  const [scopeFilter, setScopeFilter] = useState<"all" | "public" | "workspace">("all");
  const [providerFilter, setProviderFilter] = useState<string | undefined>(undefined);
  const [keywordFilter, setKeywordFilter] = useState<string>("");

  const effectivePackId = activeWorkspace?.industry_pack ?? selectedPackId;

  useEffect(() => {
    if (activeWorkspace?.industry_pack) {
      setSelectedPackId(activeWorkspace.industry_pack);
    } else if (industryPacks.length > 0 && !selectedPackId) {
      setSelectedPackId(industryPacks[0].pack_id);
    }
  }, [activeWorkspace, industryPacks, selectedPackId]);

  const loadProviders = useCallback(async () => {
    try {
      const list = await fetchSignalProviders();
      setProviders(list);
      setSelectedProviders((curr) => (curr.length > 0 ? curr : list.map((p) => p.provider)));
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载信号源列表失败");
    }
  }, []);

  const loadSignals = useCallback(async () => {
    setLoadingList(true);
    try {
      const res = await fetchSignalsList({
        industry_pack: effectivePackId,
        workspace_id: activeWorkspace?.id ?? null,
        provider: providerFilter,
        scope: !activeWorkspace && scopeFilter === "workspace" ? "all" : scopeFilter,
        keyword: keywordFilter,
        limit: 100,
      });
      setListData(res);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "查询商情信号失败");
    } finally {
      setLoadingList(false);
    }
  }, [activeWorkspace, effectivePackId, keywordFilter, providerFilter, scopeFilter]);

  useEffect(() => {
    void loadProviders();
  }, [loadProviders]);

  useEffect(() => {
    if (!activeWorkspace && scopeFilter === "workspace") {
      setScopeFilter("all");
    }
  }, [activeWorkspace, scopeFilter]);

  useEffect(() => {
    void loadSignals();
  }, [loadSignals]);

  const handleFetchSignals = async () => {
    if (selectedProviders.length === 0) {
      message.warning("请至少勾选一个信号源");
      return;
    }
    setFetching(true);
    try {
      const res = await triggerSignalFetch({
        industry_pack: effectivePackId,
        workspace_id: activeWorkspace?.id ?? null,
        providers: selectedProviders,
        mode: fetchMode,
      });
      setLastFetchResult(res);
      message.success(
        `采集完成：共拉取 ${res.total_fetched} 条，新入库 ${res.inserted_count} 条，跳过重复 ${res.skipped_duplicate_count} 条`
      );
      await loadSignals();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "拉取商情信号失败");
    } finally {
      setFetching(false);
    }
  };

  const summary = listData?.summary;

  return (
    <Tabs
      defaultActiveKey="radar"
      items={[
        {
          key: "radar",
          label: "多源商情信号雷达（T-11）",
          children: (
            <Space direction="vertical" size={tokens.spacing.md_px} style={{ width: "100%" }}>
              <Alert
                type="info"
                showIcon
                message="多租户数据隔离与来源说明"
                description={
                  activeWorkspace
                    ? `当前工作区「${activeWorkspace.name}」：公开行业信号（论文 / 政策公告 / 页面变更 / 搜索联想词）按行业包「${effectivePackId}」共享；「竞品 AI 声量异动」强制绑定当前工作区私有隔离，不同客户间绝不可见。`
                    : `当前未选择具体客户工作区：仅展示并采集行业包「${effectivePackId}」的公开共享信号；选择工作区后可同步监测该客户的竞品 AI 声量异动。`
                }
              />

              {/* 采集控制卡片 */}
              <Card
                title={
                  <Space size={tokens.spacing.sm_px}>
                    <RadarChartOutlined />
                    <span>多源信号采集控制器</span>
                  </Space>
                }
                extra={
                  <Space size={tokens.spacing.sm_px}>
                    {!activeWorkspace && industryPacks.length > 0 && (
                      <Select
                        style={{ minWidth: 180 }}
                        value={effectivePackId}
                        onChange={(v) => setSelectedPackId(v)}
                        options={industryPacks.map((p) => ({
                          value: p.pack_id,
                          label: `行业包：${p.name}`,
                        }))}
                      />
                    )}
                    <Radio.Group
                      value={fetchMode}
                      onChange={(e) => setFetchMode(e.target.value as SignalFetchMode)}
                      optionType="button"
                      buttonStyle="solid"
                      options={[
                        { label: "离线演练（Fixtures）", value: "mock" },
                        { label: "联网实时采集（Live）", value: "live" },
                      ]}
                    />
                    <Button
                      type="primary"
                      icon={<CloudDownloadOutlined />}
                      loading={fetching}
                      onClick={() => void handleFetchSignals()}
                    >
                      一键拉取商情信号
                    </Button>
                  </Space>
                }
              >
                <Checkbox.Group
                  style={{ width: "100%" }}
                  value={selectedProviders}
                  onChange={(vals) => setSelectedProviders(vals as string[])}
                >
                  <Row gutter={[tokens.spacing.sm_px, tokens.spacing.sm_px]}>
                    {providers.map((p) => (
                      <Col key={p.provider} xs={24} md={12} xl={8}>
                        <Card size="small" style={{ height: "100%" }}>
                          <Space direction="vertical" size={tokens.spacing.xs_px} style={{ width: "100%" }}>
                            <Space wrap>
                              <Checkbox value={p.provider}>
                                <Text strong>{p.display_name}</Text>
                              </Checkbox>
                              <Tag color={p.scope === "workspace" ? "red" : "blue"}>
                                {p.scope === "workspace" ? "工作区私有隔离" : "行业公开共享"}
                              </Tag>
                            </Space>
                            <Text type="secondary" style={{ fontSize: 12 }}>
                              {p.description}
                            </Text>
                            {p.config_summary && (
                              <Text type="secondary" style={{ fontSize: 12 }}>
                                配置：{p.config_summary}
                              </Text>
                            )}
                          </Space>
                        </Card>
                      </Col>
                    ))}
                  </Row>
                </Checkbox.Group>

                {lastFetchResult && (
                  <div style={{ marginTop: tokens.spacing.md_px }}>
                    <Alert
                      type="success"
                      showIcon
                      message={`最近一次拉取汇总（${
                        lastFetchResult.mode === "mock" ? "离线演练" : "联网实时"
                      }）：共拉取 ${lastFetchResult.total_fetched} 条，新增 ${
                        lastFetchResult.inserted_count
                      } 条，幂等去重跳过 ${lastFetchResult.skipped_duplicate_count} 条`}
                      description={
                        <Space direction="vertical" size={tokens.spacing.xs_px} style={{ width: "100%" }}>
                          {lastFetchResult.provider_results.map((r) => (
                            <Space key={r.provider} wrap>
                              <Tag
                                color={
                                  r.status === "ok"
                                    ? "success"
                                    : r.status === "degraded"
                                      ? "warning"
                                      : "default"
                                }
                              >
                                {r.display_name}（
                                {r.status === "ok"
                                  ? "正常"
                                  : r.status === "degraded"
                                    ? "已降级"
                                    : "已跳过"}
                                ）
                              </Tag>
                              <Text>{r.message}</Text>
                              <Text type="secondary">
                                （新增 {r.inserted_count} / 去重 {r.skipped_duplicate_count}）
                              </Text>
                            </Space>
                          ))}
                        </Space>
                      }
                    />
                  </div>
                )}
              </Card>

              {/* 信号概览统计 */}
              <Row gutter={[tokens.spacing.md_px, tokens.spacing.md_px]}>
                <Col xs={24} sm={8}>
                  <Card>
                    <Statistic
                      title="当前可见信号总数"
                      value={summary?.total_count ?? 0}
                      suffix="条"
                    />
                  </Card>
                </Col>
                <Col xs={24} sm={8}>
                  <Card>
                    <Statistic
                      title="行业公开共享信号（论文/政策/变更/联想词）"
                      value={summary?.public_count ?? 0}
                      suffix="条"
                      valueStyle={{ color: tokens.colors.primary }}
                    />
                  </Card>
                </Col>
                <Col xs={24} sm={8}>
                  <Card>
                    <Statistic
                      title="当前工作区私有竞品声量异动"
                      value={summary?.workspace_private_count ?? 0}
                      suffix="条"
                      valueStyle={{ color: tokens.colors.danger }}
                    />
                  </Card>
                </Col>
              </Row>

              {/* 商情信号列表 */}
              <Card
                title="已入库多源商情信号台账"
                extra={
                  <Space wrap size={tokens.spacing.sm_px}>
                    <Select
                      value={scopeFilter}
                      onChange={(v) => setScopeFilter(v)}
                      style={{ width: 150 }}
                      options={[
                        { label: "全部可见信号", value: "all" },
                        { label: "仅行业公开共享", value: "public" },
                        ...(activeWorkspace
                          ? [{ label: "仅本工作区私有", value: "workspace" }]
                          : []),
                      ]}
                    />
                    <Select
                      allowClear
                      placeholder="全部信号源"
                      value={providerFilter}
                      onChange={(v) => setProviderFilter(v)}
                      style={{ width: 170 }}
                      options={providers.map((p) => ({
                        value: p.provider,
                        label: p.display_name,
                      }))}
                    />
                    <Input.Search
                      allowClear
                      placeholder="搜索标题或摘要关键词"
                      value={keywordFilter}
                      onChange={(e) => setKeywordFilter(e.target.value)}
                      onSearch={() => void loadSignals()}
                      style={{ width: 220 }}
                    />
                    <Button
                      icon={<ReloadOutlined />}
                      onClick={() => void loadSignals()}
                      loading={loadingList}
                    >
                      刷新
                    </Button>
                  </Space>
                }
              >
                <Table<MarketSignalItem>
                  rowKey="id"
                  loading={loadingList}
                  dataSource={listData?.items ?? []}
                  pagination={{ pageSize: 15, showSizeChanger: false }}
                  locale={{
                    emptyText: (
                      <Empty description="暂无商情信号，请点击上方「一键拉取商情信号」开始采集" />
                    ),
                  }}
                  columns={[
                    {
                      title: "商情标题与摘要",
                      dataIndex: "title",
                      key: "title",
                      render: (_: unknown, record) => (
                        <Space direction="vertical" size={tokens.spacing.xs_px}>
                          <Space wrap>
                            <Text strong>{record.title}</Text>
                            {record.is_simulated && <Tag color="orange">演练样本</Tag>}
                          </Space>
                          {record.summary && (
                            <Text type="secondary" style={{ fontSize: 12 }}>
                              {record.summary}
                            </Text>
                          )}
                        </Space>
                      ),
                    },
                    {
                      title: "信号源",
                      dataIndex: "provider",
                      key: "provider",
                      width: 150,
                      render: (val: string) => (
                        <Tag color={PROVIDER_COLOR_MAP[val] ?? "default"}>
                          {PROVIDER_LABEL_MAP[val] ?? val}
                        </Tag>
                      ),
                    },
                    {
                      title: "数据隔离属性",
                      dataIndex: "scope",
                      key: "scope",
                      width: 140,
                      render: (val: "public" | "workspace") =>
                        val === "workspace" ? (
                          <Tag icon={<LockOutlined />} color="red">
                            工作区私有
                          </Tag>
                        ) : (
                          <Tag icon={<UnlockOutlined />} color="blue">
                            行业共享
                          </Tag>
                        ),
                    },
                    {
                      title: "发布 / 抓取时间",
                      key: "time",
                      width: 170,
                      render: (_: unknown, record) => (
                        <Space direction="vertical" size={0}>
                          <Text style={{ fontSize: 12 }}>
                            {record.published_at || "实时采集"}
                          </Text>
                          <Text type="secondary" style={{ fontSize: 11 }}>
                            入库：{record.fetched_at ? record.fetched_at.slice(0, 16).replace("T", " ") : "-"}
                          </Text>
                        </Space>
                      ),
                    },
                    {
                      title: "原文溯源",
                      dataIndex: "url",
                      key: "url",
                      width: 110,
                      render: (url: string | null) =>
                        url ? (
                          <a href={url} target="_blank" rel="noreferrer">
                            <Space size={4}>
                              <LinkOutlined />
                              <span>查看原文</span>
                            </Space>
                          </a>
                        ) : (
                          <Text type="secondary">内部监测</Text>
                        ),
                    },
                  ]}
                />
              </Card>
            </Space>
          ),
        },
        {
          key: "trends_preview",
          label: "主题聚类与趋势加速度（T-12）",
          children: (
            <TopicTrendsPanel
              tokens={tokens}
              activeWorkspace={activeWorkspace}
              industryPackId={effectivePackId}
            />
          ),
        },
        {
          key: "opportunities_preview",
          label: "蓝海机会卡与行业月报（T-13）",
          children: (
            <OpportunityCardsPanel
              tokens={tokens}
              activeWorkspace={activeWorkspace}
              industryPackId={effectivePackId}
            />
          ),
        },
      ]}
    />
  );
};
