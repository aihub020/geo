import React, { useState } from "react";
import {
  CHANNEL_KIND_LABELS,
  PLATFORM_CATEGORY_LABELS,
  formatDisplayLabel,
} from "../config/displayLabels";
import {
  PlatformCatalogData,
  PlatformCatalogItem,
  SystemHealthData,
  savePlatformsCatalog,
} from "../services/workbenchApi";
import { updatePaidAiSettingApi, updateSystemChannelApi } from "../services/systemAdminApi";
import { AdminIndustryPacksTab } from "./AdminIndustryPacksTab";

interface AdminPlatformsTabProps {
  catalog: PlatformCatalogData;
  packs: Array<Record<string, unknown>>;
  onUpdateCatalog: (next: PlatformCatalogData) => void;
  onNotify: (msg: string) => void;
}

export const AdminPlatformsTab: React.FC<AdminPlatformsTabProps> = ({
  catalog,
  packs,
  onUpdateCatalog,
  onNotify,
}) => {
  const [platTab, setPlatTab] = useState<"catalog" | "packs">("catalog");
  const [newKey, setNewKey] = useState("");
  const [newName, setNewName] = useState("");
  const [newCat, setNewCat] = useState("media");
  const [newDomain, setNewDomain] = useState("");
  const [editingPlat, setEditingPlat] = useState<PlatformCatalogItem | null>(null);

  async function handleSaveEditedPlat(e: React.FormEvent) {
    e.preventDefault();
    if (!editingPlat) return;
    const nextList = catalog.platforms.map((p) => (p.key === editingPlat.key ? editingPlat : p));
    const saved = await savePlatformsCatalog({ categories: catalog.categories, platforms: nextList });
    onUpdateCatalog(saved);
    setEditingPlat(null);
    onNotify(`已保存平台「${editingPlat.name}」属性！`);
  }

  return (
    <div className="col">
      <div className="tabs">
        <button className={platTab === "catalog" ? "active" : ""} onClick={() => setPlatTab("catalog")}>
          🌐 全网监测平台矩阵字典 ({catalog.platforms.length})
        </button>
        <button className={platTab === "packs" ? "active" : ""} onClick={() => setPlatTab("packs")}>
          📦 行业模板与问题母库 ({packs.length})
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
                onUpdateCatalog(saved);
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
                <option value="media">自媒体与社区</option>
                <option value="b2b">B2B 平台</option>
                <option value="search">搜索引擎</option>
                <option value="wiki_registry">百科与工商</option>
              </select>
              <button className="btn primary" type="submit">+ 新增</button>
            </div>
          </form>
          <table className="tbl">
            <thead>
              <tr>
                <th>平台名称</th><th>分类</th><th>匹配域名</th><th>属性与 AI 偏好</th><th style={{ width: 130 }}>操作</th>
              </tr>
            </thead>
            <tbody>
              {catalog.platforms.map((p) => (
                <tr key={p.key}>
                  <td><b>{p.name}</b></td>
                  <td><span className="tag brand">{formatDisplayLabel(PLATFORM_CATEGORY_LABELS, p.category)}</span></td>
                  <td>{p.domain || "—"}</td>
                  <td style={{ fontSize: 12 }}>{p.cost_tag} · {p.ai_affinity}</td>
                  <td>
                    <div className="actions" style={{ gap: 6 }}>
                      <button className="btn sm" onClick={() => setEditingPlat({ ...p })}>编辑</button>
                      <button
                        className="btn sm danger"
                        onClick={() =>
                          void savePlatformsCatalog({
                            categories: catalog.categories,
                            platforms: catalog.platforms.filter((x) => x.key !== p.key),
                          }).then((saved) => {
                            onUpdateCatalog(saved);
                            onNotify("已移除该平台。");
                          })
                        }
                      >
                        移除
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {editingPlat && (
            <div className="modal-mask" onClick={() => setEditingPlat(null)}>
              <div className="modal" style={{ maxWidth: 520 }} onClick={(e) => e.stopPropagation()}>
                <div className="modal-head">
                  <h3>✏️ 编辑监测平台属性 · {editingPlat.key}</h3>
                  <button className="btn sm" onClick={() => setEditingPlat(null)}>关闭</button>
                </div>
                <form onSubmit={(e) => void handleSaveEditedPlat(e)}>
                  <div className="modal-body col">
                    <div className="grid2">
                      <div className="field">
                        <label>平台名称</label>
                        <input className="input" value={editingPlat.name} onChange={(e) => setEditingPlat({ ...editingPlat, name: e.target.value })} required />
                      </div>
                      <div className="field">
                        <label>所属分类</label>
                        <select className="select" value={editingPlat.category} onChange={(e) => setEditingPlat({ ...editingPlat, category: e.target.value })}>
                          <option value="media">自媒体与社区</option>
                          <option value="b2b">B2B 平台</option>
                          <option value="search">搜索引擎</option>
                          <option value="wiki_registry">百科与工商</option>
                        </select>
                      </div>
                    </div>
                    <div className="field">
                      <label>匹配域名</label>
                      <input className="input" value={editingPlat.domain} onChange={(e) => setEditingPlat({ ...editingPlat, domain: e.target.value })} />
                    </div>
                    <div className="grid2">
                      <div className="field">
                        <label>成本标签</label>
                        <input className="input" value={editingPlat.cost_tag} onChange={(e) => setEditingPlat({ ...editingPlat, cost_tag: e.target.value })} />
                      </div>
                      <div className="field">
                        <label>AI 引用偏好</label>
                        <input className="input" value={editingPlat.ai_affinity} onChange={(e) => setEditingPlat({ ...editingPlat, ai_affinity: e.target.value })} />
                      </div>
                    </div>
                    <div className="field">
                      <label>运营整改建议</label>
                      <input className="input" value={editingPlat.advice} onChange={(e) => setEditingPlat({ ...editingPlat, advice: e.target.value })} />
                    </div>
                  </div>
                  <div className="modal-foot">
                    <button type="button" className="btn" onClick={() => setEditingPlat(null)}>取消</button>
                    <button type="submit" className="btn primary">💾 保存</button>
                  </div>
                </form>
              </div>
            </div>
          )}
        </div>
      ) : (
        <AdminIndustryPacksTab onNotify={onNotify} />
      )}
    </div>
  );
};

interface ChannelRow {
  id: string;
  name: string;
  kind?: string;
  provider?: string;
  model_id?: string;
  is_active?: boolean;
  estimated_unit_cost_cny?: number;
}

interface AdminEnginesTabProps {
  health: SystemHealthData | null;
  channels: ChannelRow[];
  budgetDefault: number;
  allowPaidAi: boolean;
  onUpdatePaidAi: (val: boolean, budget: number) => void;
  onUpdateChannels: (next: ChannelRow[]) => void;
  onRefreshHealth: () => Promise<void>;
  onNotify: (msg: string) => void;
}

export const AdminEnginesTab: React.FC<AdminEnginesTabProps> = ({
  health,
  channels,
  budgetDefault,
  allowPaidAi,
  onUpdatePaidAi,
  onUpdateChannels,
  onRefreshHealth,
  onNotify,
}) => {
  const engines = health?.engines_health;
  const [budgetInput, setBudgetInput] = useState(String(budgetDefault));
  const [editingCh, setEditingCh] = useState<ChannelRow | null>(null);

  async function handleTogglePaidSwitch(checked: boolean) {
    try {
      const res = await updatePaidAiSettingApi({ allow_paid_ai: checked, monthly_budget_default_cny: Number(budgetInput) || budgetDefault });
      onUpdatePaidAi(res.allow_paid_ai, res.monthly_budget_default_cny);
      onNotify(res.allow_paid_ai ? "⚠️ 已持久化开启全局付费 AI 通道总开关！" : "🟢 已持久化锁定为免费网页实采模式（0 付费 API 消耗）！");
    } catch (err) {
      onNotify(`切换失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleToggleChannel(ch: ChannelRow) {
    try {
      const updated = await updateSystemChannelApi(ch.id, { is_active: !ch.is_active });
      onUpdateChannels(channels.map((c) => (c.id === ch.id ? { ...c, is_active: Boolean(updated.is_active) } : c)));
      onNotify(`通道「${ch.name}」已${updated.is_active ? "启用" : "停用"}！`);
    } catch (err) {
      onNotify(`操作失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleSaveChannel(e: React.FormEvent) {
    e.preventDefault();
    if (!editingCh) return;
    try {
      const updated = await updateSystemChannelApi(editingCh.id, {
        name: editingCh.name,
        model_id: editingCh.model_id,
        estimated_unit_cost_cny: Number(editingCh.estimated_unit_cost_cny ?? 0),
        is_active: Boolean(editingCh.is_active),
      });
      onUpdateChannels(
        channels.map((c) =>
          c.id === editingCh.id
            ? {
                ...c,
                name: String(updated.name),
                model_id: String(updated.model_id),
                estimated_unit_cost_cny: Number(updated.estimated_unit_cost_cny ?? 0),
                is_active: Boolean(updated.is_active),
              }
            : c
        )
      );
      setEditingCh(null);
      onNotify("已保存 AI 通道配置！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="col">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>🔌 6 大底层采集与净化引擎实时检测状态</h2>
            <p className="sub">内置免容器多引擎搜索、网页正文净化、无头浏览器深爬与图文识别，开箱即用</p>
          </div>
          <button className="btn sm primary" onClick={() => void onRefreshHealth()}>立即重新检测</button>
        </div>
        <div className="grid3">
          {[
            { k: "direct", l: "免容器原生多引擎搜索（常驻）", d: engines?.direct_web_searcher },
            { k: "traf", l: "网页正文智能净化引擎", d: engines?.trafilatura },
            { k: "c4", l: "无头浏览器动态深爬引擎", d: engines?.crawl4ai },
            { k: "ocr", l: "PDF / 画册表格与图片识别引擎", d: engines?.document_parser },
            { k: "sx", l: "可选本地搜索加速服务 (18080)", d: engines?.searxng },
            { k: "cd", l: "可选网页改版监控服务 (5000)", d: engines?.changedetection },
          ].map((it) => {
            const online = it.d?.status === "online";
            return (
              <div key={it.k} className={`kpi ${online ? "ok" : "warn"}`}>
                <div className="kpi-label">
                  <span>{it.l}</span>
                  <span className={`tag ${online ? "ok" : "neutral"}`}>{online ? "在线" : "未启容器"}</span>
                </div>
                <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 8 }}>协议备查：{it.d?.license || "开源组件"}</div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>AI 大模型通道与真付费总开关（默认月度预算上限：¥{budgetDefault}）</h2>
            <p className="sub">开关状态持久化写入 config/settings.yaml；关闭时严禁任何诊断/选词步骤静默调用付费大模型</p>
          </div>
          <div className="actions" style={{ gap: 10 }}>
            <input className="input" style={{ width: 95 }} type="number" min="1" step="50" value={budgetInput} onChange={(e) => setBudgetInput(e.target.value)} />
            <button className="btn sm" onClick={() => void handleTogglePaidSwitch(allowPaidAi)}>保存预算</button>
            <label className="switch">
              <input type="checkbox" checked={allowPaidAi} onChange={(e) => void handleTogglePaidSwitch(e.target.checked)} />
              <span className="slider" />
            </label>
          </div>
        </div>
        <div className={`notice ${allowPaidAi ? "warn" : "ok"}`}>
          {allowPaidAi
            ? "🟠 已持久化开启全局付费 AI 通道（仍受工作区月度预算与人工确认保护）。"
            : "🟢 当前已持久化锁定为「免费规则与公开网页深采模式（默认）」：0 付费 API 静默调用。"}
        </div>
        <table className="tbl">
          <thead>
            <tr>
              <th>通道名称</th><th>模型标识</th><th>类型</th><th>预估单价(元)</th><th>状态</th><th style={{ width: 140 }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {channels.map((ch) => (
              <tr key={ch.id}>
                <td><b>{ch.name || ch.id}</b></td>
                <td style={{ fontSize: 12 }}>{ch.model_id || "—"}</td>
                <td>{formatDisplayLabel(CHANNEL_KIND_LABELS, String(ch.kind || ""))}</td>
                <td>¥{Number(ch.estimated_unit_cost_cny ?? 0).toFixed(3)}</td>
                <td>
                  <span className={`tag ${ch.is_active ? "ok" : "neutral"}`}>{ch.is_active ? "已启用" : "停用"}</span>
                </td>
                <td>
                  <div className="actions" style={{ gap: 6 }}>
                    <button className="btn sm" onClick={() => setEditingCh({ ...ch })}>编辑</button>
                    <button className="btn sm" onClick={() => void handleToggleChannel(ch)}>
                      {ch.is_active ? "停用" : "启用"}
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        {editingCh && (
          <div className="modal-mask" onClick={() => setEditingCh(null)}>
            <div className="modal" style={{ maxWidth: 480 }} onClick={(e) => e.stopPropagation()}>
              <div className="modal-head">
                <h3>✏️ 编辑 AI 通道 · {editingCh.id}</h3>
                <button className="btn sm" onClick={() => setEditingCh(null)}>关闭</button>
              </div>
              <form onSubmit={(e) => void handleSaveChannel(e)}>
                <div className="modal-body col">
                  <div className="field">
                    <label>通道显示名称</label>
                    <input className="input" value={editingCh.name} onChange={(e) => setEditingCh({ ...editingCh, name: e.target.value })} required />
                  </div>
                  <div className="field">
                    <label>模型标识 (model_id)</label>
                    <input className="input" value={editingCh.model_id || ""} onChange={(e) => setEditingCh({ ...editingCh, model_id: e.target.value })} required />
                  </div>
                  <div className="field">
                    <label>预估单次调用单价（元）</label>
                    <input
                      className="input"
                      type="number"
                      step="0.001"
                      min="0"
                      value={editingCh.estimated_unit_cost_cny ?? 0}
                      onChange={(e) => setEditingCh({ ...editingCh, estimated_unit_cost_cny: Number(e.target.value) })}
                    />
                  </div>
                </div>
                <div className="modal-foot">
                  <button type="button" className="btn" onClick={() => setEditingCh(null)}>取消</button>
                  <button type="submit" className="btn primary">💾 保存通道</button>
                </div>
              </form>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
