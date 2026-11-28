import React, { useEffect, useMemo, useState } from "react";
import {
  WORKBENCH_NAV_GROUPS,
  ViewMode,
  WorkbenchPageKey,
  findNavItem,
} from "./config/navigationConfig";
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
  runFullDiagnosisApi,
} from "./services/workbenchApi";

export const App: React.FC = () => {
  const clientToken = useMemo(() => {
    const params = new URLSearchParams(window.location.search);
    return (params.get("client_token") || "").trim();
  }, []);
  const isClientPortal = Boolean(clientToken);

  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [selectedWsId, setSelectedWsId] = useState<string>(clientToken || "");
  // V6 强制启动入口：默认直接进入「GEO 实战工作台 · 首页」，绝不默认进大厅！
  const [viewMode, setViewMode] = useState<ViewMode>("workbench");
  const [activePage, setActivePage] = useState<WorkbenchPageKey>("home");
  const [health, setHealth] = useState<SystemHealthData | null>(null);
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [toastMsg, setToastMsg] = useState("");
  const [contentSeed, setContentSeed] = useState<{ topic?: string; weakness?: string }>({});

  // 新建一键全网诊断表单状态
  const [newCompany, setNewCompany] = useState("");
  const [newWebsite, setNewWebsite] = useState("");
  const [newProducts, setNewProducts] = useState("");
  const [newIndustry, setNewIndustry] = useState("");
  const [creating, setCreating] = useState(false);
  const [createErr, setCreateErr] = useState("");

  function notify(msg: string) {
    setToastMsg(msg);
    window.setTimeout(() => {
      setToastMsg((prev) => (prev === msg ? "" : prev));
    }, 4500);
  }

  async function refreshWorkspaces() {
    try {
      const list = await fetchWorkspacesList();
      setWorkspaces(list);
      if (isClientPortal) {
        setSelectedWsId(clientToken);
      } else if (list.length > 0 && !list.some((w) => w.id === selectedWsId)) {
        // 优先选中已有完整诊断数据的企业（如森大硅藻土），否则选第一家
        const preferred =
          list.find((w) => Boolean((w.whitelabel_config || {}).latest_full_diagnosis)) || list[0];
        setSelectedWsId(preferred.id);
      } else if (list.length === 0) {
        setSelectedWsId("");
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
    return Object.values(health.engines_health).filter((e) => e && e.status === "online").length;
  }, [health]);

  const visibleNavGroups = useMemo(() => {
    if (!isClientPortal) return WORKBENCH_NAV_GROUPS;
    return WORKBENCH_NAV_GROUPS.map((g) => ({
      ...g,
      items: g.items.filter((it) => it.clientVisible),
    })).filter((g) => g.items.length > 0);
  }, [isClientPortal]);

  function handleJump(page: WorkbenchPageKey, ctx?: { topic?: string; weakness?: string; focusPlatform?: string }) {
    if (ctx) setContentSeed({ topic: ctx.topic, weakness: ctx.weakness });
    setViewMode("workbench");
    setActivePage(page);
  }

  async function handleCreateDiagnosis(e: React.FormEvent) {
    e.preventDefault();
    if (!newCompany.trim()) {
      setCreateErr("请填写企业名称");
      return;
    }
    setCreating(true);
    setCreateErr("");
    try {
      const prods = newProducts
        .split(/[,，、\n]/)
        .map((s) => s.trim())
        .filter(Boolean);
      const summary = await runFullDiagnosisApi({
        company_name: newCompany.trim(),
        website_url: newWebsite.trim(),
        main_products: prods.length > 0 ? prods : undefined,
        industry_label: newIndustry.trim(),
        industry_pack: "general_b2b",
      });
      await refreshWorkspaces();
      setSelectedWsId(summary.workspace_id);
      setShowCreateModal(false);
      setNewCompany("");
      setNewWebsite("");
      setNewProducts("");
      setNewIndustry("");
      setViewMode("workbench");
      setActivePage("home");
      notify(
        `已完成「${summary.company_name}」免容器免费深度诊断：深爬官网 ${summary.stats.crawled_pages} 页，检出 ${summary.stats.platforms_covered} 个公开平台，识别同行 ${summary.competitors.length} 家！`
      );
    } catch (err) {
      setCreateErr(err instanceof Error ? err.message : "全网诊断采集失败");
    } finally {
      setCreating(false);
    }
  }

  const showSidebar = viewMode === "workbench" && Boolean(currentWorkspace);
  const currentNav = findNavItem(activePage);

  return (
    <div className={`app ${showSidebar ? "" : "no-sidebar"}`}>
      {/* 左侧固定浅色商务导航栏 */}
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
                <>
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
                  <button
                    className="btn sm primary"
                    style={{ width: "100%", marginTop: 8 }}
                    onClick={() => setShowCreateModal(true)}
                  >
                    + 新建企业全网诊断
                  </button>
                </>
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

          {/* 底部实时采集引擎状态灯 */}
          <div className="sb-foot">
            <div className="status-card">
              <div className="row">
                <span className={`pulse ${enginesOnlineCount >= 3 ? "" : "warn"}`} />
                <span>采集引擎：{enginesOnlineCount} 项在线</span>
              </div>
              <div>
                原生多引擎搜索：
                {health?.engines_health?.direct_web_searcher?.status === "online" ? "🟢 常驻在线" : "🟠 检测中"}
              </div>
              <div>
                深爬/净化：{health?.engines_health?.crawl4ai?.status === "online" ? "🟢" : "🟠"} /{" "}
                {health?.engines_health?.trafilatura?.status === "online" ? "🟢" : "🟠"} ｜ OCR：
                {health?.engines_health?.document_parser?.status === "online" ? "🟢" : "🟠"}
              </div>
            </div>
          </div>
        </aside>
      )}

      {/* 右侧主区域 */}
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
                ? "客户老板诊断书预览"
                : viewMode === "admin"
                ? "系统管理后台"
                : currentNav.label}
            </span>
          </div>

          <div className="top-right">
            {!isClientPortal && (
              <button className="btn sm primary" onClick={() => setShowCreateModal(true)}>
                ⚡ 新建一键全网诊断
              </button>
            )}
            <span className="plugin-pill">
              <i /> 🧩 浏览器采集助手就绪
            </span>
            <div className="mode-switcher">
              <button
                className={`mode-btn ${viewMode === "workbench" ? "active" : ""}`}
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
                  ⚙️ 系统管理后台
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
              onJumpToPage={(page) => handleJump(page)}
            />
          )}

          {viewMode === "workbench" && !currentWorkspace && (
            <div className="card" style={{ maxWidth: 680, margin: "40px auto" }}>
              <div className="card-head">
                <div>
                  <h2>👋 欢迎使用 GEO 获客实战工作台</h2>
                  <p className="sub">当前尚未建档任何企业，输入第一家企业名称与官网即可 10 秒免费深爬开启全网诊断！</p>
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

      {/* 全局新建一键全网深度诊断弹窗 */}
      {showCreateModal && (
        <div className="modal-mask" onClick={() => setShowCreateModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>⚡ 新建一键全网免费深度诊断</h3>
              <button className="btn sm" onClick={() => setShowCreateModal(false)}>
                关闭
              </button>
            </div>
            <form onSubmit={(e) => void handleCreateDiagnosis(e)}>
              <div className="modal-body">
                <div className="notice ok">
                  🟢 免 Docker 免费深爬模式：自动深爬官网 15~25 个核心内页、直连多引擎探测全网 25+ 平台、挖掘真实同行与引用信源，<b>0 付费 AI API 费用</b>！
                </div>
                {createErr && <div className="notice danger">{createErr}</div>}
                <div className="field">
                  <label>企业名称（必填）</label>
                  <input
                    className="input"
                    required
                    placeholder="例如：东莞市森大硅藻土材料有限公司"
                    value={newCompany}
                    onChange={(e) => setNewCompany(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>企业官网网址（选填，填写后自动顺着导航深爬内页提取资料）</label>
                  <input
                    className="input"
                    placeholder="例如：http://chinagzt.com"
                    value={newWebsite}
                    onChange={(e) => setNewWebsite(e.target.value)}
                  />
                </div>
                <div className="grid2">
                  <div className="field">
                    <label>主营产品词（逗号分隔）</label>
                    <input
                      className="input"
                      placeholder="例如：硅藻土助滤剂, 硅藻土填料"
                      value={newProducts}
                      onChange={(e) => setNewProducts(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>所属细分行业（选填，支持任意行业）</label>
                    <input
                      className="input"
                      placeholder="例如：工业过滤材料 / 精密机械"
                      value={newIndustry}
                      onChange={(e) => setNewIndustry(e.target.value)}
                    />
                  </div>
                </div>
              </div>
              <div className="modal-foot">
                <button type="button" className="btn" onClick={() => setShowCreateModal(false)}>
                  取消
                </button>
                <button type="submit" className="btn primary" disabled={creating}>
                  {creating ? "正在免费深爬官网与全网平台..." : "⚡ 立即启动免费深度诊断"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      <div className={`toast ${toastMsg ? "on" : ""}`}>{toastMsg}</div>
    </div>
  );
};
