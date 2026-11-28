import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ConfigProvider } from "antd";
import {
  AppstoreOutlined,
  AuditOutlined,
  CheckCircleOutlined,
  CompassOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  FundProjectionScreenOutlined,
  GlobalOutlined,
  LineChartOutlined,
  QuestionCircleOutlined,
  RadarChartOutlined,
  SafetyCertificateOutlined,
  SettingOutlined,
  TagsOutlined,
  ThunderboltOutlined,
} from "@ant-design/icons";
import type { FactConfigMeta } from "./components/FactsWorkbench";
import { EvidenceDetailView, type DrillMetricCode } from "./components/ui/EvidenceDetailView";
import type { ExecutionProgress } from "./components/ui/ExecutionGuideCard";
import { InlineCostConfirm } from "./components/ui/InlineCostConfirm";
import { QuickDiagnosisPanel } from "./components/ui/QuickDiagnosisPanel";
import { API_ENDPOINTS, REQUEST_CONFIG } from "./config/apiConfig";
import {
  AdminTabKey,
  DATE_RANGE_OPTIONS,
  DateRangeKey,
  NAV_GROUPS,
  NavKey,
  findNavItem,
} from "./config/navigationConfig";
import {
  DEFAULT_THEME_TOKENS,
  ThemeTokens,
  applyThemeCssVariables,
} from "./config/themeConfig";
import { AdminBackendView } from "./pages/AdminBackendView";
import { DiagnosisPage } from "./pages/DiagnosisPage";
import { DirectorySitePage } from "./pages/DirectorySitePage";
import { MonitorPage } from "./pages/MonitorPage";
import { OverviewPage } from "./pages/OverviewPage";
import { PerformancePage } from "./pages/PerformancePage";
import { WorkbenchSubPages } from "./pages/WorkbenchSubPages";
import { fetchActionLogs } from "./services/actionApi";
import { requestApiJson } from "./services/apiClient";
import { fetchWorkspaceAssets, fetchWorkspaceDirectory } from "./services/assetApi";
import { AuditOverviewResult, fetchAudits } from "./services/auditApi";
import { ExpiryAlertResult, fetchExpiryAlerts, fetchFactCards } from "./services/factApi";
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
  workspace: <AppstoreOutlined />,
  industry: <CompassOutlined />,
  projects: <DatabaseOutlined />,
  opportunity: <RadarChartOutlined />,
  keywords: <TagsOutlined />,
  questions: <QuestionCircleOutlined />,
  monitor: <LineChartOutlined />,
  diagnosis: <FileSearchOutlined />,
  competitors: <FundProjectionScreenOutlined />,
  review: <CheckCircleOutlined />,
  strategy: <FileTextOutlined />,
  content: <FileTextOutlined />,
  directory: <GlobalOutlined />,
  execute: <AuditOutlined />,
  performance: <LineChartOutlined />,
  report: <FileTextOutlined />,
  sources: <DatabaseOutlined />,
  indicators: <SettingOutlined />,
  assistant: <ThunderboltOutlined />,
  agents: <SafetyCertificateOutlined />,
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
  const [adminMode, setAdminMode] = useState<boolean>(false);
  const [adminTab, setAdminTab] = useState<AdminTabKey>("workspaces");

  const [activeKey, setActiveKey] = useState<NavKey>("workspace");
  const [dateRange, setDateRange] = useState<DateRangeKey>("all");
  const [drillState, setDrillState] = useState<{
    code: DrillMetricCode;
    backKey: NavKey;
  } | null>(null);
  const [costConfirmOpen, setCostConfirmOpen] = useState<boolean>(false);
  const [quickDiagOpen, setQuickDiagOpen] = useState<boolean>(false);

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
  const [expiryAlerts, setExpiryAlerts] = useState<ExpiryAlertResult | null>(null);
  const [audits, setAudits] = useState<AuditOverviewResult | null>(null);
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [questionSets, setQuestionSets] = useState<QuestionSetItem[]>([]);
  const [progress, setProgress] = useState<ExecutionProgress>({
    hasRuns: false,
    hasFacts: false,
    hasAssets: false,
    hasDirectoryOnline: false,
    hasActions: false,
    hasRetest: false,
  });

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
      expiryRes,
      auditsRes,
      qRes,
      qsRes,
      factsRes,
      assetsRes,
      dirRes,
      actionsRes,
    ] = await Promise.allSettled([
      fetchRuns(workspaceId),
      fetchBudgetSummary(workspaceId),
      fetchMetricsOverview(workspaceId),
      fetchMetricsTimeline(workspaceId),
      fetchHallucinations(workspaceId),
      fetchExpiryAlerts(workspaceId),
      fetchAudits(workspaceId),
      fetchQuestions(workspaceId),
      fetchQuestionSets(workspaceId),
      fetchFactCards(workspaceId),
      fetchWorkspaceAssets(workspaceId),
      fetchWorkspaceDirectory(workspaceId),
      fetchActionLogs(workspaceId),
    ]);

    const nextRuns = runsRes.status === "fulfilled" ? runsRes.value : [];
    setRuns(nextRuns);
    setBudget(budgetRes.status === "fulfilled" ? budgetRes.value : null);
    const nextOverview = overviewRes.status === "fulfilled" ? overviewRes.value : null;
    setOverview(nextOverview);
    setTimeline(timelineRes.status === "fulfilled" ? timelineRes.value : null);
    setHallucinations(halluRes.status === "fulfilled" ? halluRes.value : []);
    setExpiryAlerts(expiryRes.status === "fulfilled" ? expiryRes.value : null);
    setAudits(auditsRes.status === "fulfilled" ? auditsRes.value : null);
    setQuestions(qRes.status === "fulfilled" ? qRes.value : []);
    setQuestionSets(qsRes.status === "fulfilled" ? qsRes.value : []);

    const completedRunsCount = nextRuns.filter((r) => r.status === "completed").length;
    const factsList = factsRes.status === "fulfilled" ? factsRes.value : [];
    const assetsData = assetsRes.status === "fulfilled" ? assetsRes.value : null;
    const dirData = dirRes.status === "fulfilled" ? dirRes.value : null;
    const actionsData = actionsRes.status === "fulfilled" ? actionsRes.value : null;

    setProgress({
      hasRuns: completedRunsCount > 0,
      hasFacts: factsList.some((f) => f.status === "verified" || f.status === "client_signed"),
      hasAssets: (assetsData?.ready_count ?? 0) + (assetsData?.published_count ?? 0) > 0,
      hasDirectoryOnline: dirData?.status === "online" || Boolean(dirData?.initialized),
      hasActions: (actionsData?.all_actions_count ?? 0) > 0,
      hasRetest: completedRunsCount >= 2,
    });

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
      setQuestions([]);
      setQuestionSets([]);
      return;
    }
    void refreshEntities(activeWorkspaceId);
    void refreshConflict(activeWorkspaceId);
    void loadWorkspaceDashboardData(activeWorkspaceId);
  }, [activeWorkspaceId, refreshEntities, refreshConflict, loadWorkspaceDashboardData]);

  // 根据全局日期筛选过滤 runs 与 timeline
  const filteredRuns = useMemo(
    () => runs.filter((r) => isWithinDateRange(r.created_at, dateRange)),
    [runs, dateRange]
  );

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
      void loadWorkspaceDashboardData(activeWorkspaceId);
      void refreshEntities(activeWorkspaceId);
      void refreshConflict(activeWorkspaceId);
    }
  }, [activeWorkspaceId, loadWorkspaceDashboardData, refreshEntities, refreshConflict]);

  const handleOpenAdmin = (tab: AdminTabKey = "workspaces") => {
    setAdminTab(tab);
    setAdminMode(true);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleExitAdmin = () => {
    setAdminMode(false);
    reloadCurrentWorkspace();
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleNavigate = (key: NavKey) => {
    setDrillState(null);
    setCostConfirmOpen(false);
    setQuickDiagOpen(false);
    setActiveKey(key);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleDrill = (code: DrillMetricCode) => {
    setCostConfirmOpen(false);
    setQuickDiagOpen(false);
    setDrillState({ code, backKey: activeKey });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const currentNav = findNavItem(activeKey);
  const activeChannelCount = channels.filter((c) => c.is_active).length;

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
      {adminMode ? (
        <AdminBackendView
          activeTab={adminTab}
          onSelectTab={setAdminTab}
          onExitAdmin={handleExitAdmin}
          tokens={tokens}
          workspaces={workspaces}
          activeWorkspace={activeWorkspace}
          industryPacks={industryPacks}
          entities={entities}
          loadingEntities={loadingEntities}
          conflictResult={conflictResult}
          factConfig={health?.fact_config}
          questionConfig={health?.question_config}
          onSelectWorkspace={(id) => setActiveWorkspaceId(id)}
          onRefreshWorkspaces={refreshWorkspaces}
          onRefreshEntities={refreshEntities}
          onRefreshConflict={refreshConflict}
        />
      ) : (
        <div className="geo-app">
          <aside className="geo-sidebar" aria-label="功能导航">
            <div className="sb-brand">
              <p className="sb-title">
                <span className="sb-mark">G</span>GEO 工作台
              </p>
              <p className="sb-sub">工业 B2B · 蓝海获客智能平台</p>
            </div>

            <div className="sb-proj-box">
              <span className="sb-proj-label">当前客户工作区（多租户隔离）</span>
              <select
                className="sb-proj-select"
                value={activeWorkspaceId ?? ""}
                onChange={(e) => setActiveWorkspaceId(e.target.value || null)}
              >
                {workspaces.length === 0 ? (
                  <option value="">暂无工作区（请点一键诊断或后台新建）</option>
                ) : (
                  workspaces.map((ws) => (
                    <option key={ws.id} value={ws.id}>
                      {ws.name}
                      {ws.is_exclusive ? "（排他）" : ""}
                    </option>
                  ))
                )}
              </select>
            </div>

            <nav className="geo-nav">
              {NAV_GROUPS.map((group) => (
                <div key={group.id} className="nav-group">
                  <div className="nav-label">
                    {group.label} <span className="gno">{group.code}</span>
                  </div>
                  {group.items.map((item) => {
                    const isActive = !drillState && activeKey === item.key;
                    const countBadge =
                      item.key === "diagnosis" && hallucinations.length > 0
                        ? hallucinations.length
                        : null;
                    return (
                      <button
                        key={item.key}
                        type="button"
                        className={`nav-item ${isActive ? "active" : ""}`}
                        onClick={() => handleNavigate(item.key)}
                      >
                        <span className="ic-box">{NAV_ICONS[item.key]}</span>
                        <span className="nav-txt">{item.label}</span>
                        {item.phase2 && <span className="nav-p2">二期</span>}
                        {countBadge !== null && <span className="nav-count">{countBadge}</span>}
                      </button>
                    );
                  })}
                </div>
              ))}
            </nav>

            <div className="sb-foot">
              <div className="status-card">
                <div className="row">
                  <span className={`pulse ${health ? "" : "err"}`} />
                  {health
                    ? `后端在线 · 启用通道 ${activeChannelCount} 个`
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
                <span>{activeWorkspace?.name ?? "GEO 工作台"}</span>
                <span className="sep">/</span>
                {drillState ? (
                  <>
                    <button
                      type="button"
                      className="crumb-btn"
                      onClick={() => setDrillState(null)}
                    >
                      {findNavItem(drillState.backKey).label}
                    </button>
                    <span className="sep">/</span>
                    <b>口径与原始证据</b>
                  </>
                ) : (
                  <b>{currentNav.label}</b>
                )}
              </div>

              <div className="top-right">
                <select
                  aria-label="选择日期范围"
                  className="sb-proj-select"
                  style={{ width: 112, padding: "5px 8px", fontSize: 13 }}
                  value={dateRange}
                  onChange={(e) => setDateRange(e.target.value as DateRangeKey)}
                >
                  {DATE_RANGE_OPTIONS.map((opt) => (
                    <option key={opt.key} value={opt.key}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="geo-btn sm"
                  onClick={() => {
                    setCostConfirmOpen(false);
                    setQuickDiagOpen((v) => !v);
                  }}
                >
                  ⚡ 一键诊断
                </button>
                <button
                  type="button"
                  className="geo-btn sm"
                  onClick={() => {
                    void fetchAllInitial();
                    reloadCurrentWorkspace();
                  }}
                >
                  刷新
                </button>
                <button
                  type="button"
                  className="geo-btn sm primary"
                  onClick={() => handleOpenAdmin("workspaces")}
                >
                  ⚙ 管理员后台
                </button>
              </div>
            </header>

            <main className="geo-main">
              {errorMsg && (
                <div className="notice-box danger">
                  <strong>尚未连接到本地后端服务：</strong>
                  {errorMsg}。请确认已运行本地后端（如 <code>.\dev_start.ps1</code>）。
                </div>
              )}

              <QuickDiagnosisPanel
                visible={quickDiagOpen}
                workspaces={workspaces}
                activeWorkspace={activeWorkspace}
                industryPacks={industryPacks}
                hasCompletedRuns={progress.hasRuns}
                onClose={() => setQuickDiagOpen(false)}
                onCompleted={(wsId) => {
                  void refreshWorkspaces(wsId);
                  void loadWorkspaceDashboardData(wsId);
                }}
                onOpenCostConfirm={() => setCostConfirmOpen(true)}
              />

              <InlineCostConfirm
                visible={costConfirmOpen}
                workspaceId={activeWorkspaceId}
                workspaceName={activeWorkspace?.name ?? "未选择"}
                questionSets={questionSets}
                channels={channels}
                onClose={() => setCostConfirmOpen(false)}
                onCompleted={reloadCurrentWorkspace}
              />

              {drillState ? (
                <EvidenceDetailView
                  metricCode={drillState.code}
                  backLabel={findNavItem(drillState.backKey).label}
                  onBack={() => setDrillState(null)}
                  overview={overview}
                  runDetail={runDetail}
                  hallucinations={hallucinations}
                />
              ) : activeKey === "workspace" ? (
                <OverviewPage
                  workspace={activeWorkspace}
                  overview={overview}
                  timeline={filteredTimeline}
                  runs={filteredRuns}
                  channels={channels}
                  budget={budget}
                  expiryAlerts={expiryAlerts}
                  hallucinations={hallucinations}
                  conflictResult={conflictResult}
                  progress={progress}
                  onDrill={handleDrill}
                  onOpenCostConfirm={() => setCostConfirmOpen(true)}
                  onOpenQuickDiag={() => setQuickDiagOpen(true)}
                  onNavigate={handleNavigate}
                  onOpenAdmin={handleOpenAdmin}
                />
              ) : activeKey === "monitor" ? (
                <MonitorPage
                  runs={filteredRuns}
                  channels={channels}
                  timeline={filteredTimeline}
                  overview={overview}
                  questions={questions}
                  onOpenCostConfirm={() => setCostConfirmOpen(true)}
                  onDrill={handleDrill}
                  onNavigate={handleNavigate}
                  onOpenAdmin={handleOpenAdmin}
                />
              ) : activeKey === "diagnosis" ? (
                <DiagnosisPage
                  audits={audits}
                  hallucinations={hallucinations}
                  workspaceId={activeWorkspace?.id}
                  onDrill={handleDrill}
                  onNavigate={handleNavigate}
                  onOpenAdmin={handleOpenAdmin}
                  onOpenQuickDiag={() => setQuickDiagOpen(true)}
                  onRefreshAudits={() => activeWorkspace && void loadWorkspaceDashboardData(activeWorkspace.id)}
                />
              ) : activeKey === "directory" ? (
                <DirectorySitePage
                  workspace={activeWorkspace}
                  progress={progress}
                  onNavigate={handleNavigate}
                  onOpenAdmin={handleOpenAdmin}
                  onOpenCostConfirm={() => setCostConfirmOpen(true)}
                />
              ) : activeKey === "performance" ? (
                <PerformancePage
                  workspace={activeWorkspace}
                  runs={filteredRuns}
                  timeline={filteredTimeline}
                  onNavigate={handleNavigate}
                  onOpenAdmin={handleOpenAdmin}
                />
              ) : (
                <WorkbenchSubPages
                  pageKey={activeKey}
                  workspaces={workspaces}
                  workspace={activeWorkspace}
                  industryPacks={industryPacks}
                  entities={entities}
                  conflictResult={conflictResult}
                  overview={overview}
                  channels={channels}
                  runs={filteredRuns}
                  questions={questions}
                  questionSets={questionSets}
                  audits={audits}
                  hallucinations={hallucinations}
                  onNavigate={handleNavigate}
                  onDrill={handleDrill}
                  onOpenAdmin={handleOpenAdmin}
                  onOpenCostConfirm={() => setCostConfirmOpen(true)}
                />
              )}
            </main>

            <footer className="site-foot">
              <span>
                {health?.app_name ?? "GEO 智能工作台"} v{health?.version ?? "0.1.0"}
              </span>
              <span>前后台分离 · 真实数据 · 原始回答只增不改</span>
            </footer>
          </div>
        </div>
      )}
    </ConfigProvider>
  );
};
