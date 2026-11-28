import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { WorkbenchPageKey } from "../config/navigationConfig";
import { requestApiJson } from "../services/apiClient";
import { WorkspaceItem } from "../services/workspaceApi";
import {
  FullDiagnosisSummary,
  addWorkspaceMemory,
  deepCrawlWorkspaceApi,
  deleteWorkspaceMemory,
  fetchWorkspaceMemories,
} from "../services/workbenchApi";

export interface SharedPageProps {
  workspace: WorkspaceItem;
  diagnosis: FullDiagnosisSummary | null;
  onRefreshWorkspace: () => Promise<void>;
  onJump: (page: WorkbenchPageKey, context?: { topic?: string; weakness?: string }) => void;
  onNotify: (msg: string) => void;
}

/* ============================================================================
 * 1. 问题总单与全景导诊 (home)
 * ========================================================================== */
export const HomeOverviewPage: React.FC<SharedPageProps> = ({
  workspace,
  diagnosis,
  onRefreshWorkspace,
  onJump,
  onNotify,
}) => {
  const [doneIds, setDoneIds] = useState<Record<string, boolean>>({});
  const [crawling, setCrawling] = useState(false);

  const platforms = diagnosis?.platform_probe?.platforms || [];
  const blankPlatforms = platforms.filter((p) => !p.detected && p.category !== "ai");
  const competitors = diagnosis?.competitors || [];
  const blueOcean = diagnosis?.blue_ocean_cards || [];
  const intro = diagnosis?.site_crawl?.company_intro || "点击右上角「重新深度采集」或前往资料库补充企业简介";
  const products = diagnosis?.core_products || workspace.exclusive_scope?.products || [];
  const certs = diagnosis?.site_crawl?.certifications || [];

  const todoList = [
    ...(diagnosis?.site_crawl?.reachable === false
      ? [
          {
            id: "todo-site",
            severity: "高优丢单",
            title: "企业官网尚未连通或未填写，AI 缺少最权威的官方信息来源",
            desc: "建议立刻在企业基本资料库核对官网网址，或生成《发给建站技术员的修改清单》并用说明书子站补位。",
            target: "audit" as WorkbenchPageKey,
          },
        ]
      : []),
    ...blankPlatforms.slice(0, 3).map((p) => ({
      id: `todo-plat-${p.key}`,
      severity: "高权空白",
      title: `「${p.name}」暂未检出贵司公开内容（${p.cost_tag}）`,
      desc: p.diag_card.prescription,
      target: "content" as WorkbenchPageKey,
      topic: `${products[0] || workspace.name} 源头厂家与核心参数选型`,
    })),
    ...competitors.slice(0, 2).map((c) => ({
      id: `todo-comp-${c.name}`,
      severity: "同行抢单",
      title: `同行「${c.name}」在前排高频出现（${c.appear_count} 次），需针对性扒皮反超`,
      desc: c.page_dissection?.blind_spots?.[0] || "进入同行拆解台，一键扒出对手网页盲区生成超越稿。",
      target: "competitors" as WorkbenchPageKey,
    })),
  ];

  async function handleDeepCrawl() {
    setCrawling(true);
    try {
      const res = await deepCrawlWorkspaceApi(workspace.id);
      await onRefreshWorkspace();
      onNotify(
        `已完成全网免费深度采集：深爬官网 ${res.stats.crawled_pages} 页，入库资料 ${res.stats.facts_created} 条，发现同行 ${res.stats.competitors_created} 家！`
      );
    } catch (err) {
      onNotify(`深度采集失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCrawling(false);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">00 总览导诊 · 发现问题 → 一键直达解决</div>
      <div className="page-head">
        <div>
          <h1>🎯 {workspace.name} · 问题总单与全景导诊</h1>
          <p className="lede">按耽误拿单严重度排好优先级，所有数字、平台卡片与问题行均可直接点击跳进对应实操台。</p>
        </div>
        <div className="actions">
          <button className="btn primary" disabled={crawling} onClick={() => void handleDeepCrawl()}>
            {crawling ? "正在免费全网深爬..." : "🔄 一键刷新全网深度采集"}
          </button>
        </div>
      </div>

      {/* 顶部企业抓取基本盘摘要条 */}
      <div
        className="card"
        style={{ marginBottom: 20, cursor: "pointer", borderLeft: "4px solid var(--brand)" }}
        onClick={() => onJump("brain")}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
          <div style={{ flex: 1, minWidth: 260 }}>
            <div style={{ fontSize: 13, fontWeight: 700, color: "var(--brand)", marginBottom: 4 }}>
              🏭 官网/全网真实抓回的企业底牌（点击核改资料库 →）
            </div>
            <div style={{ fontSize: 14, color: "var(--t1)" }}>{intro}</div>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
              {products.slice(0, 5).map((p) => (
                <span key={p} className="tag brand">
                  主营：{p}
                </span>
              ))}
              {certs.slice(0, 4).map((c) => (
                <span key={c} className="tag ok">
                  资质：{c}
                </span>
              ))}
            </div>
          </div>
          <button className="btn sm">核改企业资料 →</button>
        </div>
      </div>

      {/* 4 枚可点击核心 KPI */}
      <div className="grid4" style={{ marginBottom: 20 }}>
        <div className="kpi" style={{ cursor: "pointer" }} onClick={() => onJump("brain")}>
          <div className="kpi-label">已入库企业参数/资料</div>
          <div className="kpi-val">{diagnosis?.stats?.facts_created ?? 0}</div>
          <div className="kpi-sub">官网深爬 {diagnosis?.stats?.crawled_pages ?? 0} 页 → 点击管理</div>
        </div>
        <div className="kpi ok" style={{ cursor: "pointer" }} onClick={() => onJump("audit")}>
          <div className="kpi-label">已覆盖公开阵地</div>
          <div className="kpi-val">
            {diagnosis?.platform_probe?.covered_count ?? 0}
            <small>/ {diagnosis?.platform_probe?.total_probed ?? 0}</small>
          </div>
          <div className="kpi-sub">空白阵地 {blankPlatforms.length} 个 → 去体检补位</div>
        </div>
        <div className="kpi danger" style={{ cursor: "pointer" }} onClick={() => onJump("competitors")}>
          <div className="kpi-label">识别真实抢单同行</div>
          <div className="kpi-val">{competitors.length}</div>
          <div className="kpi-sub">支持自定义列对比 → 去扒皮反超</div>
        </div>
        <div className="kpi warn" style={{ cursor: "pointer" }} onClick={() => onJump("keywords")}>
          <div className="kpi-label">已挖掘买家采购词</div>
          <div className="kpi-val">{diagnosis?.keywords?.length ?? 0}</div>
          <div className="kpi-sub">真实下拉联想词 → 去挑选写稿</div>
        </div>
      </div>

      <div className="dash">
        {/* 左侧：待解决问题总单 */}
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>《待解决问题总单》（按耽误赚钱严重度排序）</h2>
                <p className="sub">勾选可标记已处理，点击右侧「去解决 →」直达对应工作台</p>
              </div>
              <span className="tag danger">{todoList.length} 项待办</span>
            </div>
            {todoList.length === 0 ? (
              <div className="notice ok">当前暂无紧急待办，可前往「分平台内容生产车间」持续铺设专业内容！</div>
            ) : (
              todoList.map((item) => (
                <div key={item.id} className={`todo-item ${doneIds[item.id] ? "done" : ""}`}>
                  <input
                    type="checkbox"
                    className="todo-chk"
                    checked={Boolean(doneIds[item.id])}
                    onChange={(e) => setDoneIds((prev) => ({ ...prev, [item.id]: e.target.checked }))}
                  />
                  <div className="todo-body">
                    <div className="todo-title">
                      <span className="tag danger">{item.severity}</span>
                      <span>{item.title}</span>
                    </div>
                    <div className="todo-desc">{item.desc}</div>
                  </div>
                  <button
                    className="btn sm primary"
                    onClick={() => onJump(item.target, "topic" in item ? { topic: item.topic } : undefined)}
                  >
                    去解决 →
                  </button>
                </div>
              ))
            )}
          </div>

          {/* 已启用全网阵地健康矩阵（可点击网格） */}
          <div className="card">
            <div className="card-head">
              <div>
                <h2>全网阵地覆盖矩阵（点击任意平台直跳体检详情）</h2>
                <p className="sub">绿色为已检出公开内容，黄色为免费空白阵地，灰色为待插件补抓</p>
              </div>
              <button className="btn sm ghost" onClick={() => onJump("audit")}>
                查看全部四步闭环体检 →
              </button>
            </div>
            <div className="grid4" style={{ gap: 10 }}>
              {platforms.slice(0, 12).map((p) => (
                <div
                  key={p.key}
                  className="step-box"
                  style={{
                    cursor: "pointer",
                    borderColor: p.detected ? "#BCE3D3" : p.category === "ai" ? "var(--line)" : "#F3E5C8",
                    background: p.detected ? "#F6FCF9" : p.category === "ai" ? "var(--card-sub)" : "#FFFDF7",
                  }}
                  onClick={() => onJump("audit")}
                >
                  <div style={{ fontWeight: 700, fontSize: 13, color: "var(--t1)" }}>{p.name}</div>
                  <div style={{ fontSize: 12, marginTop: 4, color: p.detected ? "var(--ok)" : "var(--warn)" }}>
                    {p.detected ? `✅ 已检出 ${p.hit_count} 条` : p.category === "ai" ? "🧩 待插件实测" : "⚠️ 空白待布局"}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* 右侧：同行抢单对比条 + 蓝海快报 */}
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>我方 vs 真实同行曝光对比</h2>
                <p className="sub">点击进入同行拆解与动态对比表</p>
              </div>
              <button className="btn sm ghost" onClick={() => onJump("competitors")}>
                去拆解 →
              </button>
            </div>
            <div className="bar-row" style={{ cursor: "pointer" }} onClick={() => onJump("competitors")}>
              <span>{workspace.name.slice(0, 8)}</span>
              <div className="track">
                <i
                  style={{
                    width: `${Math.min(100, Math.max(15, (diagnosis?.platform_probe?.covered_count ?? 1) * 12))}%`,
                    background: "var(--brand)",
                  }}
                />
              </div>
              <span style={{ color: "var(--brand)" }}>{diagnosis?.platform_probe?.covered_count ?? 0} 阵地</span>
            </div>
            {competitors.slice(0, 4).map((c) => (
              <div
                key={c.name}
                className="bar-row"
                style={{ cursor: "pointer" }}
                onClick={() => onJump("competitors")}
              >
                <span>{c.name.slice(0, 8)}</span>
                <div className="track">
                  <i style={{ width: `${Math.min(100, Math.max(20, c.appear_count * 25))}%`, background: "var(--c-comp)" }} />
                </div>
                <span style={{ color: "var(--t3)" }}>检出 {c.appear_count} 次</span>
              </div>
            ))}
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>近期高潜蓝海商机快报</h2>
                <p className="sub">避开通用大词内卷，点击查看详情并采纳</p>
              </div>
              <button className="btn sm ghost" onClick={() => onJump("radar")}>
                全部蓝海 →
              </button>
            </div>
            {blueOcean.slice(0, 3).map((b, i) => (
              <div
                key={i}
                className="step-box"
                style={{ marginBottom: 10, cursor: "pointer" }}
                onClick={() => onJump("radar")}
              >
                <h4>
                  {b.niche} · {b.opportunity_score} 分
                </h4>
                <p>{b.why_fit}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};

/* ============================================================================
 * 2. 企业基本资料库 (brain)
 * ========================================================================== */
export const CompanyBrainPage: React.FC<SharedPageProps> = ({ workspace, diagnosis, onNotify }) => {
  const [tab, setTab] = useState<"facts" | "upload">("facts");
  const [facts, setFacts] = useState<Array<{ id: string; category: string; subject: string; attribute: string; raw_value: string; source_excerpt?: string; status: string }>>([]);
  const [memories, setMemories] = useState<Array<{ id: string; category: string; content: string; source: string }>>([]);
  const [newSubj, setNewSubj] = useState("");
  const [newAttr, setNewAttr] = useState("");
  const [newVal, setNewVal] = useState("");
  const [newCat, setNewCat] = useState("product_spec");
  const [newMem, setNewMem] = useState("");
  const [uploading, setUploading] = useState(false);

  async function loadData() {
    try {
      const [fList, mList] = await Promise.all([
        requestApiJson<typeof facts>(API_ENDPOINTS.workspaceFacts(workspace.id)),
        fetchWorkspaceMemories(workspace.id),
      ]);
      setFacts(fList || []);
      setMemories(mList || []);
    } catch {
      // ignore initial empty
    }
  }

  useEffect(() => {
    void loadData();
  }, [workspace.id]);

  async function handleAddFact(e: React.FormEvent) {
    e.preventDefault();
    if (!newSubj.trim() || !newAttr.trim() || !newVal.trim()) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceFacts(workspace.id), {
        method: "POST",
        body: JSON.stringify({
          category: newCat,
          subject: newSubj.trim(),
          attribute: newAttr.trim(),
          raw_value: newVal.trim(),
          status: "verified",
        }),
      });
      setNewSubj("");
      setNewAttr("");
      setNewVal("");
      await loadData();
      onNotify("已新增企业参数/资料卡，内容生产车间将自动引用！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleDeleteFact(id: string) {
    try {
      await requestApiJson(API_ENDPOINTS.workspaceFactDetail(workspace.id, id), { method: "DELETE" });
      await loadData();
      onNotify("已删除该条参数记录。");
    } catch (err) {
      onNotify(`删除失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleUploadDoc(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const uploaded = await requestApiJson<{ id: string; filename: string }>(
        API_ENDPOINTS.workspaceDocumentUpload(workspace.id),
        { method: "POST", body: form },
        60000
      );
      await requestApiJson(API_ENDPOINTS.documentParse(uploaded.id), { method: "POST" }, 60000);
      await loadData();
      onNotify(`已上传并识别「${uploaded.filename}」，提取的参数已自动填入企业基本资料库！`);
    } catch (err) {
      onNotify(`画册识别提示：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setUploading(false);
    }
  }

  async function handleAddMemory() {
    if (!newMem.trim()) return;
    try {
      await addWorkspaceMemory(workspace.id, { category: "business_boundary", content: newMem.trim(), source: "人工录入" });
      setNewMem("");
      await loadData();
      onNotify("已写入企业专属避坑与业务边界规则！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">01 企业与词 · 官网自动拆解 + 随时手改增补</div>
      <div className="page-head">
        <div>
          <h1>🏭 企业基本资料库</h1>
          <p className="lede">
            官网深爬自动提取的公司简介、产品型号、规格参数表与资质证书均已汇总在此，随时可增删改，也可上传产品画册/检测单自动识别核对。
          </p>
        </div>
      </div>

      <div className="grid4" style={{ marginBottom: 20 }}>
        <div className="kpi">
          <div className="kpi-label">已存企业资料/参数条数</div>
          <div className="kpi-val">{facts.length}</div>
          <div className="kpi-sub">写稿与排雷的唯一事实依据</div>
        </div>
        <div className="kpi ok">
          <div className="kpi-label">官网已识别产品线</div>
          <div className="kpi-val">{diagnosis?.site_crawl?.products?.length ?? 0}</div>
          <div className="kpi-sub">自动从产品中心与标题提取</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">官网提取资质认证</div>
          <div className="kpi-val">{diagnosis?.site_crawl?.certifications?.length ?? 0}</div>
          <div className="kpi-sub">{(diagnosis?.site_crawl?.certifications || []).slice(0, 3).join("、") || "待补充"}</div>
        </div>
        <div className="kpi warn">
          <div className="kpi-label">业务边界与避坑规则</div>
          <div className="kpi-val">{memories.length}</div>
          <div className="kpi-sub">避免 AI 写错口径或推错订单</div>
        </div>
      </div>

      <div className="tabs">
        <button className={tab === "facts" ? "active" : ""} onClick={() => setTab("facts")}>
          📋 企业与产品参数总表（{facts.length}）
        </button>
        <button className={tab === "upload" ? "active" : ""} onClick={() => setTab("upload")}>
          📄 产品画册与检测单自动识别核对
        </button>
      </div>

      {tab === "facts" ? (
        <div className="col">
          <div className="card">
            <div className="card-head">
              <h2>极速增补企业/产品参数（30 秒补全，无需先传 PDF）</h2>
            </div>
            <form onSubmit={(e) => void handleAddFact(e)} className="grid4">
              <select className="select" value={newCat} onChange={(e) => setNewCat(e.target.value)}>
                <option value="product_spec">产品型号与规格参数</option>
                <option value="certification">资质认证与检测报告</option>
                <option value="company_profile">公司实力与产能/仓库</option>
                <option value="application">适用工况与平替对照</option>
              </select>
              <input className="input" placeholder="产品型号/对象（如 CQB50-32）" value={newSubj} onChange={(e) => setNewSubj(e.target.value)} required />
              <input className="input" placeholder="指标名（如 最高耐温 / 平替牌号）" value={newAttr} onChange={(e) => setNewAttr(e.target.value)} required />
              <div style={{ display: "flex", gap: 8 }}>
                <input className="input" placeholder="具体数值/说明（如 150℃）" value={newVal} onChange={(e) => setNewVal(e.target.value)} required />
                <button className="btn primary" type="submit">
                  + 入库
                </button>
              </div>
            </form>
          </div>

          <div className="card">
            <div className="card-head">
              <h2>主推型号规格与企业底牌总表</h2>
            </div>
            {facts.length === 0 ? (
              <div className="notice info">当前暂无资料卡。可在上方极速补录，或在总览页点「一键刷新全网深度采集」从官网自动抓取。</div>
            ) : (
              <div style={{ overflowX: "auto" }}>
                <table className="tbl">
                  <thead>
                    <tr>
                      <th>类别</th>
                      <th>对象/型号</th>
                      <th>参数/属性</th>
                      <th>实测值/内容</th>
                      <th>来源页</th>
                      <th>操作</th>
                    </tr>
                  </thead>
                  <tbody>
                    {facts.map((f) => (
                      <tr key={f.id}>
                        <td>
                          <span className="tag brand">{f.category}</span>
                        </td>
                        <td>
                          <b>{f.subject}</b>
                        </td>
                        <td>{f.attribute}</td>
                        <td>{f.raw_value}</td>
                        <td style={{ fontSize: 12, color: "var(--t3)", maxWidth: 200, wordBreak: "break-all" }}>
                          {f.source_excerpt || "手动录入"}
                        </td>
                        <td>
                          <button className="btn sm" onClick={() => void handleDeleteFact(f.id)}>
                            删除
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      ) : (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>上传产品画册 / 检测报告 / Word 规格表</h2>
              <p className="sub">系统已内置本地表格与扫描图片识别引擎（支持 .pdf / .docx / .txt / .md），自动拆解参数并标明页码</p>
            </div>
          </div>
          <input type="file" accept=".pdf,.docx,.txt,.md" disabled={uploading} onChange={(e) => void handleUploadDoc(e)} />
          {uploading && <div className="notice info" style={{ marginTop: 12 }}>正在本地识别画册文本与表格，请稍候...</div>}
        </div>
      )}

      {/* 企业专属避坑与业务边界规则（折叠区，全白话） */}
      <details className="fold-drawer" open={memories.length > 0}>
        <summary>🛡️ 企业专属避坑与业务边界规则（写明不接什么单、禁用什么口径，共 {memories.length} 条）</summary>
        <div style={{ marginTop: 14 }}>
          <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
            <input
              className="input"
              placeholder="例如：我司只做工业批量定制，不接个人零售小单；严禁承诺绝对零故障"
              value={newMem}
              onChange={(e) => setNewMem(e.target.value)}
            />
            <button className="btn primary" onClick={() => void handleAddMemory()}>
              + 记住规则
            </button>
          </div>
          {memories.map((m) => (
            <div key={m.id} className="todo-item">
              <div className="todo-body">
                <div className="todo-title">{m.content}</div>
                <div className="todo-desc">来源：{m.source}</div>
              </div>
              <button
                className="btn sm"
                onClick={() => {
                  void deleteWorkspaceMemory(workspace.id, m.id).then(() => loadData());
                }}
              >
                删除
              </button>
            </div>
          ))}
        </div>
      </details>
    </div>
  );
};

/* ============================================================================
 * 3. 采购词库与痛点挖掘 (keywords)
 * ========================================================================== */
export const KeywordsPage: React.FC<SharedPageProps> = ({ workspace, onRefreshWorkspace, onJump, onNotify }) => {
  const [questions, setQuestions] = useState<Array<{ id: string; text: string; intent: string; quadrant: string; source_type: string }>>([]);
  const [newQ, setNewQ] = useState("");
  const [mining, setMining] = useState(false);

  async function loadQuestions() {
    try {
      const list = await requestApiJson<typeof questions>(API_ENDPOINTS.workspaceQuestions(workspace.id));
      setQuestions(list || []);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadQuestions();
  }, [workspace.id]);

  async function handleAddQuestion(e: React.FormEvent) {
    e.preventDefault();
    if (!newQ.trim()) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceQuestions(workspace.id), {
        method: "POST",
        body: JSON.stringify({ text: newQ.trim(), intent: "supplier", buyer_role: "procurement" }),
      });
      setNewQ("");
      await loadQuestions();
      onNotify("已手动补录采购词！");
    } catch (err) {
      onNotify(`补录失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleMineSuggest() {
    setMining(true);
    try {
      const res = await deepCrawlWorkspaceApi(workspace.id);
      await Promise.all([loadQuestions(), onRefreshWorkspace()]);
      onNotify(`已从百度/搜狗/1688 真实下拉与问答抓回并分级，新增高意向采购词 ${res.stats.keywords_created} 条！`);
    } catch (err) {
      onNotify(`挖词失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setMining(false);
    }
  }

  const intentLabel: Record<string, string> = {
    supplier: "找源头厂家",
    pricing: "问价格比价",
    selection: "看参数选型",
    troubleshooting: "售后故障排障",
    comparison: "品牌与同行对比",
    compliance: "查资质标准",
  };
  const quadLabel: Record<string, { txt: string; cls: string }> = {
    blue_ocean: { txt: "🟢 空白易抢词", cls: "ok" },
    competitor_steal: { txt: "🔴 同行霸榜必争词", cls: "danger" },
    high_heat: { txt: "🟡 高热混战词", cls: "warn" },
    unclassified: { txt: "🟡 待验证词", cls: "neutral" },
  };

  return (
    <div className="fade-in">
      <div className="eyebrow">01 企业与词 · 真实下拉联想词 + 买家痛点分级</div>
      <div className="page-head">
        <div>
          <h1>🔍 采购词库与痛点挖掘</h1>
          <p className="lede">自动从百度、搜狗、1688 下拉联想及知乎问答抓回买家真实搜法，点任意词右侧「去写内容 →」直接带词进入生产车间。</p>
        </div>
        <div className="actions">
          <button className="btn primary" disabled={mining} onClick={() => void handleMineSuggest()}>
            {mining ? "正在抓取真实下拉词..." : "⚡ 一键抓取真实下拉与痛点词"}
          </button>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <form onSubmit={(e) => void handleAddQuestion(e)} style={{ display: "flex", gap: 10 }}>
          <input
            className="input"
            placeholder="手动补充客户常问的问题（例如：氟塑料磁力泵空转烧轴怎么解决？）"
            value={newQ}
            onChange={(e) => setNewQ(e.target.value)}
          />
          <button className="btn primary" type="submit">
            + 补词入库
          </button>
        </form>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>已入库采购词与痛点追问（共 {questions.length} 条）</h2>
        </div>
        {questions.length === 0 ? (
          <div className="notice info">暂无采购词，请点击右上角「⚡ 一键抓取真实下拉与痛点词」自动采集。</div>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>买家真实提问 / 采购词</th>
                <th>提问意图</th>
                <th>抢词价值分级</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {questions.map((q) => {
                const qb = quadLabel[q.quadrant] || quadLabel.unclassified;
                return (
                  <tr key={q.id}>
                    <td>
                      <b>{q.text}</b>
                    </td>
                    <td>
                      <span className="tag brand">{intentLabel[q.intent] || "综合采购"}</span>
                    </td>
                    <td>
                      <span className={`tag ${qb.cls}`}>{qb.txt}</span>
                    </td>
                    <td>
                      <button className="btn sm primary" onClick={() => onJump("content", { topic: q.text })}>
                        去写内容 →
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};

/* ============================================================================
 * 4. 行业行情与蓝海挖掘 (radar)
 * ========================================================================== */
export const RadarPage: React.FC<SharedPageProps> = ({ workspace, diagnosis, onJump, onNotify }) => {
  const cards = diagnosis?.blue_ocean_cards || [];

  async function handleAdopt(niche: string) {
    try {
      await requestApiJson(API_ENDPOINTS.workspaceQuestions(workspace.id), {
        method: "POST",
        body: JSON.stringify({ text: `${niche}怎么选型？靠谱源头厂家有哪些？`, intent: "selection", buyer_role: "engineer" }),
      });
      onNotify(`已采纳「${niche}」并生成采购词，正在前往内容生产车间！`);
      onJump("content", { topic: niche });
    } catch (err) {
      onNotify(`采纳失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleDismiss(niche: string) {
    try {
      await addWorkspaceMemory(workspace.id, {
        category: "business_boundary",
        content: `不适合本厂方向：${niche}`,
        source: "蓝海机会卡驳回",
      });
      onNotify(`已记录「${niche}」不适合本厂，后续将避免重复推荐。`);
    } catch (err) {
      onNotify(`记录失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">01 企业与词 · 数据驱动跨行业蓝海切入</div>
      <div className="page-head">
        <div>
          <h1>🧭 行业行情与蓝海挖掘</h1>
          <p className="lede">基于真实搜索信号、同行内容空白度与本企业资质参数动态计算，每张机会卡均附真实外部网页出处。</p>
        </div>
      </div>

      {cards.length === 0 ? (
        <div className="notice info">暂未生成蓝海机会卡，请先在总览页运行一次「一键刷新全网深度采集」。</div>
      ) : (
        <div className="grid2">
          {cards.map((c, idx) => (
            <div key={idx} className="card">
              <div className="card-head">
                <div>
                  <h2>{c.niche}</h2>
                  <p className="sub">{c.margin_level}</p>
                </div>
                <span className="tag ok">机会分 {c.opportunity_score}</span>
              </div>
              <p style={{ margin: "0 0 10px", fontSize: 14, color: "var(--t2)" }}>
                <b>为什么适合本厂：</b>
                {c.why_fit}
              </p>
              <p style={{ margin: "0 0 12px", fontSize: 14, color: "var(--brand)" }}>
                <b>第一步切入动作：</b>
                {c.first_step}
              </p>
              {c.evidence_urls.length > 0 && (
                <div style={{ fontSize: 12, color: "var(--t3)", marginBottom: 12 }}>
                  真实参考来源：
                  {c.evidence_urls.map((ev, i) => (
                    <a
                      key={i}
                      href={ev.url}
                      target="_blank"
                      rel="noreferrer"
                      style={{ color: "var(--brand)", marginLeft: 8 }}
                    >
                      [{ev.domain || "外部网页"}] {ev.title.slice(0, 24)}
                    </a>
                  ))}
                </div>
              )}
              <div className="actions">
                <button className="btn sm primary" onClick={() => void handleAdopt(c.niche)}>
                  ⚡ 采纳并生成采购词
                </button>
                <button className="btn sm" onClick={() => void handleDismiss(c.niche)}>
                  不适合本厂
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * 5. 全网阵地体检 (audit) — 四段式闭环卡 + 官网《发给建站技术员的修改清单》
 * ========================================================================== */
export const AuditPage: React.FC<SharedPageProps> = ({ workspace, diagnosis, onRefreshWorkspace, onJump, onNotify }) => {
  const [scanning, setScanning] = useState(false);
  const [showDevChecklist, setShowDevChecklist] = useState(false);
  const [catFilter, setCatFilter] = useState("all");

  const platforms = diagnosis?.platform_probe?.platforms || [];
  const filtered = catFilter === "all" ? platforms : platforms.filter((p) => p.category === catFilter);

  async function handleRescan() {
    setScanning(true);
    try {
      await deepCrawlWorkspaceApi(workspace.id);
      await onRefreshWorkspace();
      onNotify("已完成全网 25+ 平台最新一轮公开收录扫描！");
    } catch (err) {
      onNotify(`扫描失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setScanning(false);
    }
  }

  const devChecklistText = `【发给建站技术员的官网修改清单 · ${workspace.name}】
官网地址：${workspace.contact_hook?.website || diagnosis?.website_url || "请填写"}

请网站管理员按以下 4 点逐项修改后上传服务器（无需重做整站）：
1. 产品规格参数文字化：将产品详情页中的图片参数表补充一份纯文字 HTML 表格（包含型号、核心规格指标、执行标准），让各大搜索引擎和 AI 爬虫能直接读懂。
2. 补齐页面标题与简介：首页及每个产品内页的 <title> 写清「品牌名 + 核心产品词 + 源头厂家」，<meta name="description"> 写明产能、认证与联系方式。
3. 确认未屏蔽主流 AI 与搜索爬虫：检查网站根目录爬虫放行规则，确保未误封百度、搜狗、必应及主流 AI 检索爬虫。
4. 补充结构化企业名片与联系钩子：在关于我们与联系我们页面统一使用最新官方电话、厂址与资质证书名称。`;

  return (
    <div className="fade-in">
      <div className="eyebrow">02 诊断扒皮 · 四段式闭环体检卡</div>
      <div className="page-head">
        <div>
          <h1>🩺 全网阵地体检</h1>
          <p className="lede">逐项呈现抓到的真实事实、对生意的具体影响、整改处方与一键直达解决按钮；官网改造提供可直接发给建站技术员的修改清单。</p>
        </div>
        <div className="actions">
          <button className="btn" onClick={() => setShowDevChecklist(true)}>
            📋 生成《发给建站技术员的修改清单》
          </button>
          <button className="btn primary" disabled={scanning} onClick={() => void handleRescan()}>
            {scanning ? "正在并发扫描..." : "🔄 重新扫描全网阵地"}
          </button>
        </div>
      </div>

      <div className="tabs">
        {[
          { k: "all", l: `全部平台 (${platforms.length})` },
          { k: "website", l: "企业官网" },
          { k: "media", l: "自媒体与社区" },
          { k: "b2b", l: "B2B 平台" },
          { k: "search", l: "搜索引擎" },
          { k: "wiki_registry", l: "百科与工商" },
          { k: "ai", l: "主流 AI" },
        ].map((t) => (
          <button key={t.k} className={catFilter === t.k ? "active" : ""} onClick={() => setCatFilter(t.k)}>
            {t.l}
          </button>
        ))}
      </div>

      {filtered.map((p) => (
        <div key={p.key} className="diag-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <strong style={{ fontSize: 16 }}>{p.name}</strong>
              <span className={`tag ${p.detected ? "ok" : p.category === "ai" ? "brand" : "warn"}`}>
                {p.status_label}
              </span>
              {p.needs_plugin_capture && <span className="tag neutral">🧩 支持用浏览器助手 1 秒补抓</span>}
            </div>
            <span style={{ fontSize: 12, color: "var(--t3)" }}>{p.cost_tag}</span>
          </div>

          <div className="diag-4step">
            <div className="step-box">
              <h4>① 抓到的真实事实</h4>
              <p>{p.diag_card.fact}</p>
              {p.top_hits.slice(0, 2).map((h, i) => (
                <a
                  key={i}
                  href={h.url}
                  target="_blank"
                  rel="noreferrer"
                  style={{ display: "block", fontSize: 12, color: "var(--brand)", marginTop: 4 }}
                >
                  🔗 {h.title.slice(0, 28)}
                </a>
              ))}
            </div>
            <div className="step-box">
              <h4>② 对生意的具体影响</h4>
              <p>{p.diag_card.impact}</p>
            </div>
            <div className="step-box">
              <h4>③ 整改处方建议</h4>
              <p>{p.diag_card.prescription}</p>
            </div>
            <div className="step-box" style={{ display: "flex", flexDirection: "column", justifyContent: "space-between" }}>
              <h4>④ 一键直达解决</h4>
              {p.key === "official_website" ? (
                <div style={{ display: "grid", gap: 8, marginTop: 8 }}>
                  <button className="btn sm primary" onClick={() => setShowDevChecklist(true)}>
                    📋 生成建站修改清单
                  </button>
                  <button className="btn sm" onClick={() => onJump("subsite")}>
                    去说明书子站补位 →
                  </button>
                </div>
              ) : (
                <button
                  className="btn sm primary"
                  style={{ marginTop: 8 }}
                  onClick={() =>
                    onJump(
                      p.category === "ai" ? "monitor" : "content",
                      { topic: `${workspace.name} ${diagnosis?.core_products?.[0] || ""} 选型参数与厂家实力` }
                    )
                  }
                >
                  {p.category === "ai" ? "去 AI 监测排雷 →" : "去生成该平台专属稿 →"}
                </button>
              )}
            </div>
          </div>
        </div>
      ))}

      {showDevChecklist && (
        <div className="modal-mask" onClick={() => setShowDevChecklist(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>📋 《发给建站技术员的官网修改清单》</h3>
              <button className="btn sm" onClick={() => setShowDevChecklist(false)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <div className="notice info">
                说明：本清单需直接发给贵司网站管理员/建站技术员上传至官网服务器；若官网短期不方便改动，可直接前往「AI 说明书子站」使用我方托管档案页快速补位。
              </div>
              <pre className="pre-box">{devChecklistText}</pre>
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setShowDevChecklist(false)}>
                关闭
              </button>
              <button
                className="btn primary"
                onClick={() => {
                  void navigator.clipboard.writeText(devChecklistText);
                  onNotify("已复制《发给建站技术员的修改清单》，可直接发微信给网站技术员！");
                }}
              >
                📋 一键复制整份清单
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
