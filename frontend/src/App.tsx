import React, { useEffect, useMemo, useState } from "react";
import {
  WORKBENCH_NAV_GROUPS,
  ViewMode,
  WorkbenchPageKey,
  findNavItem,
} from "./config/navigationConfig";
import { ArchiveHallPage } from "./pages/ArchiveHallPage";
import { BossReportView } from "./pages/BossReportView";
import { SystemAdminPage } from "./pages/SystemAdminPage";
import {
  AuditPage,
  CompanyBrainPage,
  HomeOverviewPage,
  KeywordsPage,
  RadarPage,
} from "./pages/WorkbenchPagesA";
import {
  CompetitorsPage,
  ContentWorkshopPage,
  MonitorPage,
  ResultsAndReportPage,
  SubsiteAndLedgerPage,
} from "./pages/WorkbenchPagesB";
import { WorkspaceItem } from "./services/workspaceApi";
import {
  FullDiagnosisSummary,
  SystemHealthData,
  fetchSystemHealth,
  fetchWorkspacesList,
} from "./services/workbenchApi";

export const App: React.FC = () => {
  const clientToken = useMemo(() => {
    const params = new URLSearchParams(window.location.search);
    return (params.get("client_token") || "").trim();
  }, []);
  const isClientPortal = Boolean(clientToken);

  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [selectedWsId, setSelectedWsId] = useState<string>(clientToken || "");
  const [viewMode, setViewMode] = useState<ViewMode>(isClientPortal ? "workbench" : "hall");
  const [activePage, setActivePage] = useState<WorkbenchPageKey>("home");
  const [health, setHealth] = useState<SystemHealthData | null>(null);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [toastMsg, setToastMsg] = useState("");
  const [contentSeed, setContentSeed] = useState<{ topic?: string; weakness?: string }>({});

  function notify(msg: string) {
    setToastMsg(msg);
    window.setTimeout(() => {
      setToastMsg((prev) => (prev === msg ? "" : prev));
    }, 4200);
  }

  async function refreshWorkspaces() {
    try {
      const list = await fetchWorkspacesList();
      setWorkspaces(list);
      if (isClientPortal) {
        setSelectedWsId(clientToken);
      } else if (!selectedWsId && list.length > 0) {
        setSelectedWsId(list[0].id);
      }
    } catch {
      // backend offline handled gracefully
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
    () => workspaces.find((w) => w.id === selectedWsId) || workspaces[0] || null,
    [workspaces, selectedWsId]
  );

  const currentDiagnosis = useMemo(() => {
    const cfg = (currentWorkspace?.whitelabel_config || {}) as Record<string, unknown>;
    return (cfg.latest_full_diagnosis as FullDiagnosisSummary | undefined) || null;
  }, [currentWorkspace]);

  const enginesOnlineCount = useMemo(() => {
    if (!health?.engines_health) return 0;
    return Object.values(health.engines_health).filter((e) => e.status === "online").length;
  }, [health]);

  const visibleNavGroups = useMemo(() => {
    if (!isClientPortal) return WORKBENCH_NAV_GROUPS;
    return WORKBENCH_NAV_GROUPS.map((g) => ({
      ...g,
      items: g.items.filter((it) => it.clientVisible),
    })).filter((g) => g.items.length > 0);
  }, [isClientPortal]);

  function handleJump(page: WorkbenchPageKey, ctx?: { topic?: string; weakness?: string }) {
    if (ctx) setContentSeed(ctx);
    setViewMode("workbench");
    setActivePage(page);
  }

  const showSidebar = viewMode === "workbench" && Boolean(currentWorkspace);
  const currentNav = findNavItem(activePage);

  return (
    <div className={`app ${showSidebar ? "" : "no-sidebar"}`}>
      {/* 左侧固定商务导航栏 */}
      {showSidebar && currentWorkspace && (
        <aside className="sidebar">
          <div className="sb-brand">
            <h2 className="sb-title">
              <span className="sb-mark">G</span>
              <span>GEO 获客实战台</span>
            </h2>
            <div className="sb-sub">
              {isClientPortal ? "企业专属 AI 获客工作台" : "诊断发现问题 · 工作台逐条解决"}
            </div>
          </div>

          {/* 当前企业快速切换器 */}
          <div className="ws-switcher">
            <div className="sb-proj">
              <div className="k">
                <span>当前服务企业</span>
                <span className="tag brand">{currentWorkspace.tier === "managed" ? "服务中" : "诊断留底"}</span>
              </div>
              {isClientPortal ? (
                <div className="v">{currentWorkspace.name}</div>
              ) : (
                <select
                  className="select"
                  style={{ marginTop: 4, fontWeight: 700, color: "var(--brand)" }}
                  value={currentWorkspace.id}
                  onChange={(e) => setSelectedWsId(e.target.value)}
                >
                  {workspaces.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name}
                    </option>
                  ))}
                </select>
              )}
              {!isClientPortal && (
                <button
                  className="btn sm"
                  style={{ width: "100%", marginTop: 8 }}
                  onClick={() => setViewMode("hall")}
                >
                  🗂️ 返回全部企业档案大厅
                </button>
              )}
            </div>
          </div>

          {/* 5 大分组 · 10 个纯干活实操子页 */}
          <nav className="nav">
            {visibleNavGroups.map((group) => (
              <div key={group.no} className="nav-group">
                <div className="nav-label">
                  <span className="gno">{group.no}</span>
                  <span>{group.label}</span>
                </div>
                {group.items.map((item) => {
                  const isAct = activePage === item.key;
                  const badge =
                    item.key === "audit"
                      ? currentDiagnosis?.platform_probe?.blank_count || 0
                      : item.key === "competitors"
                      ? currentDiagnosis?.competitors?.length || 0
                      : 0;
                  return (
                    <button
                      key={item.key}
                      className={`nav-item ${isAct ? "active" : ""}`}
                      onClick={() => setActivePage(item.key)}
                    >
                      <span className="ic-box">{item.icon}</span>
                      <span className="nav-txt">{item.label}</span>
                      {badge > 0 && <span className={`count ${item.key === "audit" ? "warn" : ""}`}>{badge}</span>}
                    </button>
                  );
                })}
              </div>
            ))}
          </nav>

          {/* 底部实时采集引擎状态灯（真实绑定 /api/v1/health） */}
          <div className="sb-foot">
            <div className="status-card">
              <div className="row">
                <span className={`pulse ${enginesOnlineCount >= 2 ? "" : "warn"}`} />
                <span>开源采集引擎：{enginesOnlineCount} / 5 在线</span>
              </div>
              <div>
                网页深爬：{health?.engines_health?.crawl4ai?.status === "online" ? "🟢 在线" : "🟠 离线"} ｜ 文档识别：
                {health?.engines_health?.document_parser?.status === "online" ? "🟢 在线" : "🟠 离线"}
              </div>
              <div>
                聚合搜索：{health?.engines_health?.searxng?.status === "online" ? "🟢 在线" : "🟡 未启动容器"}
              </div>
            </div>
          </div>
        </aside>
      )}

      {/* 右侧主区域 */}
      <div className="main-wrap">
        <header className="topbar">
          <div className="crumb">
            {!isClientPortal && (
              <>
                <button className="btn ghost sm" onClick={() => setViewMode("hall")}>
                  企业档案大厅
                </button>
                <span className="sep">/</span>
              </>
            )}
            {currentWorkspace && (
              <>
                <b>{currentWorkspace.name}</b>
                <span className="sep">/</span>
              </>
            )}
            <span>
              {viewMode === "hall"
                ? "全部企业诊断档案"
                : viewMode === "boss_report"
                ? "客户老板诊断书预览"
                : viewMode === "admin"
                ? "系统后台配置"
                : currentNav.label}
            </span>
          </div>

          <div className="top-right">
            {!isClientPortal && (
              <button
                className="btn sm primary"
                onClick={() => {
                  setViewMode("hall");
                  setShowCreateModal(true);
                }}
              >
                ⚡ 新建一键全网诊断
              </button>
            )}
            <span className="plugin-pill">
              <i /> 🧩 浏览器采集助手就绪
            </span>
            <div className="mode-switcher">
              <button
                className={`mode-btn ${viewMode === "workbench" ? "active" : ""}`}
                disabled={!currentWorkspace}
                onClick={() => setViewMode("workbench")}
              >
                🛠️ 实战解决工作台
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
                  ⚙️ 系统后台配置
                </button>
              )}
            </div>
          </div>
        </header>

        <main>
          {viewMode === "hall" && !isClientPortal && (
            <ArchiveHallPage
              workspaces={workspaces}
              onRefreshWorkspaces={refreshWorkspaces}
              onEnterWorkbench={(id) => {
                setSelectedWsId(id);
                setActivePage("home");
                setViewMode("workbench");
              }}
              onOpenBossReport={(id) => {
                setSelectedWsId(id);
                setViewMode("boss_report");
              }}
              onNotify={notify}
              showCreateModal={showCreateModal}
              onCloseCreateModal={() => setShowCreateModal(false)}
              onOpenCreateModal={() => setShowCreateModal(true)}
            />
          )}

          {viewMode === "admin" && !isClientPortal && (
            <SystemAdminPage health={health} onRefreshHealth={refreshHealth} onNotify={notify} />
          )}

          {viewMode === "boss_report" && currentWorkspace && (
            <BossReportView
              workspace={currentWorkspace}
              diagnosis={currentDiagnosis}
              onJumpToPage={(page) => handleJump(page)}
            />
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
                />
              )}
              {activePage === "subsite" && (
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
            </>
          )}
        </main>
      </div>

      {/* 底部操作反馈条（仅响应真实后端接口结果） */}
      <div className={`toast ${toastMsg ? "on" : ""}`}>{toastMsg}</div>
    </div>
  );
};
