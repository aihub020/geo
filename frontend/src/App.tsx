import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ConfigProvider } from "antd";
import {
  AppstoreOutlined,
  AuditOutlined,
  CompassOutlined,
  DatabaseOutlined,
  FileSearchOutlined,
  FileTextOutlined,
  FundProjectionScreenOutlined,
  GlobalOutlined,
  LineChartOutlined,
  MessageOutlined,
  RadarChartOutlined,
  SafetyCertificateOutlined,
  TagsOutlined,
} from "@ant-design/icons";
import type { FactConfigMeta } from "./components/FactsWorkbench";
import { InlineCostConfirm } from "./components/ui/InlineCostConfirm";
import { QuickDiagnosisPanel } from "./components/ui/QuickDiagnosisPanel";
import { API_ENDPOINTS, REQUEST_CONFIG } from "./config/apiConfig";
import {
  AdminTabKey,
  DATE_RANGE_OPTIONS,
  DateRangeKey,
  NAV_GROUPS,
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
import { BossReportPage } from "./pages/BossReportPage";
import { OaHomePage } from "./pages/OaHomePage";
import { OaWorkspacePages } from "./pages/OaWorkspacePages";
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
  OaHomeData,
  fetchMetricsOverview,
  fetchMetricsTimeline,
  fetchOaHome,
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
  home: <AppstoreOutlined />,
  brain: <DatabaseOutlined />,
  radar: <RadarChartOutlined />,
  keywords: <TagsOutlined />,
  audit: <FileSearchOutlined />,
  monitor: <SafetyCertificateOutlined />,
  competitors: <FundProjectionScreenOutlined />,
  inquiries: <MessageOutlined />,
  content: <FileTextOutlined />,
  subsite: <GlobalOutlined />,
  sales: <AuditOutlined />,
  results: <LineChartOutlined />,
  reports: <CompassOutlined />,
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
  const [viewMode, setViewMode] = useState<ViewMode>("oa");
  const [adminTab, setAdminTab] = useState<AdminTabKey>("tenants");
  const [activeKey, setActiveKey] = useState<NavKey>("home");
  const [dateRange, setDateRange] = useState<DateRangeKey>("all");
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
  const [oaHome, setOaHome] = useState<OaHomeData | null>(null);
  const [overview, setOverview] = useState<MetricsOverviewResult | null>(null);
  const [timeline, setTimeline] = useState<MetricsTimelineResult | null>(null);
  const [runDetail, setRunDetail] = useState<RunDetailResult | null>(null);
  const [hallucinations, setHallucinations] = useState<HallucinationRiskItem[]>([]);
  const [audits, setAudits] = useState<AuditOverviewResult | null>(null);
  const [questions, setQuestions] = useState<QuestionItem[]>([]);
  const [questionSets, setQuestionSets] = useState<QuestionSetItem[]>([]);
  const [hasCompletedRuns, setHasCompletedRuns] = useState<boolean>(false);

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
      oaHomeRes,
      runsRes,
      budgetRes,
      overviewRes,
      timelineRes,
      halluRes,
      auditsRes,
      qRes,
      qsRes,
    ] = await Promise.allSettled([
      fetchOaHome(workspaceId),
      fetchRuns(workspaceId),
      fetchBudgetSummary(workspaceId),
      fetchMetricsOverview(workspaceId),
      fetchMetricsTimeline(workspaceId),
      fetchHallucinations(workspaceId),
      fetchAudits(workspaceId),
      fetchQuestions(workspaceId),
      fetchQuestionSets(workspaceId),
    ]);

    setOaHome(oaHomeRes.status === "fulfilled" ? oaHomeRes.value : null);
    const nextRuns = runsRes.status === "fulfilled" ? runsRes.value : [];
    setRuns(nextRuns);
    setHasCompletedRuns(nextRuns.some((r) => r.status === "completed"));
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
      setOaHome(null);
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

  const handleNavigate = (key: NavKey) => {
    setViewMode("oa");
    setCostConfirmOpen(false);
    setQuickDiagOpen(false);
    setActiveKey(key);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleSwitchMode = (mode: ViewMode) => {
    setViewMode(mode);
    if (mode !== "admin") {
      reloadCurrentWorkspace();
    }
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
      {viewMode === "admin" ? (
        <AdminBackendView
          activeTab={adminTab}
          onSelectTab={setAdminTab}
          onExitAdmin={() => handleSwitchMode("oa")}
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
        <div
          className="geo-app"
          style={viewMode === "boss" ? { gridTemplateColumns: "minmax(0, 1fr)" } : undefined}
        >
          {viewMode === "oa" && (
            <aside className="geo-sidebar" aria-label="功能导航">
              <div className="sb-brand">
                <p className="sb-title">
                  <span className="sb-mark">G</span>工业获客工作台
                </p>
                <p className="sb-sub">全渠道获客 · AI 抢单 · 蓝海 OA</p>
              </div>

              <div className="sb-proj-box">
                <span className="sb-proj-label">
                  当前服务企业（{oaHome?.enabled_channels?.length ?? 9}/9 渠道已开）
                </span>
                <select
                  className="sb-proj-select"
                  value={activeWorkspaceId ?? ""}
                  onChange={(e) => setActiveWorkspaceId(e.target.value || null)}
                >
                  {workspaces.length === 0 ? (
                    <option value="">暂无企业（请点一键诊断或去超管新建）</option>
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
                      <span>
                        <span className="gno">{group.code}</span> {group.label}
                      </span>
                      {group.subLabel && (
                        <span style={{ fontWeight: 400, fontSize: 11, marginLeft: "auto" }}>
                          {group.subLabel}
                        </span>
                      )}
                    </div>
                    {group.items.map((item) => {
                      const isActive = activeKey === item.key;
                      const countBadge =
                        item.key === "monitor" && hallucinations.length > 0
                          ? hallucinations.length
                          : item.key === "home" && oaHome
                            ? oaHome.weekly_todos.filter((t) => !t.done).length || null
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
                      ? `后端在线 · 通道 ${activeChannelCount} 个`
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
          )}

          <div className="main-wrap">
            <header className="geo-topbar">
              <div className="crumb">
                <span>{activeWorkspace?.name ?? "工作台"}</span>
                <span className="sep">/</span>
                <b>{viewMode === "boss" ? "老板体检报告预览" : currentNav.label}</b>
              </div>

              <div className="top-right">
                {viewMode === "oa" && (
                  <>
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
                    <button
                      type="button"
                      className="geo-btn sm"
                      onClick={() => {
                        setCostConfirmOpen(false);
                        setQuickDiagOpen((v) => !v);
                      }}
                    >
                      ⚡ 一键建档诊断
                    </button>
                  </>
                )}

                <div className="mode-switcher" role="tablist" aria-label="界面视角切换">
                  <button
                    type="button"
                    className={`mode-btn ${viewMode === "oa" ? "active" : ""}`}
                    onClick={() => handleSwitchMode("oa")}
                  >
                    📋 员工 OA 前台
                  </button>
                  <button
                    type="button"
                    className={`mode-btn ${viewMode === "boss" ? "active" : ""}`}
                    onClick={() => handleSwitchMode("boss")}
                  >
                    📊 老板体检报告
                  </button>
                  <button
                    type="button"
                    className="mode-btn"
                    onClick={() => {
                      setAdminTab("tenants");
                      handleSwitchMode("admin");
                    }}
                  >
                    ⚙️ 超管后台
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

              <QuickDiagnosisPanel
                visible={quickDiagOpen}
                workspaces={workspaces}
                activeWorkspace={activeWorkspace}
                industryPacks={industryPacks}
                hasCompletedRuns={hasCompletedRuns}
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

              {viewMode === "boss" ? (
                <BossReportPage
                  workspace={activeWorkspace}
                  oaHome={oaHome}
                  overview={overview}
                  runDetail={runDetail}
                  audits={audits}
                  hallucinations={hallucinations}
                  questions={questions}
                  onSwitchMode={handleSwitchMode}
                />
              ) : activeKey === "home" ? (
                <OaHomePage
                  workspace={activeWorkspace}
                  oaHome={oaHome}
                  onNavigate={handleNavigate}
                  onSwitchMode={handleSwitchMode}
                  onOpenQuickDiag={() => setQuickDiagOpen(true)}
                />
              ) : (
                <OaWorkspacePages
                  pageKey={activeKey}
                  tokens={tokens}
                  workspace={activeWorkspace}
                  industryPacks={industryPacks}
                  oaHome={oaHome}
                  overview={overview}
                  timeline={filteredTimeline}
                  runs={filteredRuns}
                  audits={audits}
                  hallucinations={hallucinations}
                  factConfig={health?.fact_config}
                  questionConfig={health?.question_config}
                  onNavigate={handleNavigate}
                  onSwitchMode={handleSwitchMode}
                  onReloadWorkspace={reloadCurrentWorkspace}
                />
              )}
            </main>

            <footer className="site-foot">
              <span>{health?.app_name ?? "工业 B2B GEO 智能工作台"}</span>
              <span>OA 协同前台 · 老板 3 屏沙盘 · 超管控制塔（全链路真实联通）</span>
            </footer>
          </div>
        </div>
      )}
    </ConfigProvider>
  );
};
