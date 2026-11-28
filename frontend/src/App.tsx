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
  BudgetSummaryData,
  FullDiagnosisSummary,
  SystemHealthData,
  fetchSystemHealth,
  fetchWorkspaceBudgetSummary,
  fetchWorkspacesList,
  runFullDiagnosisApi,
} from "./services/workbenchApi";

const NavSvgIcon: React.FC<{ name: WorkbenchPageKey }> = ({ name }) => {
  const props = { width: 15, height: 15, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  switch (name) {
    case "home":
      return <svg {...props}><path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" /><polyline points="9 22 9 12 15 12 15 22" /></svg>;
    case "brain":
      return <svg {...props}><rect x="3" y="3" width="18" height="18" rx="2" /><path d="M3 9h18M9 21V9" /></svg>;
    case "keywords":
      return <svg {...props}><circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" /></svg>;
    case "radar":
      return <svg {...props}><circle cx="12" cy="12" r="10" /><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" /></svg>;
    case "monitor":
      return <svg {...props}><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" /></svg>;
    case "audit":
      return <svg {...props}><path d="M22 12h-4l-3 9L9 3l-3 9H2" /></svg>;
    case "competitors":
      return <svg {...props}><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M23 21v-2a4 4 0 0 0-3-3.87" /><path d="M16 3.13a4 4 0 0 1 0 7.75" /></svg>;
    case "content":
      return <svg {...props}><path d="M12 20h9" /><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z" /></svg>;
    case "execution":
      return <svg {...props}><polyline points="16 18 22 12 16 6" /><polyline points="8 6 2 12 8 18" /></svg>;
    case "results":
      return <svg {...props}><polyline points="23 6 13.5 15.5 8.5 10.5 1 18" /><polyline points="17 6 23 6 23 12" /></svg>;
    case "reports":
    default:
      return <svg {...props}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><polyline points="14 2 14 8 20 8" /><line x1="16" y1="13" x2="8" y2="13" /><line x1="16" y1="17" x2="8" y2="17" /></svg>;
  }
};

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
  const [budgetSummary, setBudgetSummary] = useState<BudgetSummaryData | null>(null);
  const [showEnginesModal, setShowEnginesModal] = useState(false);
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

  useEffect(() => {
    if (!currentWorkspace?.id) {
      setBudgetSummary(null);
      return;
    }
    void fetchWorkspaceBudgetSummary(currentWorkspace.id)
      .then((b) => setBudgetSummary(b))
      .catch(() => setBudgetSummary(null));
  }, [currentWorkspace?.id]);

  const currentDiagnosis = useMemo(() => {
    const cfg = (currentWorkspace?.whitelabel_config || {}) as Record<string, unknown>;
    return (cfg.latest_full_diagnosis as FullDiagnosisSummary | undefined) || null;
  }, [currentWorkspace]);

  const coreEngineEntries = useMemo(() => {
    const eh = health?.engines_health;
    if (!eh) return [];
    return [
      { key: "llm_gateway", label: "大模型联网网关", status: eh.llm_gateway?.status || "offline" },
      { key: "searxng", label: "SearXNG 元搜索", status: eh.searxng?.status || "offline" },
      { key: "crawl4ai", label: "Crawl4AI 深爬", status: eh.crawl4ai?.status || "offline" },
      { key: "document_parser", label: "画册 OCR 识图", status: eh.document_parser?.status || "offline" },
      { key: "changedetection", label: "同行改版监控", status: eh.changedetection?.status || "offline" },
      { key: "rsshub", label: "RSSHub 行业信号", status: eh.rsshub?.status || "offline" },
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

          {/* 5 组 10 页白底圆角分组卡片导航 */}
          <nav className="nav">
            {visibleNavGroups.map((group) => (
              <div key={group.no} className="nav-group">
                <div className="nav-label">
                  <span>{group.label}</span>
                  <span className="gno">{group.no}</span>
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
                      <span className="ic-box">
                        <NavSvgIcon name={item.icon} />
                      </span>
                      <span className="nav-txt">{item.label}</span>
                      {badge > 0 && <span className={`count ${item.key === "audit" ? "warn" : ""}`}>{badge}</span>}
                    </button>
                  );
                })}
              </div>
            ))}
          </nav>

          {/* 左下角实时工具调用与预算状态卡 */}
          <div className="sb-foot">
            <button
              type="button"
              className="status-card"
              style={{ width: "100%", textAlign: "left", cursor: "pointer" }}
              onClick={() => setShowEnginesModal(true)}
              title="点击查看各核心引擎实时探活明细"
            >
              <div className="row">
                <span className={`pulse ${enginesOnlineCount >= 4 ? "" : "warn"}`} />
                <span>
                  {enginesOnlineCount >= 4 ? "🟢" : "🟠"} 核心引擎 {enginesOnlineCount}/6 在线
                </span>
                <span style={{ marginLeft: "auto", fontSize: 11, color: "var(--brand)" }}>明细 ›</span>
              </div>
              <div>
                阿里百炼联网 {health?.engines_health?.llm_gateway?.status === "online" ? "🟢" : "🔴"} ｜ SearXNG搜索{" "}
                {health?.engines_health?.searxng?.status === "online" ? "🟢" : "🔴"}
              </div>
              <div>
                Crawl4AI深爬 {health?.engines_health?.crawl4ai?.status === "online" ? "🟢" : "🔴"} ｜ 画册识图{" "}
                {health?.engines_health?.document_parser?.status === "online" ? "🟢" : "🔴"}
              </div>
              <div style={{ marginTop: 6, paddingTop: 6, borderTop: "1px dashed #e6ebf2", color: "var(--t2)", fontWeight: 600 }}>
                本月 API 实耗 ¥{(budgetSummary?.monthly_spent_cny ?? 0).toFixed(2)} / 预算 ¥
                {Math.round(Number(budgetSummary?.monthly_budget_cny ?? currentWorkspace.monthly_budget_cny ?? 0))}
              </div>
            </button>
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
                  onJumpToPage={(page) => handleJump(page)}
                />
              )}
            </>
          )}
        </main>
      </div>

      {/* 全局核心引擎实时状态明细弹窗 */}
      {showEnginesModal && (
        <div className="modal-mask" onClick={() => setShowEnginesModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>核心引擎与预算实时探活明细</h3>
              <button className="btn sm" onClick={() => setShowEnginesModal(false)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <div style={{ display: "grid", gap: 8 }}>
                {coreEngineEntries.map((item) => (
                  <div
                    key={item.key}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      padding: "10px 12px",
                      border: "1px solid var(--line)",
                      borderRadius: 10,
                    }}
                  >
                    <span style={{ fontWeight: 600 }}>{item.label}</span>
                    <span className={`tag ${item.status === "online" ? "ok" : "danger"}`}>
                      {item.status === "online" ? "🟢 在线" : "🔴 离线"}
                    </span>
                  </div>
                ))}
              </div>
              {currentWorkspace && (
                <div className="notice info" style={{ marginTop: 12, marginBottom: 0 }}>
                  当前企业本月 API 实耗 ¥{(budgetSummary?.monthly_spent_cny ?? 0).toFixed(2)} / 月度预算 ¥
                  {Math.round(Number(budgetSummary?.monthly_budget_cny ?? currentWorkspace.monthly_budget_cny ?? 0))}
                </div>
              )}
            </div>
            <div className="modal-foot">
              <button
                className="btn primary"
                onClick={() => {
                  void refreshHealth();
                  notify("已刷新核心引擎实时状态！");
                }}
              >
                立即重新探活
              </button>
            </div>
          </div>
        </div>
      )}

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
