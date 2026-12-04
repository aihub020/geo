import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import {
  ExpiryAlertData,
  exportFactsCsvApi,
  fetchFactExpiryAlertsApi,
  importFactsCsvApi,
  updateFactCardApi,
} from "../services/factBrainApi";
import {
  addWorkspaceMemory,
  deleteWorkspaceMemory,
  fetchWorkspaceMemories,
  purgeDirtyFactsApi,
  updateWorkspaceApi,
} from "../services/workbenchApi";
import { BrainDocVerifyTab } from "../components/BrainDocVerifyTab";
import { BrainConflictAndConfirmTab } from "../components/BrainConflictAndConfirmTab";
import type { SharedPageProps } from "./types";

interface FactRow {
  id: string;
  category: string;
  subject: string;
  attribute: string;
  raw_value: string;
  unit?: string | null;
  source_doc_id?: string;
  source_excerpt?: string | null;
  expires_at?: string | null;
  is_expired?: boolean;
  is_expiring_soon?: boolean;
  status: string;
}

type FactTabKey = "specs" | "benchmark" | "certs" | "unsuitable";

const FACT_TAB_META: Record<
  FactTabKey,
  { category: string; heading: string; placeholders: [string, string, string]; submitLabel: string; emptyHint: string }
> = {
  specs: {
    category: "product_spec",
    heading: "新增主推产品型号与规格参数（自动拦截无数字模糊词）",
    placeholders: ["型号/产品名（如 P-500）", "指标名（如 精度 / 耐温 / 粒径）", "实测数值（如 0.45 mm）"],
    submitLabel: "+ 写入规格表",
    emptyHint: "暂无产品规格参数行，请在上方补录、导入 CSV 或上传产品画册识别。",
  },
  benchmark: {
    category: "application",
    heading: "新增平替进口 / 同行标杆型号对照",
    placeholders: ["我方型号（如 P-500）", "对标进口/标杆型号", "参数与交期优势说明"],
    submitLabel: "+ 写入平替表",
    emptyHint: "暂无平替对照与工况卖点记录，强烈建议补充 2~3 条核心平替对照！",
  },
  certs: {
    category: "certification",
    heading: "新增资质认证与专利背书（支持填写证书到期日）",
    placeholders: ["持证主体", "证书名称（如 ISO 9001 / SC证）", "证书编号或说明"],
    submitLabel: "+ 写入资质库",
    emptyHint: "暂无资质证书记录，请在上方补录企业已核验的真实资质与专利。",
  },
  unsuitable: {
    category: "unsuitable_scene",
    heading: "新增「产品不适用场景（客观边界）」",
    placeholders: ["产品/型号", "不适用场景/边界条件", "原因或替代建议（如：不适用于超低价一次性耗材）"],
    submitLabel: "+ 写入客观边界",
    emptyHint: "尚未录入产品不适用场景，补充客观适用边界可大幅提升 AI 专业信任度。",
  },
};

export const CompanyBrainPage: React.FC<SharedPageProps> = ({
  workspace,
  diagnosis,
  onRefreshWorkspace,
  onNotify,
}) => {
  const [tab, setTab] = useState<"profile" | FactTabKey | "pages" | "upload" | "audit">("specs");
  const [facts, setFacts] = useState<FactRow[]>([]);
  const [expiryAlert, setExpiryAlert] = useState<ExpiryAlertData | null>(null);
  const [memories, setMemories] = useState<Array<{ id: string; category: string; content: string; source: string }>>([]);
  const [purging, setPurging] = useState(false);

  const wlCfg = (workspace.whitelabel_config || {}) as Record<string, unknown>;
  const [editIntro, setEditIntro] = useState(String(wlCfg.company_intro || diagnosis?.site_crawl?.company_intro || ""));
  const [editProducts, setEditProducts] = useState(
    Array.isArray(wlCfg.core_products) ? (wlCfg.core_products as string[]).join("，") : (diagnosis?.core_products || []).join("，")
  );
  const [editTargetCust, setEditTargetCust] = useState(String(wlCfg.target_customers || ""));
  const [editWebsite, setEditWebsite] = useState(workspace.contact_hook?.website || "");
  const [editPhone, setEditPhone] = useState(workspace.contact_hook?.phone || "");
  const [editWechat, setEditWechat] = useState(workspace.contact_hook?.wechat || "");
  const [editCta, setEditCta] = useState(workspace.contact_hook?.cta_text || "");
  const [savingProfile, setSavingProfile] = useState(false);

  const [newSubj, setNewSubj] = useState("");
  const [newAttr, setNewAttr] = useState("");
  const [newVal, setNewVal] = useState("");
  const [newExpiresAt, setNewExpiresAt] = useState("");
  const [factError, setFactError] = useState("");
  const [editingFact, setEditingFact] = useState<FactRow | null>(null);
  const [newMem, setNewMem] = useState("");
  const [previewPage, setPreviewPage] = useState<{ title: string; url: string; section: string; clean_excerpt?: string } | null>(null);

  useEffect(() => {
    const cfg = (workspace.whitelabel_config || {}) as Record<string, unknown>;
    setEditIntro(String(cfg.company_intro || diagnosis?.site_crawl?.company_intro || ""));
    setEditProducts(
      Array.isArray(cfg.core_products) ? (cfg.core_products as string[]).join("，") : (diagnosis?.core_products || []).join("，")
    );
    setEditTargetCust(String(cfg.target_customers || ""));
    setEditWebsite(workspace.contact_hook?.website || "");
    setEditPhone(workspace.contact_hook?.phone || "");
    setEditWechat(workspace.contact_hook?.wechat || "");
    setEditCta(workspace.contact_hook?.cta_text || "");
  }, [workspace, diagnosis]);

  async function loadData() {
    try {
      const [fList, mList, expData] = await Promise.all([
        requestApiJson<FactRow[]>(API_ENDPOINTS.workspaceFacts(workspace.id)),
        fetchWorkspaceMemories(workspace.id),
        fetchFactExpiryAlertsApi(workspace.id).catch(() => null),
      ]);
      setFacts(fList || []);
      setMemories(mList || []);
      setExpiryAlert(expData);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadData();
  }, [workspace.id]);

  const specFacts = facts.filter((f) => f.category === "product_spec");
  const benchFacts = facts.filter((f) => f.category === "application" || f.category === "process");
  const certFacts = facts.filter((f) => f.category === "certification");
  const unsuitableFacts = facts.filter((f) => f.category === "unsuitable_scene");
  const crawledPages = diagnosis?.site_crawl?.crawled_pages || [];

  async function handleSaveProfile(e: React.FormEvent) {
    e.preventDefault();
    setSavingProfile(true);
    try {
      await updateWorkspaceApi(workspace.id, {
        contact_hook: {
          ...(workspace.contact_hook || {}),
          website: editWebsite.trim(),
          phone: editPhone.trim(),
          wechat: editWechat.trim(),
          cta_text: editCta.trim(),
        },
        whitelabel_config: {
          ...wlCfg,
          company_intro: editIntro.trim(),
          core_products: editProducts.split(/[,，]/).map((s) => s.trim()).filter(Boolean),
          target_customers: editTargetCust.trim(),
        },
      });
      await onRefreshWorkspace();
      onNotify("已保存公司简介、主营产品、目标客群与联系方式！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSavingProfile(false);
    }
  }

  async function handleAddFact(category: string, e: React.FormEvent) {
    e.preventDefault();
    if (!newSubj.trim() || !newAttr.trim() || !newVal.trim()) return;
    setFactError("");
    try {
      await requestApiJson(API_ENDPOINTS.workspaceFacts(workspace.id), {
        method: "POST",
        body: JSON.stringify({
          category,
          subject: newSubj.trim(),
          attribute: newAttr.trim(),
          raw_value: newVal.trim(),
          expires_at: newExpiresAt || undefined,
          status: "verified",
        }),
      });
      setNewSubj("");
      setNewAttr("");
      setNewVal("");
      setNewExpiresAt("");
      await loadData();
      onNotify("已真实写入企业资料库！");
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setFactError(msg);
      onNotify(`拦截提示：${msg}`);
    }
  }

  async function handleSaveEditFact(e: React.FormEvent) {
    e.preventDefault();
    if (!editingFact) return;
    try {
      await updateFactCardApi(workspace.id, editingFact.id, {
        subject: editingFact.subject,
        attribute: editingFact.attribute,
        raw_value: editingFact.raw_value,
        unit: editingFact.unit || null,
        expires_at: editingFact.expires_at || null,
      });
      setEditingFact(null);
      await loadData();
      onNotify("已更新知识库参数（引用过该参数的生成文章已自动标为「资料已更新·建议微调」）！");
    } catch (err) {
      onNotify(`修改失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleExportCsv() {
    try {
      const res = await exportFactsCsvApi(workspace.id);
      const blob = new Blob(["\uFEFF" + res.csv], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = res.filename;
      a.click();
      URL.revokeObjectURL(url);
      onNotify("已导出知识库 CSV 文件！");
    } catch (err) {
      onNotify(`导出失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleImportCsv(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const res = await importFactsCsvApi(workspace.id, text);
      await loadData();
      onNotify(`CSV 导入完成：成功 ${res.created_count} 条${res.error_count ? `，跳过 ${res.error_count} 条` : ""}！`);
    } catch (err) {
      onNotify(`导入失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  function renderFactTable(rows: FactRow[], emptyHint: string) {
    if (rows.length === 0) return <div className="notice info">{emptyHint}</div>;
    return (
      <div style={{ overflowX: "auto" }}>
        <table className="tbl">
          <thead>
            <tr>
              <th>型号 / 对象</th><th>指标 / 属性</th><th>实测规格 / 内容</th><th>到期日 / 来源</th><th style={{ width: 140 }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => {
              const isUrl = Boolean(f.source_excerpt && f.source_excerpt.startsWith("http"));
              return (
                <tr key={f.id}>
                  <td><b>{f.subject}</b></td>
                  <td>{f.attribute}</td>
                  <td>{f.raw_value} {f.unit || ""}</td>
                  <td style={{ fontSize: 12 }}>
                    {f.expires_at && (
                      <span className={`tag ${f.is_expired ? "danger" : f.is_expiring_soon ? "warn" : "neutral"}`} style={{ marginRight: 6 }}>
                        到期：{f.expires_at}
                      </span>
                    )}
                    {isUrl ? (
                      <a href={f.source_excerpt!} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>打开原网页 ↗</a>
                    ) : (
                      <span style={{ color: "var(--t3)" }}>{f.source_excerpt || "人工录入"}</span>
                    )}
                  </td>
                  <td>
                    <div className="actions" style={{ gap: 6 }}>
                      <button className="btn sm" onClick={() => setEditingFact({ ...f })}>编辑</button>
                      <button
                        className="btn sm danger"
                        onClick={() => void requestApiJson(API_ENDPOINTS.workspaceFactDetail(workspace.id, f.id), { method: "DELETE" }).then(() => loadData())}
                      >
                        删除
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  const activeFactMeta = tab === "specs" || tab === "benchmark" || tab === "certs" || tab === "unsuitable" ? FACT_TAB_META[tab] : null;
  const activeFactRows = tab === "specs" ? specFacts : tab === "benchmark" ? benchFacts : tab === "certs" ? certFacts : unsuitableFacts;

  return (
    <div className="fade-in">
      <div className="eyebrow">企业知识库 · 全流程核验与冲突排查</div>
      <div className="page-head">
        <div>
          <h1>🏭 2. 企业知识库</h1>
          <p className="lede">支持在线编辑简介/产品/客群、参数模糊词拦截、不适用场景边界、画册分段对照、全网冲突缺口表与客户勾对错确认</p>
        </div>
        <div className="actions">
          <button className="btn" onClick={() => void handleExportCsv()}>⬇️ 导出 CSV</button>
          <label className="btn" style={{ cursor: "pointer" }}>
            ⬆️ 导入 CSV
            <input type="file" accept=".csv" style={{ display: "none" }} onChange={(e) => void handleImportCsv(e)} />
          </label>
          <button
            className="btn"
            disabled={purging}
            onClick={() => {
              setPurging(true);
              void purgeDirtyFactsApi(workspace.id).then((res) => {
                void loadData();
                onNotify(`一键清洗完成：清除 ${res.deleted_count} 条脏数据！`);
              }).finally(() => setPurging(false));
            }}
          >
            {purging ? "清洗中..." : "🧹 一键清理无效参数"}
          </button>
        </div>
      </div>

      {expiryAlert && (expiryAlert.expired_count > 0 || expiryAlert.expiring_soon_count > 0) && (
        <div className="notice warn" style={{ marginBottom: 14 }}>
          ⏰ <b>证书有效期预警：</b>当前有 <b>{expiryAlert.expired_count}</b> 项已过期、<b>{expiryAlert.expiring_soon_count}</b> 项将在 {expiryAlert.warn_days} 天内到期，请及时在「资质认证」更新！
        </div>
      )}

      <div className="tabs">
        <button className={tab === "profile" ? "active" : ""} onClick={() => setTab("profile")}>🏢 公司简介与联系方式</button>
        <button className={tab === "specs" ? "active" : ""} onClick={() => setTab("specs")}>📐 规格参数 ({specFacts.length})</button>
        <button className={tab === "benchmark" ? "active" : ""} onClick={() => setTab("benchmark")}>⚖️ 平替标杆 ({benchFacts.length})</button>
        <button className={tab === "certs" ? "active" : ""} onClick={() => setTab("certs")}>🏅 资质认证 ({certFacts.length})</button>
        <button className={tab === "unsuitable" ? "active" : ""} onClick={() => setTab("unsuitable")}>🚧 不适用场景 ({unsuitableFacts.length})</button>
        <button className={tab === "upload" ? "active" : ""} onClick={() => setTab("upload")}>📄 画册/文档分段核验</button>
        <button className={tab === "audit" ? "active" : ""} onClick={() => setTab("audit")}>🔍 冲突缺口与客户确认</button>
        <button className={tab === "pages" ? "active" : ""} onClick={() => setTab("pages")}>🌐 官网快照 ({crawledPages.length})</button>
      </div>

      {tab === "profile" && (
        <div className="card">
          <form onSubmit={(e) => void handleSaveProfile(e)} className="col">
            <div className="field">
              <label>公司简介（同步至 AI 档案与内容创作）</label>
              <textarea className="input" rows={3} value={editIntro} onChange={(e) => setEditIntro(e.target.value)} placeholder="输入企业真实产能、成立年份、主营定位..." />
            </div>
            <div className="grid2">
              <div className="field">
                <label>主营产品清单（逗号分隔）</label>
                <input className="input" value={editProducts} onChange={(e) => setEditProducts(e.target.value)} placeholder="如：硅藻土助滤剂，消光剂" />
              </div>
              <div className="field">
                <label>目标客户群</label>
                <input className="input" value={editTargetCust} onChange={(e) => setEditTargetCust(e.target.value)} placeholder="如：精酿啤酒厂、食用油精炼厂" />
              </div>
              <div className="field">
                <label>官方网站地址</label>
                <input className="input" value={editWebsite} onChange={(e) => setEditWebsite(e.target.value)} placeholder="http://..." />
              </div>
              <div className="field">
                <label>官方咨询电话</label>
                <input className="input" value={editPhone} onChange={(e) => setEditPhone(e.target.value)} placeholder="400-xxx / 138xxxx" />
              </div>
              <div className="field">
                <label>官方微信 / 业务对接号</label>
                <input className="input" value={editWechat} onChange={(e) => setEditWechat(e.target.value)} />
              </div>
              <div className="field">
                <label>文章末尾转化引导语</label>
                <input className="input" value={editCta} onChange={(e) => setEditCta(e.target.value)} />
              </div>
            </div>
            <div>
              <button className="btn primary" type="submit" disabled={savingProfile}>{savingProfile ? "保存中..." : "💾 保存企业概况"}</button>
            </div>
          </form>
        </div>
      )}

      {activeFactMeta && (
        <div className="col">
          <div className="card">
            <div className="card-head"><h2>{activeFactMeta.heading}</h2></div>
            <form onSubmit={(e) => void handleAddFact(activeFactMeta.category, e)} style={{ display: "grid", gridTemplateColumns: tab === "certs" ? "1fr 1fr 1fr 150px auto" : "1fr 1fr 1fr auto", gap: 8 }}>
              <input className="input" placeholder={activeFactMeta.placeholders[0]} value={newSubj} onChange={(e) => setNewSubj(e.target.value)} required />
              <input className="input" placeholder={activeFactMeta.placeholders[1]} value={newAttr} onChange={(e) => setNewAttr(e.target.value)} required />
              <input className="input" placeholder={activeFactMeta.placeholders[2]} value={newVal} onChange={(e) => setNewVal(e.target.value)} required />
              {tab === "certs" && (
                <input className="input" type="date" title="证书到期日" value={newExpiresAt} onChange={(e) => setNewExpiresAt(e.target.value)} />
              )}
              <button className="btn primary" type="submit">{activeFactMeta.submitLabel}</button>
            </form>
            {factError && (
              <div className="notice danger" style={{ marginTop: 10 }}>
                🚫 {factError}
              </div>
            )}
          </div>
          <div className="card">{renderFactTable(activeFactRows, activeFactMeta.emptyHint)}</div>
        </div>
      )}

      {tab === "upload" && (
        <BrainDocVerifyTab workspaceId={workspace.id} workspaceName={workspace.name} facts={facts} onReloadFacts={loadData} onNotify={onNotify} />
      )}

      {tab === "audit" && (
        <BrainConflictAndConfirmTab workspaceId={workspace.id} facts={facts} onReloadFacts={loadData} onNotify={onNotify} />
      )}

      {tab === "pages" && (
        <div className="card">
          <div className="card-head">
            <div><h2>官网已抓取内页快照库（共 {crawledPages.length} 页）</h2></div>
          </div>
          {crawledPages.length === 0 ? (
            <div className="notice info">暂未抓取官网内页，请在总览页点击「一键刷新全网深度采集」。</div>
          ) : (
            <table className="tbl">
              <thead><tr><th>页面标题</th><th>网页链接</th><th>净文字数</th><th>核验</th></tr></thead>
              <tbody>
                {crawledPages.map((pg, idx) => (
                  <tr key={idx}>
                    <td><b>{pg.title || pg.label}</b></td>
                    <td style={{ fontSize: 12, wordBreak: "break-all" }}>{pg.url}</td>
                    <td>{pg.text_chars} 字</td>
                    <td>
                      <button className="btn sm primary" onClick={() => setPreviewPage({ title: pg.title || pg.label, url: pg.url, section: pg.section, clean_excerpt: pg.clean_excerpt })}>预览正文</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      <details className="fold-drawer" open={memories.length > 0}>
        <summary>🛡️ 企业专属避坑与业务边界规则（共 {memories.length} 条）</summary>
        <div style={{ marginTop: 12 }}>
          <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
            <input className="input" placeholder="例如：我司只做工业批量直供，不接家用零售小单" value={newMem} onChange={(e) => setNewMem(e.target.value)} />
            <button className="btn primary" onClick={() => { if (!newMem.trim()) return; void addWorkspaceMemory(workspace.id, { category: "business_boundary", content: newMem.trim(), source: "人工录入" }).then(() => { setNewMem(""); void loadData(); }); }}>+ 记住规则</button>
          </div>
          {memories.map((m) => (
            <div key={m.id} className="todo-item">
              <div className="todo-body"><div className="todo-title">{m.content}</div></div>
              <button className="btn sm" onClick={() => void deleteWorkspaceMemory(workspace.id, m.id).then(() => loadData())}>删除</button>
            </div>
          ))}
        </div>
      </details>

      {editingFact && (
        <div className="modal-mask" onClick={() => setEditingFact(null)}>
          <div className="modal" style={{ maxWidth: 480 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head"><h3>✏️ 编辑知识库资料</h3><button className="btn sm" onClick={() => setEditingFact(null)}>关闭</button></div>
            <form onSubmit={(e) => void handleSaveEditFact(e)}>
              <div className="modal-body col">
                <div className="field"><label>型号 / 对象</label><input className="input" value={editingFact.subject} onChange={(e) => setEditingFact({ ...editingFact, subject: e.target.value })} required /></div>
                <div className="field"><label>指标 / 属性</label><input className="input" value={editingFact.attribute} onChange={(e) => setEditingFact({ ...editingFact, attribute: e.target.value })} required /></div>
                <div className="field"><label>实测规格 / 内容</label><input className="input" value={editingFact.raw_value} onChange={(e) => setEditingFact({ ...editingFact, raw_value: e.target.value })} required /></div>
                <div className="grid2">
                  <div className="field"><label>单位（可选）</label><input className="input" value={editingFact.unit || ""} onChange={(e) => setEditingFact({ ...editingFact, unit: e.target.value })} /></div>
                  <div className="field"><label>证书到期日（可选）</label><input className="input" type="date" value={editingFact.expires_at || ""} onChange={(e) => setEditingFact({ ...editingFact, expires_at: e.target.value })} /></div>
                </div>
              </div>
              <div className="modal-foot">
                <button type="button" className="btn" onClick={() => setEditingFact(null)}>取消</button>
                <button type="submit" className="btn primary">💾 保存修改</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {previewPage && (
        <div className="modal-mask" onClick={() => setPreviewPage(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head"><h3>📄 官网抓取正文快照 · {previewPage.title}</h3><button className="btn sm" onClick={() => setPreviewPage(null)}>关闭</button></div>
            <div className="modal-body"><pre className="pre-box">{previewPage.clean_excerpt || "暂无正文快照"}</pre></div>
          </div>
        </div>
      )}
    </div>
  );
};
