import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import { EntityItem, WorkspaceItem } from "../services/workspaceApi";
import { fetchConflictCheckApi } from "../services/workbenchApi";

interface AdminEntitiesTabProps {
  workspaces: WorkspaceItem[];
  currentWorkspaceId: string;
  onNotify: (msg: string) => void;
}

export const AdminEntitiesTab: React.FC<AdminEntitiesTabProps> = ({
  workspaces,
  currentWorkspaceId,
  onNotify,
}) => {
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

  const [editingEnt, setEditingEnt] = useState<EntityItem | null>(null);
  const [editName, setEditName] = useState("");
  const [editRole, setEditRole] = useState<"self" | "competitor">("competitor");
  const [editAliases, setEditAliases] = useState("");
  const [editNegAliases, setEditNegAliases] = useState("");
  const [editDomains, setEditDomains] = useState("");

  useEffect(() => {
    if (!manageWsId && workspaces[0]?.id) setManageWsId(workspaces[0].id);
  }, [workspaces, manageWsId]);

  async function loadEntities(wsId: string) {
    if (!wsId) return;
    try {
      const [eList, conf] = await Promise.all([
        requestApiJson<EntityItem[]>(API_ENDPOINTS.workspaceEntities(wsId)),
        fetchConflictCheckApi(wsId),
      ]);
      setEntities(eList || []);
      setConflictInfo(conf);
    } catch {
      setEntities([]);
    }
  }

  useEffect(() => {
    void loadEntities(manageWsId);
  }, [manageWsId]);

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
          domains: entDomain.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
          anchors: {},
        }),
      });
      setEntName("");
      setEntAliases("");
      setEntNegAliases("");
      setEntDomain("");
      await loadEntities(manageWsId);
      onNotify("已保存企业主体/同行与正负向别名！");
    } catch (err) {
      onNotify(`新增失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  function openEdit(ent: EntityItem) {
    setEditingEnt(ent);
    setEditName(ent.name);
    setEditRole(ent.role);
    setEditAliases((ent.aliases || []).join("，"));
    setEditNegAliases((ent.negative_aliases || []).join("，"));
    setEditDomains((ent.domains || []).join("，"));
  }

  async function handleSaveEdit(e: React.FormEvent) {
    e.preventDefault();
    if (!editingEnt || !manageWsId || !editName.trim()) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceEntityDetail(manageWsId, editingEnt.id), {
        method: "PATCH",
        body: JSON.stringify({
          name: editName.trim(),
          role: editRole,
          aliases: editAliases.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
          negative_aliases: editNegAliases.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
          domains: editDomains.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
        }),
      });
      setEditingEnt(null);
      await loadEntities(manageWsId);
      onNotify("已更新主体与正负向别名配置！");
    } catch (err) {
      onNotify(`更新失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="card">
      <div className="card-head">
        <div>
          <h2>🏢 企业主体、正负向别名与同业排他冲突检测</h2>
          <p className="sub">配置负向别名防止同名异业公司串味，支持随时编辑已有主体与同行信息</p>
        </div>
        <select className="select" style={{ maxWidth: 260 }} value={manageWsId} onChange={(e) => setManageWsId(e.target.value)}>
          {workspaces.map((w) => (
            <option key={w.id} value={w.id}>{w.name}</option>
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

      <form onSubmit={(e) => void handleAddEntity(e)} style={{ display: "grid", gridTemplateColumns: "1.2fr 0.8fr 1.2fr 1.2fr 1.2fr auto", gap: 8, marginBottom: 16 }}>
        <input className="input" placeholder="主体/同行标准全称" value={entName} onChange={(e) => setEntName(e.target.value)} required />
        <select className="select" value={entRole} onChange={(e) => setEntRole(e.target.value as "self" | "competitor")}>
          <option value="competitor">追踪同行</option>
          <option value="self">我方主体</option>
        </select>
        <input className="input" placeholder="正向简称（逗号分隔）" value={entAliases} onChange={(e) => setEntAliases(e.target.value)} />
        <input className="input" placeholder="负向防串味别名（逗号分隔）" value={entNegAliases} onChange={(e) => setEntNegAliases(e.target.value)} />
        <input className="input" placeholder="官方域名（如 xxx.com）" value={entDomain} onChange={(e) => setEntDomain(e.target.value)} />
        <button className="btn primary" type="submit">+ 添加</button>
      </form>

      <table className="tbl">
        <thead>
          <tr>
            <th>主体名称</th><th>角色</th><th>正向别名</th><th>负向防串味别名</th><th>官方域名</th><th style={{ width: 140 }}>操作</th>
          </tr>
        </thead>
        <tbody>
          {entities.map((ent) => (
            <tr key={ent.id}>
              <td><b>{ent.name}</b></td>
              <td><span className={`tag ${ent.role === "self" ? "brand" : "neutral"}`}>{ent.role === "self" ? "我方" : "同行"}</span></td>
              <td style={{ fontSize: 12 }}>{(ent.aliases || []).join("、") || "—"}</td>
              <td style={{ fontSize: 12, color: "var(--danger)" }}>{(ent.negative_aliases || []).join("、") || "—"}</td>
              <td style={{ fontSize: 12 }}>{(ent.domains || []).join("、") || "—"}</td>
              <td>
                <div className="actions" style={{ gap: 6 }}>
                  <button className="btn sm" onClick={() => openEdit(ent)}>编辑</button>
                  <button
                    className="btn sm danger"
                    onClick={() => {
                      void requestApiJson(API_ENDPOINTS.workspaceEntityDetail(manageWsId, ent.id), { method: "DELETE" }).then(async () => {
                        await loadEntities(manageWsId);
                        onNotify("已移除该主体记录。");
                      });
                    }}
                  >
                    删除
                  </button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {editingEnt && (
        <div className="modal-mask" onClick={() => setEditingEnt(null)}>
          <div className="modal" style={{ maxWidth: 540 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>✏️ 编辑主体/同行信息</h3>
              <button className="btn sm" onClick={() => setEditingEnt(null)}>关闭</button>
            </div>
            <form onSubmit={(e) => void handleSaveEdit(e)}>
              <div className="modal-body col">
                <div className="field">
                  <label>主体标准全称</label>
                  <input className="input" value={editName} onChange={(e) => setEditName(e.target.value)} required />
                </div>
                <div className="field">
                  <label>角色</label>
                  <select className="select" value={editRole} onChange={(e) => setEditRole(e.target.value as "self" | "competitor")}>
                    <option value="competitor">追踪同行</option>
                    <option value="self">我方主体</option>
                  </select>
                </div>
                <div className="field">
                  <label>正向别名（逗号分隔）</label>
                  <input className="input" value={editAliases} onChange={(e) => setEditAliases(e.target.value)} />
                </div>
                <div className="field">
                  <label>负向防串味别名（逗号分隔，命中则排除误判）</label>
                  <input className="input" value={editNegAliases} onChange={(e) => setEditNegAliases(e.target.value)} />
                </div>
                <div className="field">
                  <label>官方域名（逗号分隔）</label>
                  <input className="input" value={editDomains} onChange={(e) => setEditDomains(e.target.value)} />
                </div>
              </div>
              <div className="modal-foot">
                <button type="button" className="btn" onClick={() => setEditingEnt(null)}>取消</button>
                <button type="submit" className="btn primary">💾 保存修改</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
