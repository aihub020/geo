import React, { useMemo, useState } from "react";
import { WorkspaceItem, WorkspaceTier, batchDeleteWorkspacesApi } from "../services/workspaceApi";
import {
  convertToClientPortalApi,
  deepCrawlWorkspaceApi,
  deleteWorkspaceApi,
  updateWorkspaceApi,
} from "../services/workbenchApi";

interface AdminWorkspacesHallProps {
  workspaces: WorkspaceItem[];
  onRefreshWorkspaces: () => Promise<void>;
  onEnterWorkbench: (workspaceId: string) => void;
  onOpenBossReport: (workspaceId: string) => void;
  onNotify: (msg: string) => void;
}

export const AdminWorkspacesHall: React.FC<AdminWorkspacesHallProps> = ({
  workspaces,
  onRefreshWorkspaces,
  onEnterWorkbench,
  onOpenBossReport,
  onNotify,
}) => {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "audit" | "managed" | "portal">("all");
  const [crawlingId, setCrawlingId] = useState<string | null>(null);
  const [portalModalWs, setPortalModalWs] = useState<WorkspaceItem | null>(null);
  const [editingWs, setEditingWs] = useState<WorkspaceItem | null>(null);
  const [editName, setEditName] = useState("");
  const [editPack, setEditPack] = useState("");
  const [editBudget, setEditBudget] = useState("300");
  const [editTier, setEditTier] = useState<WorkspaceTier>("audit");
  const [editPortalOn, setEditPortalOn] = useState(false);
  const [editExclusive, setEditExclusive] = useState(false);
  const [editExProducts, setEditExProducts] = useState("");
  const [editExRegions, setEditExRegions] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);
  const [deletingWs, setDeletingWs] = useState<WorkspaceItem | null>(null);
  const [selectedWsIds, setSelectedWsIds] = useState<string[]>([]);
  const [batchDeleting, setBatchDeleting] = useState(false);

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
      setSelectedWsIds((prev) => prev.filter((id) => id !== deletingWs.id));
      await onRefreshWorkspaces();
      onNotify(`已彻底删除企业档案「${removedName}」及其关联数据！`);
    } catch (err) {
      onNotify(`删除企业失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleBatchDeleteWs() {
    if (selectedWsIds.length === 0 || batchDeleting) return;
    if (!window.confirm(`确认彻底删除已选中的 ${selectedWsIds.length} 家企业档案及其全部关联数据吗？`)) {
      return;
    }
    setBatchDeleting(true);
    try {
      const res = await batchDeleteWorkspacesApi(selectedWsIds);
      setSelectedWsIds([]);
      await onRefreshWorkspaces();
      onNotify(`已批量连根删除 ${res.deleted_count} 家企业档案及本地存储目录！`);
    } catch (err) {
      onNotify(`批量删除失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBatchDeleting(false);
    }
  }

  function openEditWs(ws: WorkspaceItem) {
    const cfg = (ws.whitelabel_config || {}) as Record<string, unknown>;
    setEditingWs(ws);
    setEditName(ws.name);
    setEditPack(ws.industry_pack);
    setEditBudget(String(ws.monthly_budget_cny ?? 300));
    setEditTier(ws.tier);
    setEditPortalOn(Boolean(cfg.client_portal_enabled));
    setEditExclusive(Boolean(ws.is_exclusive));
    setEditExProducts((ws.exclusive_scope?.products || []).join("，"));
    setEditExRegions((ws.exclusive_scope?.regions || []).join("，"));
  }

  async function handleSaveEditWs(e: React.FormEvent) {
    e.preventDefault();
    if (!editingWs || !editName.trim()) return;
    setSavingEdit(true);
    try {
      const prevCfg = (editingWs.whitelabel_config || {}) as Record<string, unknown>;
      await updateWorkspaceApi(editingWs.id, {
        name: editName.trim(),
        industry_pack: editPack.trim(),
        monthly_budget_cny: Number(editBudget) || 300,
        tier: editTier,
        is_exclusive: editExclusive,
        exclusive_scope: {
          products: editExProducts.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
          regions: editExRegions.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
        },
        whitelabel_config: {
          ...prevCfg,
          client_portal_enabled: editPortalOn,
        },
      });
      setEditingWs(null);
      await onRefreshWorkspaces();
      onNotify(`已保存「${editName.trim()}」客户档案与排他配置！`);
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSavingEdit(false);
    }
  }

  const portalLink = portalModalWs
    ? `${window.location.origin}${window.location.pathname}?client_token=${encodeURIComponent(portalModalWs.id)}`
    : "";

  return (
    <>
      <div className="card">
        <div className="card-head">
          <div>
            <h2>🗂️ 企业诊断档案大厅（支持管理全部已测企业与彻底删除测试档案）</h2>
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
            <button
              className="btn sm danger"
              disabled={selectedWsIds.length === 0 || batchDeleting}
              onClick={() => void handleBatchDeleteWs()}
            >
              {batchDeleting ? "删除中..." : `🗑️ 批量删除 (${selectedWsIds.length})`}
            </button>
          </div>
        </div>

        <div style={{ overflowX: "auto" }}>
          <table className="tbl">
            <thead>
              <tr>
                <th style={{ width: 36 }}>
                  <input
                    type="checkbox"
                    aria-label="全选企业"
                    checked={filteredWs.length > 0 && filteredWs.every((w) => selectedWsIds.includes(w.id))}
                    onChange={(e) => {
                      if (e.target.checked) {
                        setSelectedWsIds(filteredWs.map((w) => w.id));
                      } else {
                        setSelectedWsIds([]);
                      }
                    }}
                  />
                </th>
                <th>企业名称 & 行业</th>
                <th>采集完整度摘要</th>
                <th>状态</th>
                <th style={{ width: 390 }}>操盘动作</th>
              </tr>
            </thead>
            <tbody>
              {filteredWs.map((ws) => {
                const cfg = (ws.whitelabel_config || {}) as Record<string, unknown>;
                const website = String((ws.contact_hook || {}).website || "").trim();
                const productsCount = Array.isArray((ws.exclusive_scope || {}).products)
                  ? ((ws.exclusive_scope || {}).products as unknown[]).length
                  : 0;
                const portalOn = Boolean(cfg.client_portal_enabled);
                return (
                  <tr key={ws.id}>
                    <td>
                      <input
                        type="checkbox"
                        aria-label={`选择 ${ws.name}`}
                        checked={selectedWsIds.includes(ws.id)}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setSelectedWsIds((prev) => (prev.includes(ws.id) ? prev : [...prev, ws.id]));
                          } else {
                            setSelectedWsIds((prev) => prev.filter((id) => id !== ws.id));
                          }
                        }}
                      />
                    </td>
                    <td>
                      <b>{ws.name}</b>
                      <div style={{ fontSize: 12, color: "var(--t3)" }}>
                        {String(cfg.custom_industry_label || ws.industry_pack)}
                      </div>
                    </td>
                    <td style={{ fontSize: 12, color: "var(--t2)" }}>
                      {website ? (
                        <>
                          官网 <b>{website}</b> · 主推产品 <b>{productsCount}</b> 项
                        </>
                      ) : (
                        <>
                          未填官网 · 主推产品 <b>{productsCount}</b> 项（进入工作台查看实时表数据）
                        </>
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
                                onNotify(`已完成「${ws.name}」最新全网深度采集！`);
                              })
                              .finally(() => setCrawlingId(null));
                          }}
                        >
                          {crawlingId === ws.id ? "采集中..." : "重采"}
                        </button>
                        <button className="btn sm" onClick={() => openEditWs(ws)}>
                          编辑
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

      {portalModalWs && (
        <div className="modal-mask" onClick={() => setPortalModalWs(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>🔓 客户专属前台管理 · {portalModalWs.name}</h3>
              <button className="btn sm" onClick={() => setPortalModalWs(null)}>关闭</button>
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
                    <a className="btn" href={portalLink} target="_blank" rel="noreferrer">预览 ↗</a>
                  </div>
                </>
              ) : (
                <div className="notice info">点击下方按钮为「{portalModalWs.name}」一键开通独立客户专属前台。</div>
              )}
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setPortalModalWs(null)}>关闭</button>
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

      {editingWs && (
        <div className="modal-mask" onClick={() => setEditingWs(null)}>
          <div className="modal" style={{ maxWidth: 560 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>✏️ 编辑客户档案与排他配置</h3>
              <button className="btn sm" onClick={() => setEditingWs(null)}>关闭</button>
            </div>
            <form onSubmit={(e) => void handleSaveEditWs(e)}>
              <div className="modal-body col">
                <div className="grid2">
                  <div className="field">
                    <label>企业名称</label>
                    <input className="input" value={editName} onChange={(e) => setEditName(e.target.value)} required />
                  </div>
                  <div className="field">
                    <label>所属行业包标识</label>
                    <input className="input" value={editPack} onChange={(e) => setEditPack(e.target.value)} required />
                  </div>
                </div>
                <div className="grid2">
                  <div className="field">
                    <label>月度预算上限（元）</label>
                    <input className="input" type="number" min="1" step="10" value={editBudget} onChange={(e) => setEditBudget(e.target.value)} required />
                  </div>
                  <div className="field">
                    <label>服务阶段</label>
                    <select className="select" value={editTier} onChange={(e) => setEditTier(e.target.value as WorkspaceTier)}>
                      <option value="audit">诊断留底</option>
                      <option value="managed">服务优化中</option>
                      <option value="exclusive">独家排他</option>
                    </select>
                  </div>
                </div>
                <div style={{ display: "flex", gap: 24, padding: "6px 0" }}>
                  <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
                    <input type="checkbox" checked={editPortalOn} onChange={(e) => setEditPortalOn(e.target.checked)} />
                    <span>启用客户精简查看链接</span>
                  </label>
                  <label style={{ display: "flex", alignItems: "center", gap: 8, cursor: "pointer" }}>
                    <input type="checkbox" checked={editExclusive} onChange={(e) => setEditExclusive(e.target.checked)} />
                    <span>开启同业排他保护</span>
                  </label>
                </div>
                <div className="field">
                  <label>排他保护品类（逗号分隔）</label>
                  <input className="input" value={editExProducts} onChange={(e) => setEditExProducts(e.target.value)} placeholder="如：硅藻土助滤剂，消光剂" />
                </div>
                <div className="field">
                  <label>排他保护区域（逗号分隔）</label>
                  <input className="input" value={editExRegions} onChange={(e) => setEditExRegions(e.target.value)} placeholder="如：华南，华东" />
                </div>
              </div>
              <div className="modal-foot">
                <button type="button" className="btn" onClick={() => setEditingWs(null)}>取消</button>
                <button type="submit" className="btn primary" disabled={savingEdit}>{savingEdit ? "保存中..." : "💾 保存档案"}</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {deletingWs && (
        <div className="modal-mask" onClick={() => setDeletingWs(null)}>
          <div className="modal" style={{ maxWidth: 480 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>⚠️ 确认彻底删除企业档案</h3>
              <button className="btn sm" onClick={() => setDeletingWs(null)}>关闭</button>
            </div>
            <div className="modal-body">
              <p style={{ margin: 0, color: "var(--t2)" }}>
                即将物理删除「<b>{deletingWs.name}</b>」及其名下全部资料卡、常问词、体检记录与实体数据，删除后不可恢复。确认继续吗？
              </p>
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setDeletingWs(null)}>取消</button>
              <button className="btn danger" onClick={() => void handleConfirmDeleteWs()}>🗑️ 确认彻底删除</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
