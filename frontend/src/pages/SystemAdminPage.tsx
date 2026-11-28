import React, { useEffect, useMemo, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import { EntityItem, WorkspaceItem } from "../services/workspaceApi";
import {
  FullDiagnosisSummary,
  PlatformCatalogData,
  PlatformCatalogItem,
  SystemHealthData,
  convertToClientPortalApi,
  deepCrawlWorkspaceApi,
  deleteWorkspaceApi,
  fetchAdminOverview,
  fetchConflictCheckApi,
  fetchIndustryPacksApi,
  fetchPlatformsCatalog,
  saveBannedWordsApi,
  savePlatformsCatalog,
} from "../services/workbenchApi";

interface SystemAdminPageProps {
  workspaces: WorkspaceItem[];
  currentWorkspaceId: string;
  health: SystemHealthData | null;
  onRefreshWorkspaces: () => Promise<void>;
  onRefreshHealth: () => Promise<void>;
  onEnterWorkbench: (workspaceId: string) => void;
  onOpenBossReport: (workspaceId: string) => void;
  onOpenCreateModal: () => void;
  onNotify: (msg: string) => void;
}

type AdminMenuKey = "hall" | "entities" | "platforms" | "engines" | "recipes";

export const SystemAdminPage: React.FC<SystemAdminPageProps> = ({
  workspaces,
  currentWorkspaceId,
  health,
  onRefreshWorkspaces,
  onRefreshHealth,
  onEnterWorkbench,
  onOpenBossReport,
  onOpenCreateModal,
  onNotify,
}) => {
  const [menu, setMenu] = useState<AdminMenuKey>("hall");

  // 菜单 1：档案大厅
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "audit" | "managed" | "portal">("all");
  const [crawlingId, setCrawlingId] = useState<string | null>(null);
  const [portalModalWs, setPortalModalWs] = useState<WorkspaceItem | null>(null);
  const [deletingWs, setDeletingWs] = useState<WorkspaceItem | null>(null);

  // 菜单 2：主体/别名/排他冲突
  const [manageWsId, setManageWsId] = useState(currentWorkspaceId || workspaces[0]?.id || "");
  const [entities, setEntities] = useState<EntityItem[]>([]);
  const [conflictInfo, setConflictInfo] = useState<{
    has_conflict: boolean;
    conflicts: Array<{ other_workspace_name: string; overlapping_products: string[]; reason: string }>;
  } | null>(null);
  const [entName, setEntName] = useState("");
  const [entRole, setEntRole] = useState<"self" | "competitor">("competitor");
  const [entAliases, setEntAliases] = useState("");
  const [entNegAliases, setEntNegAliases] = useState("");
  const [entDomain, setEntDomain] = useState("");

  // 菜单 3：平台字典 + 行业知识包
  const [platTab, setPlatTab] = useState<"catalog" | "packs">("catalog");
  const [catalog, setCatalog] = useState<PlatformCatalogData>({ categories: [], platforms: [] });
  const [packs, setPacks] = useState<Array<Record<string, unknown>>>([]);
  const [newKey, setNewKey] = useState("");
  const [newName, setNewName] = useState("");
  const [newCat, setNewCat] = useState("media");
  const [newDomain, setNewDomain] = useState("");

  // 菜单 4 & 5：引擎、通道、配方卡片、违禁词
  const [bannedWords, setBannedWords] = useState<string[]>([]);
  const [newBannedWord, setNewBannedWord] = useState("");
  const [recipesObj, setRecipesObj] = useState<Record<string, unknown>>({});
  const [channels, setChannels] = useState<Array<Record<string, unknown>>>([]);
  const [budgetDefault, setBudgetDefault] = useState<number>(300);
  const [allowPaidAi, setAllowPaidAi] = useState(false);

  useEffect(() => {
    if (!manageWsId && workspaces[0]?.id) setManageWsId(workspaces[0].id);
  }, [workspaces, manageWsId]);

  useEffect(() => {
    void (async () => {
      try {
        const [catData, overview, packList] = await Promise.all([
          fetchPlatformsCatalog(),
          fetchAdminOverview(),
          fetchIndustryPacksApi(),
        ]);
        setCatalog(catData);
        setBannedWords(overview.banned_words || []);
        setRecipesObj(overview.platform_preferences || {});
        setChannels(overview.channels || []);
        setBudgetDefault(overview.monthly_budget_default_cny || 300);
        setPacks(packList || []);
      } catch {
        // ignore
      }
    })();
  }, []);

  useEffect(() => {
    if (!manageWsId) return;
    void (async () => {
      try {
        const [eList, conf] = await Promise.all([
          requestApiJson<EntityItem[]>(API_ENDPOINTS.workspaceEntities(manageWsId)),
          fetchConflictCheckApi(manageWsId),
        ]);
        setEntities(eList || []);
        setConflictInfo(conf);
      } catch {
        setEntities([]);
      }
    })();
  }, [manageWsId]);

  const filteredWs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return workspaces.filter((ws) => {
      const cfg = (ws.whitelabel_config || {}) as Record<string, unknown>;
      const portalOn = Boolean(cfg.client_portal_enabled);
      if (statusFilter === "portal" && !portalOn) return false;
      if (statusFilter === "managed" && ws.tier !== "managed") return false;
      if (statusFilter === "audit" && (ws.tier !== "audit" || portalOn)) return false;
      if (!q) return true;
      return ws.name.toLowerCase().includes(q) || String(cfg.custom_industry_label || "").toLowerCase().includes(q);
    });
  }, [workspaces, search, statusFilter]);

  async function handleConfirmDeleteWs() {
    if (!deletingWs) return;
    try {
      await deleteWorkspaceApi(deletingWs.id);
      const removedName = deletingWs.name;
      setDeletingWs(null);
      await onRefreshWorkspaces();
      onNotify(`已彻底删除企业档案「${removedName}」及其关联数据！`);
    } catch (err) {
      onNotify(`删除企业失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleAddEntity(e: React.FormEvent) {
    e.preventDefault();
    if (!manageWsId || !entName.trim()) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceEntities(manageWsId), {
        method: "POST",
        body: JSON.stringify({
          name: entName.trim(),
          role: entRole,
          aliases: entAliases.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
          negative_aliases: entNegAliases.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
          domains: entDomain.trim() ? [entDomain.trim()] : [],
          anchors: {},
        }),
      });
      setEntName("");
      setEntAliases("");
      setEntNegAliases("");
      setEntDomain("");
      const refreshed = await requestApiJson<EntityItem[]>(API_ENDPOINTS.workspaceEntities(manageWsId));
      setEntities(refreshed || []);
      onNotify("已保存企业主体/同行与正负向别名！");
    } catch (err) {
      onNotify(`新增失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleSaveBanned(next: string[]) {
    try {
      const res = await saveBannedWordsApi(next);
      setBannedWords(res.banned_words);
      onNotify(`违禁词库已实时保存（共 ${res.count} 词）！`);
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  const recipeCards = useMemo<Array<Record<string, unknown>>>(() => {
    const raw = (recipesObj as { platforms?: Array<Record<string, unknown>> }).platforms;
    if (Array.isArray(raw)) return raw;
    return Object.entries(recipesObj).map(([k, v]) => ({
      key: k,
      ...(typeof v === "object" && v !== null ? (v as Record<string, unknown>) : { desc: String(v) }),
    }));
  }, [recipesObj]);

  const portalLink = portalModalWs
    ? `${window.location.origin}${window.location.pathname}?client_token=${encodeURIComponent(portalModalWs.id)}`
    : "";

  const engines = health?.engines_health;

  return (
    <div className="fade-in">
      <div className="admin-banner">
        <div>
          <h2 style={{ margin: 0, fontSize: 22 }}>⚙️ 系统管理后台 · 5 大总控中心</h2>
          <div style={{ fontSize: 13, opacity: 0.9, marginTop: 4 }}>
            集中管理全部诊断企业档案（支持彻底删除）、主体正负别名与排他冲突、25+ 平台矩阵、采集引擎健康灯与可视化写作配方
          </div>
        </div>
        <div className="actions">
          <button className="btn" style={{ color: "#14202F" }} onClick={onOpenCreateModal}>
            ⚡ 新建一键全网诊断
          </button>
          <button className="btn" style={{ color: "#14202F" }} onClick={() => void onRefreshHealth()}>
            🔄 刷新引擎探活
          </button>
        </div>
      </div>

      {/* 独立左侧后台菜单栏 + 右侧配置主区 */}
      <div style={{ display: "grid", gridTemplateColumns: "230px minmax(0, 1fr)", gap: 20, alignItems: "start" }}>
        <div className="nav-group" style={{ position: "sticky", top: 82 }}>
          <div className="nav-label">后台控制塔菜单</div>
          {[
            { k: "hall" as AdminMenuKey, ic: "🗂️", l: `企业诊断档案大厅 (${workspaces.length})` },
            { k: "entities" as AdminMenuKey, ic: "🏢", l: "主体、别名与排他管理" },
            { k: "platforms" as AdminMenuKey, ic: "🌐", l: `平台矩阵与行业知识包` },
            { k: "engines" as AdminMenuKey, ic: "🔌", l: "采集引擎与费用账本" },
            { k: "recipes" as AdminMenuKey, ic: "📋", l: "写作配方与违禁词库" },
          ].map((item) => (
            <button
              key={item.k}
              className={`nav-item ${menu === item.k ? "active" : ""}`}
              onClick={() => setMenu(item.k)}
            >
              <span className="ic-box">{item.ic}</span>
              <span className="nav-txt">{item.l}</span>
            </button>
          ))}
        </div>

        <div className="col">
          {/* 后台菜单 1：企业诊断档案大厅（带新建、重采、专属端、彻底删除） */}
          {menu === "hall" && (
            <div className="card">
              <div className="card-head">
                <div>
                  <h2>🗂️ 企业诊断档案大厅（支持管理 100+ 测过企业与彻底删除测试脏档案）</h2>
                  <p className="sub">日常批量诊断留底，签约后一键开通专属客户前台，无用测试企业可随时彻底删除</p>
                </div>
                <div className="actions">
                  <input
                    className="input"
                    style={{ width: 210 }}
                    placeholder="搜索企业名/行业..."
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                  <select
                    className="select"
                    style={{ width: 140 }}
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
                  >
                    <option value="all">全部状态</option>
                    <option value="audit">仅诊断留底</option>
                    <option value="managed">服务优化中</option>
                    <option value="portal">已开通客户端</option>
                  </select>
                </div>
              </div>

              <div style={{ overflowX: "auto" }}>
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>企业名称 & 行业</th>
                      <th>采集完整度摘要</th>
                      <th>状态</th>
                      <th style={{ width: 390 }}>操盘动作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredWs.map((ws) => {
                      const cfg = (ws.whitelabel_config || {}) as Record<string, unknown>;
                      const diag = cfg.latest_full_diagnosis as FullDiagnosisSummary | undefined;
                      const portalOn = Boolean(cfg.client_portal_enabled);
                      return (
                        <tr key={ws.id}>
                          <td>
                            <b>{ws.name}</b>
                            <div style={{ fontSize: 12, color: "var(--t3)" }}>
                              {String(cfg.custom_industry_label || ws.industry_pack)}
                            </div>
                          </td>
                          <td style={{ fontSize: 12, color: "var(--t2)" }}>
                            {diag ? (
                              <>
                                官网深爬 <b>{diag.stats?.crawled_pages ?? 0}</b> 页 · 覆盖{" "}
                                <b>{diag.stats?.platforms_covered ?? 0}</b>/{diag.stats?.platforms_probed ?? 0} 平台 · 同行{" "}
                                <b>{diag.competitors?.length ?? 0}</b> 家
                              </>
                            ) : (
                              "尚未运行全网深度采集"
                            )}
                          </td>
                          <td>
                            {portalOn ? (
                              <span className="tag ok">🔓 已开通客户端</span>
                            ) : ws.tier === "managed" ? (
                              <span className="tag brand">服务中</span>
                            ) : (
                              <span className="tag neutral">诊断留底</span>
                            )}
                          </td>
                          <td>
                            <div className="actions" style={{ gap: 6 }}>
                              <button className="btn sm primary" onClick={() => onEnterWorkbench(ws.id)}>
                                进入工作台
                              </button>
                              <button className="btn sm" onClick={() => onOpenBossReport(ws.id)}>
                                诊断书
                              </button>
                              <button
                                className="btn sm"
                                disabled={crawlingId === ws.id}
                                onClick={() => {
                                  setCrawlingId(ws.id);
                                  void deepCrawlWorkspaceApi(ws.id)
                                    .then(async () => {
                                      await onRefreshWorkspaces();
                                      onNotify(`已完成「${ws.name}」最新免容器深度采集！`);
                                    })
                                    .finally(() => setCrawlingId(null));
                                }}
                              >
                                {crawlingId === ws.id ? "采集中..." : "重采"}
                              </button>
                              <button className="btn sm" onClick={() => setPortalModalWs(ws)}>
                                客户端
                              </button>
                              <button className="btn sm danger" onClick={() => setDeletingWs(ws)}>
                                🗑️ 删除
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 后台菜单 2：企业主体、正负别名、同行库与赛道排他冲突检测 */}
          {menu === "entities" && (
            <div className="col">
              <div className="card">
                <div className="card-head">
                  <div>
                    <h2>🏢 企业主体、正负向别名与同业排他冲突检测</h2>
                    <p className="sub">配置负向别名防止同名异业公司串味，自动扫描同品类高客单签约客户排他冲突</p>
                  </div>
                  <select
                    className="select"
                    style={{ maxWidth: 260 }}
                    value={manageWsId}
                    onChange={(e) => setManageWsId(e.target.value)}
                  >
                    {workspaces.map((w) => (
                      <option key={w.id} value={w.id}>
                        {w.name}
                      </option>
                    ))}
                  </select>
                </div>

                {conflictInfo && (
                  <div className={`notice ${conflictInfo.has_conflict ? "danger" : "ok"}`}>
                    {conflictInfo.has_conflict
                      ? `⚠️ 检测到 ${conflictInfo.conflicts.length} 处同品类/地域排他冲突：${conflictInfo.conflicts.map((c) => `${c.other_workspace_name}（${c.reason}）`).join("；")}`
                      : "✅ 同业排他冲突扫描通过：当前企业与库内其他签约客户无品类/区域冲突。"}
                  </div>
                )}

                <form onSubmit={(e) => void handleAddEntity(e)} className="grid4" style={{ marginBottom: 16 }}>
                  <input className="input" placeholder="主体/同行标准全称" value={entName} onChange={(e) => setEntName(e.target.value)} required />
                  <select className="select" value={entRole} onChange={(e) => setEntRole(e.target.value as "self" | "competitor")}>
                    <option value="competitor">追踪同行</option>
                    <option value="self">我方主体</option>
                  </select>
                  <input className="input" placeholder="正向简称（逗号分隔）" value={entAliases} onChange={(e) => setEntAliases(e.target.value)} />
                  <div style={{ display: "flex", gap: 6 }}>
                    <input className="input" placeholder="负向防串味词 / 域名" value={entDomain} onChange={(e) => setEntDomain(e.target.value)} />
                    <button className="btn primary" type="submit">
                      + 添加
                    </button>
                  </div>
                </form>

                <table className="tbl">
                  <thead>
                    <tr>
                      <th>主体名称</th>
                      <th>角色</th>
                      <th>正向别名</th>
                      <th>负向防串味别名</th>
                      <th>官方域名</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {entities.map((ent) => (
                      <tr key={ent.id}>
                        <td>
                          <b>{ent.name}</b>
                        </td>
                        <td>
                          <span className={`tag ${ent.role === "self" ? "brand" : "neutral"}`}>
                            {ent.role === "self" ? "我方" : "同行"}
                          </span>
                        </td>
                        <td style={{ fontSize: 12 }}>{(ent.aliases || []).join("、") || "—"}</td>
                        <td style={{ fontSize: 12, color: "var(--danger)" }}>{(ent.negative_aliases || []).join("、") || "—"}</td>
                        <td style={{ fontSize: 12 }}>{(ent.domains || []).join("、") || "—"}</td>
                        <td>
                          <button
                            className="btn sm"
                            onClick={() => {
                              void requestApiJson(API_ENDPOINTS.workspaceEntityDetail(manageWsId, ent.id), {
                                method: "DELETE",
                              }).then(async () => {
                                const list = await requestApiJson<EntityItem[]>(API_ENDPOINTS.workspaceEntities(manageWsId));
                                setEntities(list || []);
                                onNotify("已移除该主体记录。");
                              });
                            }}
                          >
                            删除
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 后台菜单 3：25+ 平台矩阵与跨行业知识包中心 */}
          {menu === "platforms" && (
            <div className="col">
              <div className="tabs">
                <button className={platTab === "catalog" ? "active" : ""} onClick={() => setPlatTab("catalog")}>
                  🌐 全网 25+ 平台矩阵字典 ({catalog.platforms.length})
                </button>
                <button className={platTab === "packs" ? "active" : ""} onClick={() => setPlatTab("packs")}>
                  📦 跨行业知识包中心 ({packs.length})
                </button>
              </div>
              {platTab === "catalog" ? (
                <div className="card">
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (!newKey.trim() || !newName.trim()) return;
                      const next: PlatformCatalogItem = {
                        key: newKey.trim(),
                        name: newName.trim(),
                        category: newCat,
                        domain: newDomain.trim().toLowerCase(),
                        cost_tag: "🟢 自定义行业站",
                        ai_affinity: "搜索引擎与综合 AI",
                        login_wall: false,
                        default_enabled: true,
                        advice: "同步产品型号与官方联系方式。",
                      };
                      void savePlatformsCatalog({
                        categories: catalog.categories,
                        platforms: [...catalog.platforms, next],
                      }).then((saved) => {
                        setCatalog(saved);
                        setNewKey("");
                        setNewName("");
                        setNewDomain("");
                        onNotify(`已新增平台「${next.name}」！`);
                      });
                    }}
                    className="grid4"
                    style={{ marginBottom: 16 }}
                  >
                    <input className="input" placeholder="唯一标识，如 chemnet" value={newKey} onChange={(e) => setNewKey(e.target.value)} required />
                    <input className="input" placeholder="平台名，如 中国化工网" value={newName} onChange={(e) => setNewName(e.target.value)} required />
                    <input className="input" placeholder="主域名，如 chemnet.com" value={newDomain} onChange={(e) => setNewDomain(e.target.value)} />
                    <div style={{ display: "flex", gap: 6 }}>
                      <select className="select" value={newCat} onChange={(e) => setNewCat(e.target.value)}>
                        <option value="media">自媒体</option>
                        <option value="b2b">B2B平台</option>
                        <option value="search">搜索引擎</option>
                        <option value="wiki_registry">百科工商</option>
                      </select>
                      <button className="btn primary" type="submit">
                        + 新增
                      </button>
                    </div>
                  </form>
                  <table className="tbl">
                    <thead>
                      <tr>
                        <th>平台名称</th>
                        <th>分类</th>
                        <th>匹配域名</th>
                        <th>属性与 AI 偏好</th>
                        <th>操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      {catalog.platforms.map((p) => (
                        <tr key={p.key}>
                          <td>
                            <b>{p.name}</b>
                          </td>
                          <td>
                            <span className="tag brand">{p.category}</span>
                          </td>
                          <td>{p.domain || "—"}</td>
                          <td style={{ fontSize: 12 }}>
                            {p.cost_tag} · {p.ai_affinity}
                          </td>
                          <td>
                            <button
                              className="btn sm"
                              onClick={() =>
                                void savePlatformsCatalog({
                                  categories: catalog.categories,
                                  platforms: catalog.platforms.filter((x) => x.key !== p.key),
                                }).then((saved) => {
                                  setCatalog(saved);
                                  onNotify("已移除该平台。");
                                })
                              }
                            >
                              移除
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="grid2">
                  {packs.map((pk, idx) => (
                    <div key={idx} className="card">
                      <div className="card-head">
                        <div>
                          <h2>{String(pk.name || pk.pack_id)}</h2>
                          <p className="sub">标识：{String(pk.pack_id)} ｜ 版本：{String(pk.version || "1.0")}</p>
                        </div>
                        <span className="tag ok">已加载</span>
                      </div>
                      <p style={{ fontSize: 13, color: "var(--t2)", margin: 0 }}>{String(pk.description || "")}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* 后台菜单 4：6 大采集引擎监控、AI 通道与费用账本 */}
          {menu === "engines" && (
            <div className="col">
              <div className="card">
                <div className="card-head">
                  <div>
                    <h2>🔌 6 大底层采集与净化引擎实时探活状态</h2>
                    <p className="sub">内置免 Docker 原生多引擎搜索 + Trafilatura + Crawl4AI + PDF/OCR，零容器开箱即用</p>
                  </div>
                  <button className="btn sm primary" onClick={() => void onRefreshHealth()}>
                    立即重新探活
                  </button>
                </div>
                <div className="grid3">
                  {[
                    { k: "direct", l: "免 Docker 原生多引擎搜索（常驻）", d: engines?.direct_web_searcher },
                    { k: "traf", l: "Trafilatura 网页正文净化引擎", d: engines?.trafilatura },
                    { k: "c4", l: "Crawl4AI 无头浏览器动态深爬", d: engines?.crawl4ai },
                    { k: "ocr", l: "PDF / 画册表格与图片识别引擎", d: engines?.document_parser },
                    { k: "sx", l: "可选加速容器：SearXNG (18080)", d: engines?.searxng },
                    { k: "cd", l: "可选加速容器：网页改版监控 (5000)", d: engines?.changedetection },
                  ].map((it) => {
                    const online = it.d?.status === "online";
                    return (
                      <div key={it.k} className={`kpi ${online ? "ok" : "warn"}`}>
                        <div className="kpi-label">
                          <span>{it.l}</span>
                          <span className={`tag ${online ? "ok" : "neutral"}`}>{online ? "在线" : "未启容器"}</span>
                        </div>
                        <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 8 }}>
                          协议备查：{it.d?.license || "开源组件"}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="card">
                <div className="card-head">
                  <div>
                    <h2>AI 大模型通道与费用总闸门（默认月度预算上限：¥{budgetDefault}）</h2>
                    <p className="sub">密钥严格保存在 .env 中脱敏读取，默认锁定为「免费网页实采模式」</p>
                  </div>
                  <label className="switch">
                    <input type="checkbox" checked={allowPaidAi} onChange={(e) => setAllowPaidAi(e.target.checked)} />
                    <span className="slider" />
                  </label>
                </div>
                <div className={`notice ${allowPaidAi ? "warn" : "ok"}`}>
                  {allowPaidAi
                    ? "🟠 已允许按需发起付费 AI 实测（每次发起前仍须人工确认预估金额）。"
                    : "🟢 当前处于「免费规则与公开网页深采模式（默认）」：0 付费 API 消耗。"}
                </div>
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>通道名称</th>
                      <th>模型标识</th>
                      <th>类型</th>
                      <th>状态</th>
                    </tr>
                  </thead>
                  <tbody>
                    {channels.map((ch, idx) => (
                      <tr key={idx}>
                        <td>
                          <b>{String(ch.name || ch.id)}</b>
                        </td>
                        <td style={{ fontSize: 12 }}>{String(ch.model_id || "—")}</td>
                        <td>{String(ch.kind || "")}</td>
                        <td>
                          <span className={`tag ${ch.is_active ? "ok" : "neutral"}`}>
                            {ch.is_active ? "已启用" : "停用"}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 后台菜单 5：可视化分平台写作配方卡片（消灭 JSON 代码块！）+ 广告法违禁词库 */}
          {menu === "recipes" && (
            <div className="col">
              <div className="card">
                <div className="card-head">
                  <div>
                    <h2>📋 分平台内容写作配方卡片（可视化总览，零原始代码）</h2>
                    <p className="sub">驱动「分平台内容生产车间」的各平台算法偏好与内部发布指引</p>
                  </div>
                </div>
                <div className="grid2">
                  {recipeCards.map((rc, idx) => (
                    <div key={idx} className="step-box" style={{ background: "#fff" }}>
                      <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6 }}>
                        <strong style={{ color: "var(--brand)" }}>
                          {String(rc.name || rc.platform_name || rc.key || `平台配方 #${idx + 1}`)}
                        </strong>
                        <span className="tag brand">{String(rc.format || rc.output_format || "结构化富文本")}</span>
                      </div>
                      <p style={{ fontSize: 13, color: "var(--t2)" }}>
                        {String(rc.strategy || rc.description || rc.why_prefer || "按该平台搜索与 AI 引用习惯自动编排表格、问答与转化钩子。")}
                      </p>
                    </div>
                  ))}
                </div>
              </div>

              <div className="card">
                <div className="card-head">
                  <div>
                    <h2>🚫 全局广告法绝对化禁用词库（共 {bannedWords.length} 词）</h2>
                    <p className="sub">增删后立即联动内容生产车间涉法把关条</p>
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
                  <input
                    className="input"
                    style={{ maxWidth: 320 }}
                    placeholder="输入新违禁词，如：全网第一"
                    value={newBannedWord}
                    onChange={(e) => setNewBannedWord(e.target.value)}
                  />
                  <button
                    className="btn primary"
                    onClick={() => {
                      const w = newBannedWord.trim();
                      if (!w) return;
                      setNewBannedWord("");
                      void handleSaveBanned([...bannedWords, w]);
                    }}
                  >
                    + 添加违禁词
                  </button>
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  {bannedWords.map((w) => (
                    <span key={w} className="tag danger" style={{ gap: 6 }}>
                      {w}
                      <button
                        style={{ color: "inherit", fontWeight: 800 }}
                        onClick={() => void handleSaveBanned(bannedWords.filter((x) => x !== w))}
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* 开通/复制客户专属端弹窗 */}
      {portalModalWs && (
        <div className="modal-mask" onClick={() => setPortalModalWs(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>🔓 客户专属前台管理 · {portalModalWs.name}</h3>
              <button className="btn sm" onClick={() => setPortalModalWs(null)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              {Boolean((portalModalWs.whitelabel_config || {}).client_portal_enabled) ? (
                <>
                  <div className="notice ok">✅ 已开通专属客户前台，客户打开下方链接仅能查看自家干净工作台：</div>
                  <div style={{ display: "flex", gap: 8 }}>
                    <input className="input" readOnly value={portalLink} />
                    <button
                      className="btn primary"
                      onClick={() => {
                        void navigator.clipboard.writeText(portalLink);
                        onNotify("已复制客户专属链接！");
                      }}
                    >
                      复制链接
                    </button>
                    <a className="btn" href={portalLink} target="_blank" rel="noreferrer">
                      预览 ↗
                    </a>
                  </div>
                </>
              ) : (
                <div className="notice info">点击下方按钮为「{portalModalWs.name}」一键开通独立客户专属前台。</div>
              )}
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setPortalModalWs(null)}>
                关闭
              </button>
              {!Boolean((portalModalWs.whitelabel_config || {}).client_portal_enabled) && (
                <button
                  className="btn primary"
                  onClick={() =>
                    void convertToClientPortalApi(portalModalWs.id).then(async () => {
                      await onRefreshWorkspaces();
                      setPortalModalWs({
                        ...portalModalWs,
                        tier: "managed",
                        whitelabel_config: { ...(portalModalWs.whitelabel_config || {}), client_portal_enabled: true },
                      });
                      onNotify("已开通客户专属端！");
                    })
                  }
                >
                  🔓 一键开通客户专属端
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* 彻底删除企业档案二次确认弹窗 */}
      {deletingWs && (
        <div className="modal-mask" onClick={() => setDeletingWs(null)}>
          <div className="modal" style={{ maxWidth: 480 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>⚠️ 确认彻底删除企业档案</h3>
              <button className="btn sm" onClick={() => setDeletingWs(null)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <p style={{ margin: 0, color: "var(--t2)" }}>
                即将物理删除「<b>{deletingWs.name}</b>」及其名下全部参数卡、采购词、体检记录与实体数据，删除后不可恢复。确认继续吗？
              </p>
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setDeletingWs(null)}>
                取消
              </button>
              <button className="btn danger" onClick={() => void handleConfirmDeleteWs()}>
                🗑️ 确认彻底删除
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
