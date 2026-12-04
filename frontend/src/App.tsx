import React, { useEffect, useMemo, useState } from "react";
import {
  WORKBENCH_NAV_GROUPS,
  ViewMode,
  WorkbenchPageKey,
  findNavItem,
  readInitialNavState,
  syncNavStateToBrowser,
} from "./config/navigationConfig";
import { BossReportView } from "./pages/BossReportView";
import { HomeOverviewPage } from "./pages/HomeOverviewPage";
import { ResultsAndReportPage } from "./pages/ResultsAndReportPage";
import { SystemAdminPage } from "./pages/SystemAdminPage";
import { AuditPage } from "./pages/AuditPage";
import { CompanyBrainPage } from "./pages/CompanyBrainPage";
import { CompetitorsPage } from "./pages/CompetitorsPage";
import { ContentWorkshopPage } from "./pages/ContentWorkshopPage";
import { KeywordsPage } from "./pages/KeywordsPage";
import { MonitorPage } from "./pages/MonitorPage";
import { RadarPage } from "./pages/RadarPage";
import { SubsiteAndLedgerPage } from "./pages/SubsiteAndLedgerPage";
import { QuickDiagnosisModal } from "./components/QuickDiagnosisModal";
import { WorkbenchSidebar } from "./components/WorkbenchSidebar";
import { EnginesHealthModal } from "./components/EnginesHealthModal";
import { API_ENDPOINTS } from "./config/apiConfig";
import { requestApiJson } from "./services/apiClient";
import { WorkspaceItem } from "./services/workspaceApi";
import {
  BudgetSummaryData,
  FullDiagnosisSummary,
  SystemHealthData,
  fetchSystemHealth,
  fetchWorkspaceBudgetSummary,
  fetchWorkspacesList,
} from "./services/workbenchApi";

export const App: React.FC = () => {
  const clientToken = useMemo(() => {
    const params = new URLSearchParams(window.location.search);
    return (params.get("client_token") || "").trim();
  }, []);
  const isClientPortal = Boolean(clientToken);
  const initialNav = useMemo(() => readInitialNavState(clientToken), [clientToken]);

  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [selectedWsId, setSelectedWsId] = useState<string>(initialNav.wsId);
  const [viewMode, setViewMode] = useState<ViewMode>(initialNav.mode);
  const [activePage, setActivePage] = useState<WorkbenchPageKey>(initialNav.page);
  const [currentDiagnosis, setCurrentDiagnosis] = useState<FullDiagnosisSummary | null>(null);
  const [health, setHealth] = useState<SystemHealthData | null>(null);
  const [budgetSummary, setBudgetSummary] = useState<BudgetSummaryData | null>(null);
  const [showEnginesModal, setShowEnginesModal] = useState(false);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [toastMsg, setToastMsg] = useState("");
  const [contentSeed, setContentSeed] = useState<{ topic?: string; weakness?: string; mode?: "compose" | "rewrite" | "video3col" }>({});

  useEffect(() => {
    syncNavStateToBrowser({ selectedWsId, viewMode, activePage, isClientPortal, clientToken });
  }, [selectedWsId, viewMode, activePage, isClientPortal, clientToken]);

  function notify(msg: string) {
    setToastMsg(msg);
    window.setTimeout(() => {
      setToastMsg((prev) => (prev === msg ? "" : prev));
    }, 4500);
  }

  async function refreshWorkspaces() {
    try {
      if (isClientPortal) {
        // 客户端专属入口：严格单企业隔离，仅拉取当前 clientToken 对应企业，绝不拉全站列表或串台兜底
        const single = await requestApiJson<WorkspaceItem>(
          API_ENDPOINTS.clientPortalWorkspace(clientToken)
        );
        setWorkspaces([single]);
        setSelectedWsId(single.id);
        return;
      }
      const list = await fetchWorkspacesList();
      setWorkspaces(list);
      setSelectedWsId((prev) => {
        if (list.length === 0) return "";
        if (prev && list.some((w) => w.id === prev)) return prev;
        return list[0].id;
      });
    } catch (err) {
      if (isClientPortal) {
        setWorkspaces([]);
        setSelectedWsId("");
        notify(`客户专属端不可用：${err instanceof Error ? err.message : String(err)}`);
      }
    }
  }

  async function refreshHealth() {
    try {
      const h = await fetchSystemHealth();
      setHealth(h);
    } catch {
      setHealth(null);
    }
  }

  useEffect(() => {
    void Promise.all([refreshWorkspaces(), refreshHealth()]);
  }, []);

  const currentWorkspace = useMemo(
    () =>
      isClientPortal
        ? workspaces.find((w) => w.id === clientToken) || null
        : workspaces.find((w) => w.id === selectedWsId) || workspaces[0] || null,
    [workspaces, selectedWsId, isClientPortal, clientToken]
  );

  useEffect(() => {
    if (!currentWorkspace?.id) {
      setBudgetSummary(null);
      setCurrentDiagnosis(null);
      return;
    }
    let cancelled = false;
    void fetchWorkspaceBudgetSummary(currentWorkspace.id)
      .then((b) => {
        if (!cancelled) setBudgetSummary(b);
      })
      .catch(() => {
        if (!cancelled) setBudgetSummary(null);
      });
    void requestApiJson<FullDiagnosisSummary>(
      API_ENDPOINTS.presalesDiagnosis(currentWorkspace.id)
    )
      .then((d) => {
        if (!cancelled) setCurrentDiagnosis(d);
      })
      .catch(() => {
        if (!cancelled) setCurrentDiagnosis(null);
      });
    return () => {
      cancelled = true;
    };
  }, [currentWorkspace?.id]);

  const coreEngineEntries = useMemo(() => {
    const eh = health?.engines_health;
    if (!eh) return [];
    return [
      { key: "llm_gateway", label: "大模型联网网关", status: eh.llm_gateway?.status || "offline" },
      { key: "searxng", label: "公开搜索引擎", status: eh.searxng?.status || "offline" },
      { key: "crawl4ai", label: "网页深度采集", status: eh.crawl4ai?.status || "offline" },
      { key: "document_parser", label: "画册图文识别", status: eh.document_parser?.status || "offline" },
      { key: "changedetection", label: "同行改版监控", status: eh.changedetection?.status || "offline" },
      { key: "rsshub", label: "行业动态信号", status: eh.rsshub?.status || "offline" },
    ];
  }, [health]);

  const enginesOnlineCount = useMemo(
    () => coreEngineEntries.filter((e) => e.status === "online").length,
    [coreEngineEntries]
  );

  const visibleNavGroups = useMemo(() => {
    if (!isClientPortal) return WORKBENCH_NAV_GROUPS;
    return WORKBENCH_NAV_GROUPS.map((g) => ({
      ...g,
      items: g.items.filter((it) => it.clientVisible),
    })).filter((g) => g.items.length > 0);
  }, [isClientPortal]);

  function handleJump(page: WorkbenchPageKey, ctx?: { topic?: string; weakness?: string; focusPlatform?: string; mode?: "compose" | "rewrite" | "video3col" }) {
    if (ctx) setContentSeed({ topic: ctx.topic, weakness: ctx.weakness, mode: ctx.mode });
    setViewMode("workbench");
    setActivePage(page);
  }

  async function handleDiagnosisSuccess(summary: FullDiagnosisSummary) {
    setSelectedWsId(summary.workspace_id);
    setCurrentDiagnosis(summary);
    await refreshWorkspaces();
    setShowCreateModal(false);
    setViewMode("workbench");
    setActivePage("reports");
    const probe = summary.ai_probe;
    const probeNote = probe?.ran
      ? `；已用「${probe.channel_name || "联网通道"}」实测 ${probe.question_count || 0} 个客户问题`
      : "；本轮未跑 AI 实测，报告会如实标注这部分缺口";
    notify(
      `已生成「${summary.company_name}」一键 AI 诊断报告：采集官网 ${summary.stats.crawled_pages} 页，识别同行 ${summary.competitors.length} 家${probeNote}。`
    );
  }

  const showSidebar = viewMode === "workbench" && Boolean(currentWorkspace);
  const currentNav = findNavItem(activePage);
  const statusPillText = !health
    ? "🔴 后台未连接"
    : enginesOnlineCount >= 4
    ? `🟢 核心引擎 ${enginesOnlineCount}/6 在线`
    : `🟠 核心引擎 ${enginesOnlineCount}/6 在线`;

  return (
    <div className={`app ${showSidebar ? "" : "no-sidebar"}`}>
      {showSidebar && currentWorkspace && (
        <WorkbenchSidebar
          isClientPortal={isClientPortal}
          workspaces={workspaces}
          currentWorkspace={currentWorkspace}
          currentDiagnosis={currentDiagnosis}
          visibleNavGroups={visibleNavGroups}
          activePage={activePage}
          health={health}
          enginesOnlineCount={enginesOnlineCount}
          budgetSummary={budgetSummary}
          onSelectWorkspace={setSelectedWsId}
          onSelectPage={setActivePage}
          onOpenEnginesModal={() => setShowEnginesModal(true)}
        />
      )}

      <div className="main-wrap">
        <header className="topbar">
          <div className="crumb">
            {currentWorkspace ? (
              <>
                <b>{currentWorkspace.name}</b>
                <span className="sep">/</span>
              </>
            ) : (
              <>
                <b>GEO 获客实战工作台</b>
                <span className="sep">/</span>
              </>
            )}
            <span>
              {viewMode === "boss_report"
                ? "11. 一键 AI 诊断与月报"
                : viewMode === "admin"
                ? "⚙️ 系统管理总后台"
                : currentNav.label}
            </span>
          </div>

          <div className="top-right">
            {!isClientPortal && (
              <button className="btn sm primary" onClick={() => setShowCreateModal(true)}>
                ⚡ 一键 AI 诊断
              </button>
            )}
            <button
              type="button"
              className="plugin-pill"
              style={{ cursor: "pointer" }}
              onClick={() => setShowEnginesModal(true)}
              title="点击查看实时引擎状态明细"
            >
              <i /> {statusPillText}
            </button>
            <div className="mode-switcher">
              <button
                className={`mode-btn ${viewMode === "workbench" ? "active" : ""}`}
                onClick={() => setViewMode("workbench")}
              >
                🛠️ 实战工作台
              </button>
              <button
                className={`mode-btn ${viewMode === "boss_report" ? "active" : ""}`}
                disabled={!currentWorkspace}
                onClick={() => setViewMode("boss_report")}
              >
                📊 客户老板诊断书
              </button>
              {!isClientPortal && (
                <button
                  className={`mode-btn ${viewMode === "admin" ? "active" : ""}`}
                  onClick={() => setViewMode("admin")}
                >
                  ⚙️ 系统管理总后台
                </button>
              )}
            </div>
          </div>
        </header>

        <main>
          {viewMode === "admin" && !isClientPortal && (
            <SystemAdminPage
              workspaces={workspaces}
              currentWorkspaceId={currentWorkspace?.id || ""}
              health={health}
              onRefreshWorkspaces={refreshWorkspaces}
              onRefreshHealth={refreshHealth}
              onEnterWorkbench={(id) => {
                setSelectedWsId(id);
                setActivePage("home");
                setViewMode("workbench");
              }}
              onOpenBossReport={(id) => {
                setSelectedWsId(id);
                setViewMode("boss_report");
              }}
              onOpenCreateModal={() => setShowCreateModal(true)}
              onNotify={notify}
            />
          )}

          {viewMode === "boss_report" && currentWorkspace && (
            <BossReportView
              workspace={currentWorkspace}
              diagnosis={currentDiagnosis}
              onRefreshWorkspace={refreshWorkspaces}
              onNotify={notify}
            />
          )}

          {viewMode === "workbench" && !currentWorkspace && (
            <div className="card" style={{ maxWidth: 680, margin: "40px auto" }}>
              <div className="card-head">
                <div>
                  <h2>👋 欢迎使用 GEO 获客实战工作台</h2>
                  <p className="sub">当前尚未建档任何企业，输入第一家企业名称与官网即可开启全网诊断！</p>
                </div>
              </div>
              <button className="btn primary" onClick={() => setShowCreateModal(true)}>
                ⚡ 立即输入第一家企业开启全网深度诊断
              </button>
            </div>
          )}

          {viewMode === "workbench" && currentWorkspace && (
            <>
              {activePage === "home" && (
                <HomeOverviewPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                />
              )}
              {activePage === "brain" && (
                <CompanyBrainPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                />
              )}
              {activePage === "keywords" && (
                <KeywordsPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                />
              )}
              {activePage === "radar" && (
                <RadarPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                />
              )}
              {activePage === "audit" && (
                <AuditPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                />
              )}
              {activePage === "monitor" && (
                <MonitorPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                />
              )}
              {activePage === "competitors" && !isClientPortal && (
                <CompetitorsPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                  initialUrl={contentSeed.topic}
                />
              )}
              {activePage === "content" && (
                <ContentWorkshopPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                  initialTopic={contentSeed.topic}
                  initialWeakness={contentSeed.weakness}
                  initialMode={contentSeed.mode}
                />
              )}
              {activePage === "execution" && (
                <SubsiteAndLedgerPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                />
              )}
              {activePage === "results" && (
                <ResultsAndReportPage
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onJump={handleJump}
                  onNotify={notify}
                  onOpenBossReport={() => setViewMode("boss_report")}
                />
              )}
              {activePage === "reports" && (
                <BossReportView
                  workspace={currentWorkspace}
                  diagnosis={currentDiagnosis}
                  onRefreshWorkspace={refreshWorkspaces}
                  onNotify={notify}
                />
              )}
            </>
          )}
        </main>
      </div>

      <EnginesHealthModal
        open={showEnginesModal}
        entries={coreEngineEntries}
        currentWorkspace={currentWorkspace}
        budgetSummary={budgetSummary}
        onClose={() => setShowEnginesModal(false)}
        onRefresh={() => {
          void refreshHealth();
          notify("已刷新核心引擎实时状态！");
        }}
      />

      <QuickDiagnosisModal
        open={showCreateModal}
        onClose={() => setShowCreateModal(false)}
        onSuccess={handleDiagnosisSuccess}
      />

      <div className={`toast ${toastMsg ? "on" : ""}`}>{toastMsg}</div>
    </div>
  );
};
