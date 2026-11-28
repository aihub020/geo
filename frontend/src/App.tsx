import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Alert, Button, ConfigProvider, Drawer, Empty, Space, Tag, message } from "antd";
import {
  AppstoreOutlined,
  CodeOutlined,
  DatabaseOutlined,
  LineChartOutlined,
  RadarChartOutlined,
  SafetyCertificateOutlined,
} from "@ant-design/icons";
import type { FactConfigMeta } from "./components/FactsWorkbench";
import { API_ENDPOINTS, REQUEST_CONFIG } from "./config/apiConfig";
import {
  AdminTabKey,
  CHANNEL_CATALOG,
  DATE_RANGE_OPTIONS,
  DateRangeKey,
  NAV_ITEMS,
  NavKey,
  ViewMode,
  findNavItem,
} from "./config/navigationConfig";
import {
  DEFAULT_THEME_TOKENS,
  ThemeTokens,
  applyThemeCssVariables,
} from "./config/themeConfig";
import { AdminBackendView } from "./pages/AdminBackendView";
import {
  KnowledgeBrainPage,
  KeywordsMonitorPage,
  OverviewDiagnosisPage,
} from "./pages/ClientPagesPart1";
import {
  CompetitorsRadarPage,
  EffectTrackingPage,
  GeoAssetsPage,
} from "./pages/ClientPagesPart2";
import { requestApiJson } from "./services/apiClient";
import { AuditOverviewResult, fetchAudits } from "./services/auditApi";
import { HallucinationRiskItem, fetchHallucinations } from "./services/judgeApi";
import {
  QuestionConfigMeta,
  QuestionItem,
  QuestionSetItem,
  fetchQuestionSets,
  fetchQuestions,
} from "./services/questionApi";
import {
  MetricsOverviewResult,
  MetricsTimelineResult,
  fetchMetricsOverview,
  fetchMetricsTimeline,
} from "./services/reportApi";
import {
  BudgetSummary,
  ChannelSummaryItem,
  MonitoringRunItem,
  RunDetailResult,
  fetchBudgetSummary,
  fetchChannels,
  fetchRunDetail,
  fetchRuns,
} from "./services/runApi";
import {
  ConflictCheckResult,
  EntityItem,
  IndustryPackDetail,
  WorkspaceItem,
  checkWorkspaceConflict,
  fetchEntities,
  fetchIndustryPacks,
  fetchWorkspaces,
} from "./services/workspaceApi";

interface HealthData {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  default_industry_pack: string;
  active_channels_count: number;
  banned_words_count: number;
  sqlite_separated: boolean;
  fact_config?: FactConfigMeta;
  question_config?: QuestionConfigMeta;
  theme_tokens: ThemeTokens;
}

const NAV_ICONS: Record<NavKey, React.ReactNode> = {
  overview: <AppstoreOutlined />,
  brain: <DatabaseOutlined />,
  keywords_monitor: <SafetyCertificateOutlined />,
  competitors_radar: <RadarChartOutlined />,
  geo_assets: <CodeOutlined />,
  tracking: <LineChartOutlined />,
};

function isWithinDateRange(isoDate: string | null | undefined, range: DateRangeKey): boolean {
  if (range === "all" || !isoDate) return true;
  const opt = DATE_RANGE_OPTIONS.find((o) => o.key === range);
  if (!opt || opt.days === null) return true;
  const ts = Date.parse(isoDate);
  if (Number.isNaN(ts)) return true;
  return Date.now() - ts <= opt.days * 24 * 60 * 60 * 1000;
}

export const App: React.FC = () => {
  const [viewMode, setViewMode] = useState<ViewMode>("client");
  const [adminTab, setAdminTab] = useState<AdminTabKey>("gate");
  const [activeKey, setActiveKey] = useState<NavKey>("overview");
  const [dateRange, setDateRange] = useState<DateRangeKey>("all");
  const [pluginDrawerOpen, setPluginDrawerOpen] = useState<boolean>(false);

  const [health, setHealth] = useState<HealthData | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const [industryPacks, setIndustryPacks] = useState<IndustryPackDetail[]>([]);
  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null);
  const [entities, setEntities] = useState<EntityItem[]>([]);
  const [loadingEntities, setLoadingEntities] = useState<boolean>(false);
  const [conflictResult, setConflictResult] = useState<ConflictCheckResult | null>(null);

  const [channels, setChannels] = useState<ChannelSummaryItem[]>([]);
  const [runs, setRuns] = useState<MonitoringRunItem[]>([]);
  const [budget, setBudget] = useState<BudgetSummary | null>(null);
  const [overview, setOverview] = useState<MetricsOverviewResult | null>(null);
  const [timeline, setTimeline] = useState<MetricsTimelineResult | null>(null);
  const [runDetail, setRunDetail] = useState<RunDetailResult | null>(null);
  const [hallucinations, setHallucinations] = useState<HallucinationRiskItem[]>([]);
  const [audits, setAudits] = useState<AuditOverviewResult | null>(null);
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [questionSets, setQuestionSets] = useState<QuestionSetItem[]>([]);

  const tokens = health?.theme_tokens ?? DEFAULT_THEME_TOKENS;
  const activeWorkspace = workspaces.find((w) => w.id === activeWorkspaceId) ?? null;

  useEffect(() => {
    applyThemeCssVariables(tokens);
  }, [tokens]);

  const refreshConflict = useCallback(async (workspaceId: string) => {
    try {
      setConflictResult(await checkWorkspaceConflict(workspaceId));
    } catch {
      setConflictResult(null);
    }
  }, []);

  const refreshEntities = useCallback(async (workspaceId: string) => {
    setLoadingEntities(true);
    try {
      setEntities(await fetchEntities(workspaceId));
    } catch {
      setEntities([]);
    } finally {
      setLoadingEntities(false);
    }
  }, []);

  const refreshWorkspaces = useCallback(async (preferredId?: string) => {
    try {
      const list = await fetchWorkspaces();
      setWorkspaces(list);
      setActiveWorkspaceId((currentId) => {
        if (preferredId && list.some((w) => w.id === preferredId)) return preferredId;
        if (currentId && list.some((w) => w.id === currentId)) return currentId;
        return list[0]?.id ?? null;
      });
    } catch {
      setWorkspaces([]);
      setActiveWorkspaceId(null);
    }
  }, []);

  const loadWorkspaceDashboardData = useCallback(async (workspaceId: string) => {
    const [
      runsRes,
      budgetRes,
      overviewRes,
      timelineRes,
      halluRes,
      auditsRes,
      qRes,
      qsRes,
    ] = await Promise.allSettled([
      fetchRuns(workspaceId),
      fetchBudgetSummary(workspaceId),
      fetchMetricsOverview(workspaceId),
      fetchMetricsTimeline(workspaceId),
      fetchHallucinations(workspaceId),
      fetchAudits(workspaceId),
      fetchQuestions(workspaceId),
      fetchQuestionSets(workspaceId),
    ]);

    const nextRuns = runsRes.status === "fulfilled" ? runsRes.value : [];
    setRuns(nextRuns);
    setBudget(budgetRes.status === "fulfilled" ? budgetRes.value : null);
    const nextOverview = overviewRes.status === "fulfilled" ? overviewRes.value : null;
    setOverview(nextOverview);
    setTimeline(timelineRes.status === "fulfilled" ? timelineRes.value : null);
    setHallucinations(halluRes.status === "fulfilled" ? halluRes.value : []);
    setAudits(auditsRes.status === "fulfilled" ? auditsRes.value : null);
    setQuestions(qRes.status === "fulfilled" ? qRes.value : []);
    setQuestionSets(qsRes.status === "fulfilled" ? qsRes.value : []);

    const latestRunId = nextOverview?.run?.id ?? nextRuns[0]?.id;
    if (latestRunId) {
      fetchRunDetail(workspaceId, latestRunId)
        .then(setRunDetail)
        .catch(() => setRunDetail(null));
    } else {
      setRunDetail(null);
    }
  }, []);

  const fetchAllInitial = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const [healthData, packsData, channelsData] = await Promise.all([
        requestApiJson<HealthData>(API_ENDPOINTS.HEALTH, undefined, REQUEST_CONFIG.DEFAULT_TIMEOUT_MS),
        fetchIndustryPacks().catch(() => []),
        fetchChannels().catch(() => []),
      ]);
      setHealth(healthData);
      setIndustryPacks(packsData);
      setChannels(channelsData);
      await refreshWorkspaces();
    } catch (err) {
      setHealth(null);
      setErrorMsg(err instanceof Error ? err.message : "无法连接到本地后端服务");
    } finally {
      setLoading(false);
    }
  }, [refreshWorkspaces]);

  useEffect(() => {
    void fetchAllInitial();
  }, [fetchAllInitial]);

  useEffect(() => {
    if (!activeWorkspaceId) {
      setEntities([]);
      setConflictResult(null);
      setOverview(null);
      setTimeline(null);
      setRuns([]);
      setRunDetail(null);
      setHallucinations([]);
      setAudits(null);
      setQuestions([]);
      setQuestionSets([]);
      return;
    }
    void refreshEntities(activeWorkspaceId);
    void refreshConflict(activeWorkspaceId);
    void loadWorkspaceDashboardData(activeWorkspaceId);
  }, [activeWorkspaceId, refreshEntities, refreshConflict, loadWorkspaceDashboardData]);

  // 顶栏日期范围筛选器真实生效于 overview、audits、hallucinations、runs、timeline
  const filteredRuns = useMemo(
    () => runs.filter((r) => isWithinDateRange(r.created_at, dateRange)),
    [runs, dateRange]
  );

  const filteredHallucinations = useMemo(
    () => hallucinations.filter((h) => isWithinDateRange(h.created_at, dateRange)),
    [hallucinations, dateRange]
  );

  const filteredAudits = useMemo<AuditOverviewResult | null>(() => {
    if (!audits) return null;
    if (dateRange === "all") return audits;
    const nextList = audits.audits.filter((a) => isWithinDateRange(a.created_at, dateRange));
    return { ...audits, audits: nextList };
  }, [audits, dateRange]);

  const filteredOverview = useMemo<MetricsOverviewResult | null>(() => {
    if (!overview) return null;
    if (dateRange === "all") return overview;
    if (overview.run && !isWithinDateRange(overview.run.created_at, dateRange)) {
      return {
        ...overview,
        run: null,
        hallucination_count: filteredHallucinations.length,
        self_metrics: { ...overview.self_metrics, sample_count: 0 },
      };
    }
    return { ...overview, hallucination_count: filteredHallucinations.length };
  }, [overview, dateRange, filteredHallucinations.length]);

  const filteredTimeline = useMemo<MetricsTimelineResult | null>(() => {
    if (!timeline) return null;
    if (dateRange === "all") return timeline;
    return {
      ...timeline,
      run_points: timeline.run_points.filter((p) => isWithinDateRange(p.created_at, dateRange)),
    };
  }, [timeline, dateRange]);

  const reloadCurrentWorkspace = useCallback(() => {
    if (activeWorkspaceId) {
      void refreshWorkspaces(activeWorkspaceId);
      void loadWorkspaceDashboardData(activeWorkspaceId);
      void refreshEntities(activeWorkspaceId);
      void refreshConflict(activeWorkspaceId);
    }
  }, [activeWorkspaceId, refreshWorkspaces, loadWorkspaceDashboardData, refreshEntities, refreshConflict]);

  const handleNavigate = (key: NavKey) => {
    setViewMode("client");
    setActiveKey(key);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleSwitchMode = (mode: ViewMode) => {
    setViewMode(mode);
    if (mode === "client") {
      reloadCurrentWorkspace();
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const currentNav = findNavItem(activeKey);
  const activeChannelCount = channels.filter((c) => c.is_active).length;

  // 动态读取当前工作区实际开启的渠道数（彻底移除 /9 硬编码）
  const workspaceEnabledChannels = Array.isArray(
    activeWorkspace?.whitelabel_config?.enabled_channels
  )
    ? (activeWorkspace.whitelabel_config.enabled_channels as string[]).length
    : CHANNEL_CATALOG.length;

  const calibrationRunsCount = runs.filter((r) => r.run_type === "calibration").length;

  return (
    <ConfigProvider
      theme={{
        token: {
          colorPrimary: tokens.colors.primary,
          colorSuccess: tokens.colors.success,
          colorWarning: tokens.colors.warning,
          colorError: tokens.colors.danger,
          borderRadius: tokens.radius.sm_px,
          fontFamily:
            '"Plus Jakarta Sans","PingFang SC","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif',
        },
      }}
    >
      {viewMode === "admin" ? (
        <AdminBackendView
          activeTab={adminTab}
          onSelectTab={setAdminTab}
          onExitAdmin={() => handleSwitchMode("client")}
          tokens={tokens}
          workspaces={workspaces}
          activeWorkspace={activeWorkspace}
          industryPacks={industryPacks}
          entities={entities}
          loadingEntities={loadingEntities}
          conflictResult={conflictResult}
          onSelectWorkspace={(id) => setActiveWorkspaceId(id)}
          onRefreshWorkspaces={refreshWorkspaces}
          onRefreshEntities={refreshEntities}
          onRefreshConflict={refreshConflict}
        />
      ) : (
        <div className="geo-app">
          <aside className="geo-sidebar" aria-label="6 页实战作业台导航">
            <div className="sb-brand">
              <p className="sb-title">
                <span className="sb-mark">G</span>GEO 实战工作台
              </p>
              <p className="sb-sub">v4.1 · 6 页闭环真数据作业台</p>
            </div>

            <div className="sb-proj-box">
              <span className="sb-proj-label">
                当前服务企业（{workspaceEnabledChannels}/{CHANNEL_CATALOG.length} 渠道已开）
              </span>
              <select
                className="sb-proj-select"
                value={activeWorkspaceId ?? ""}
                onChange={(e) => setActiveWorkspaceId(e.target.value || null)}
              >
                {workspaces.length === 0 ? (
                  <option value="">暂无企业（请去操盘后台新建）</option>
                ) : (
                  workspaces.map((ws) => (
                    <option key={ws.id} value={ws.id}>
                      {ws.name}
                      {ws.whitelabel_config?.is_presales ? "（售前）" : ""}
                    </option>
                  ))
                )}
              </select>
            </div>

            <nav className="geo-nav">
              <div className="nav-group">
                <div className="nav-label">
                  <span>核心作业闭环（6 页）</span>
                  <span className="gno">v4.1</span>
                </div>
                {NAV_ITEMS.map((item) => {
                  const isActive = activeKey === item.key;
                  const countBadge =
                    item.key === "keywords_monitor" && filteredHallucinations.length > 0
                      ? filteredHallucinations.length
                      : item.key === "tracking" && (filteredTimeline?.citation_decay_alerts?.length ?? 0) > 0
                        ? filteredTimeline!.citation_decay_alerts!.length
                        : null;
                  return (
                    <button
                      key={item.key}
                      type="button"
                      className={`nav-item ${isActive ? "active" : ""}`}
                      onClick={() => handleNavigate(item.key)}
                    >
                      <span className="ic-box">{NAV_ICONS[item.key]}</span>
                      <span className="nav-txt">
                        {item.code} {item.label}
                      </span>
                      {countBadge !== null && <span className="nav-count">{countBadge}</span>}
                    </button>
                  );
                })}
              </div>
            </nav>

            <div className="sb-foot">
              <div className="status-card">
                <div className="row">
                  <span className={`pulse ${health ? "" : "err"}`} />
                  {health
                    ? `后端在线 · AI 通道 ${activeChannelCount} 个`
                    : loading
                      ? "正在连接后端..."
                      : "后端未连接"}
                </div>
                <div>
                  {budget
                    ? `本月预算 ¥${budget.monthly_spent_cny.toFixed(2)} / ¥${budget.monthly_budget_cny.toFixed(0)}`
                    : `环境：${health?.environment ?? "local"}`}
                </div>
              </div>
            </div>
          </aside>

          <div className="main-wrap">
            <header className="geo-topbar">
              <div className="crumb">
                <span>{activeWorkspace?.name ?? "工作台"}</span>
                <span className="sep">/</span>
                <b>
                  {currentNav.code} {currentNav.label}
                </b>
              </div>

              <div className="top-right">
                <select
                  aria-label="选择日期范围"
                  className="sb-proj-select"
                  style={{ width: 108, padding: "5px 8px", fontSize: 13 }}
                  value={dateRange}
                  onChange={(e) => setDateRange(e.target.value as DateRangeKey)}
                >
                  {DATE_RANGE_OPTIONS.map((opt) => (
                    <option key={opt.key} value={opt.key}>
                      {opt.label}
                    </option>
                  ))}
                </select>

                {/* 顶栏右侧恢复「🧩 浏览器真机采集插件」连接状态与配对入口 */}
                <button
                  type="button"
                  className="geo-btn sm"
                  onClick={() => setPluginDrawerOpen(true)}
                >
                  🧩 浏览器真机采集插件{calibrationRunsCount > 0 ? ` (${calibrationRunsCount})` : ""}
                </button>

                <div className="mode-switcher" role="tablist" aria-label="前后台切换">
                  <button
                    type="button"
                    className={`mode-btn ${viewMode === "client" ? "active" : ""}`}
                    onClick={() => handleSwitchMode("client")}
                  >
                    📋 客户作业前台
                  </button>
                  <button
                    type="button"
                    className="mode-btn"
                    onClick={() => {
                      setAdminTab("gate");
                      handleSwitchMode("admin");
                    }}
                  >
                    ⚙️ 操盘后台
                  </button>
                </div>
              </div>
            </header>

            <main className="geo-main">
              {errorMsg && (
                <div className="notice-box danger">
                  <strong>尚未连接到本地后端服务：</strong>
                  {errorMsg}。请确认已运行本地后端（如 <code>.\dev_start.ps1</code>）。
                </div>
              )}

              {!activeWorkspace ? (
                <section className="geo-card">
                  <Empty description="暂无企业工作区，请前往「操盘后台 -> ⚡ 新建售前企业诊断」或新建工作区">
                    <Button
                      type="primary"
                      onClick={() => {
                        setAdminTab("tenants");
                        handleSwitchMode("admin");
                      }}
                    >
                      前往操盘后台新建企业 →
                    </Button>
                  </Empty>
                </section>
              ) : (
                <>
                  {activeKey === "overview" && (
                    <OverviewDiagnosisPage
                      tokens={tokens}
                      workspace={activeWorkspace}
                      industryPacks={industryPacks}
                      entities={entities}
                      questions={questions}
                      questionSets={questionSets}
                      channels={channels}
                      runs={filteredRuns}
                      runDetail={runDetail}
                      overview={filteredOverview}
                      audits={filteredAudits}
                      hallucinations={filteredHallucinations}
                      factConfig={health?.fact_config}
                      questionConfig={health?.question_config}
                      onNavigate={handleNavigate}
                      onSwitchMode={handleSwitchMode}
                      onReloadWorkspace={reloadCurrentWorkspace}
                    />
                  )}
                  {activeKey === "brain" && (
                    <KnowledgeBrainPage
                      tokens={tokens}
                      workspace={activeWorkspace}
                      industryPacks={industryPacks}
                      entities={entities}
                      questions={questions}
                      questionSets={questionSets}
                      channels={channels}
                      runs={filteredRuns}
                      runDetail={runDetail}
                      overview={filteredOverview}
                      audits={filteredAudits}
                      hallucinations={filteredHallucinations}
                      factConfig={health?.fact_config}
                      questionConfig={health?.question_config}
                      onNavigate={handleNavigate}
                      onSwitchMode={handleSwitchMode}
                      onReloadWorkspace={reloadCurrentWorkspace}
                    />
                  )}
                  {activeKey === "keywords_monitor" && (
                    <KeywordsMonitorPage
                      tokens={tokens}
                      workspace={activeWorkspace}
                      industryPacks={industryPacks}
                      entities={entities}
                      questions={questions}
                      questionSets={questionSets}
                      channels={channels}
                      runs={filteredRuns}
                      runDetail={runDetail}
                      overview={filteredOverview}
                      audits={filteredAudits}
                      hallucinations={filteredHallucinations}
                      factConfig={health?.fact_config}
                      questionConfig={health?.question_config}
                      onNavigate={handleNavigate}
                      onSwitchMode={handleSwitchMode}
                      onReloadWorkspace={reloadCurrentWorkspace}
                    />
                  )}
                  {activeKey === "competitors_radar" && (
                    <CompetitorsRadarPage
                      tokens={tokens}
                      workspace={activeWorkspace}
                      industryPacks={industryPacks}
                      entities={entities}
                      questions={questions}
                      questionSets={questionSets}
                      channels={channels}
                      runs={filteredRuns}
                      runDetail={runDetail}
                      overview={filteredOverview}
                      audits={filteredAudits}
                      hallucinations={filteredHallucinations}
                      factConfig={health?.fact_config}
                      questionConfig={health?.question_config}
                      onNavigate={handleNavigate}
                      onSwitchMode={handleSwitchMode}
                      onReloadWorkspace={reloadCurrentWorkspace}
                    />
                  )}
                  {activeKey === "geo_assets" && (
                    <GeoAssetsPage
                      tokens={tokens}
                      workspace={activeWorkspace}
                      industryPacks={industryPacks}
                      entities={entities}
                      questions={questions}
                      questionSets={questionSets}
                      channels={channels}
                      runs={filteredRuns}
                      runDetail={runDetail}
                      overview={filteredOverview}
                      audits={filteredAudits}
                      hallucinations={filteredHallucinations}
                      factConfig={health?.fact_config}
                      questionConfig={health?.question_config}
                      onNavigate={handleNavigate}
                      onSwitchMode={handleSwitchMode}
                      onReloadWorkspace={reloadCurrentWorkspace}
                    />
                  )}
                  {activeKey === "tracking" && (
                    <EffectTrackingPage
                      tokens={tokens}
                      workspace={activeWorkspace}
                      industryPacks={industryPacks}
                      entities={entities}
                      questions={questions}
                      questionSets={questionSets}
                      channels={channels}
                      runs={filteredRuns}
                      runDetail={runDetail}
                      overview={filteredOverview}
                      audits={filteredAudits}
                      hallucinations={filteredHallucinations}
                      timeline={filteredTimeline}
                      factConfig={health?.fact_config}
                      questionConfig={health?.question_config}
                      onNavigate={handleNavigate}
                      onSwitchMode={handleSwitchMode}
                      onReloadWorkspace={reloadCurrentWorkspace}
                    />
                  )}
                </>
              )}
            </main>

            <footer className="site-foot">
              <span>{health?.app_name ?? "工业 B2B GEO 智能工作台"}</span>
              <span>v4.1 · 6 页闭环实战作业台 · 三色真实性徽章 · 操盘审核发布闸门</span>
            </footer>
          </div>

          {/* 顶栏右侧：浏览器真机采集插件连接状态与配对抽屉 */}
          <Drawer
            title="🧩 浏览器真机采集插件 · 连接状态与配对指南"
            width={520}
            open={pluginDrawerOpen}
            onClose={() => setPluginDrawerOpen(false)}
          >
            <Space direction="vertical" style={{ width: "100%" }} size={14}>
              <Alert
                type={health ? "success" : "error"}
                showIcon
                message={health ? "本地后端 CORS 已放行插件回传通道" : "本地后端暂未连接"}
                description={`支持 Chrome / Edge 扩展直接回传豆包、DeepSeek、腾讯元宝、通义千问真实回答与引用 URL（当前已入库校准批次：${calibrationRunsCount} 次）。`}
              />
              <div>
                <b>当前工作区配对 ID：</b>
                <Space style={{ marginTop: 6 }}>
                  <Tag color="blue">{activeWorkspace?.id ?? "未选择工作区"}</Tag>
                  {activeWorkspace && (
                    <Button
                      size="small"
                      onClick={() => {
                        void navigator.clipboard.writeText(activeWorkspace.id);
                        message.success("已复制当前工作区 ID！");
                      }}
                    >
                      复制 ID
                    </Button>
                  )}
                </Space>
              </div>
              <div>
                <b>本地 API 地址：</b> <code>http://localhost:8000</code>
              </div>
              <div>
                <b>极简 3 步使用（已免填任何 ID）：</b>
                <ol style={{ paddingLeft: 20, marginTop: 6 }}>
                  <li>打开 Chrome / Edge 扩展管理页，开启「开发者模式」，点击「加载已解压的扩展程序」选择项目根目录下的 <code>extension/</code>（如已安装请点扩展卡片上的「刷新」图标加载新版）；</li>
                  <li>在豆包 / DeepSeek / 元宝 / 千问网页发问后，点开插件顶部下拉框直接选择企业名（无需手填任何 ID）；</li>
                  <li>点击「1. 提取当前页完整回答」→「2. 截屏并一键入库」，系统将自动抓全量回答与全部引用网址并完成判定。</li>
                </ol>
              </div>
              <Button
                type="primary"
                onClick={() => {
                  setPluginDrawerOpen(false);
                  handleNavigate("keywords_monitor");
                }}
              >
                前往「03 商机词库 & AI 监测排雷」查看真机回传数据 →
              </Button>
            </Space>
          </Drawer>
        </div>
      )}
    </ConfigProvider>
  );
};
