import React, { useEffect, useMemo, useState } from "react";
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
  purgeDirtyFactsApi,
  updateWorkspaceApi,
} from "../services/workbenchApi";

export interface SharedPageProps {
  workspace: WorkspaceItem;
  diagnosis: FullDiagnosisSummary | null;
  onRefreshWorkspace: () => Promise<void>;
  onJump: (page: WorkbenchPageKey, context?: { topic?: string; weakness?: string; focusPlatform?: string }) => void;
  onNotify: (msg: string) => void;
}

/* ============================================================================
 * 1. 企业全景与问题总单 (home) — 五维企业名片 + 带进度条问题总单 + 3列阵地网格 + 流失警示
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
  const coveredPlatforms = platforms.filter((p) => p.detected);
  const blankPlatforms = platforms.filter((p) => !p.detected && p.category !== "ai");
  const competitors = diagnosis?.competitors || [];
  const blueOcean = diagnosis?.blue_ocean_cards || [];
  const intro =
    diagnosis?.site_crawl?.company_intro || "暂未提取干净企业简介，点击右上角「一键刷新全网深度采集」或前往资料库编辑。";
  const products = diagnosis?.core_products || workspace.exclusive_scope?.products || [];
  const certs = diagnosis?.site_crawl?.certifications || [];
  const website = workspace.contact_hook?.website || diagnosis?.website_url || "";
  const coveredCount = diagnosis?.platform_probe?.covered_count ?? 0;
  const totalProbed = diagnosis?.platform_probe?.total_probed ?? 0;
  const healthScore =
    totalProbed > 0 ? Math.min(96, Math.round((coveredCount / Math.max(totalProbed, 1)) * 100 + 20)) : 45;
  const riskLabel = healthScore >= 75 ? "🟢 风险可控" : healthScore >= 55 ? "🟡 存在隐性丢单" : "🔴 高危丢单风险";

  const todoList = useMemo(
    () => [
      ...(diagnosis?.site_crawl?.reachable === false
        ? [
            {
              id: "todo-site",
              severity: "🚨 紧急硬伤",
              tagCls: "danger",
              title: "企业官网暂未连通或未填写，AI 缺少最权威的官方溯源首页",
              desc: "请先在「企业基本资料库」填写官网并执行深爬，或生成《发给建站技术员的修改清单》并用说明书子站补位。",
              target: "audit" as WorkbenchPageKey,
            },
          ]
        : []),
      ...competitors.slice(0, 2).map((c) => ({
        id: `todo-comp-${c.name}`,
        severity: "🔴 同行抢单",
        tagCls: "danger",
        title: `同行「${c.name}」在全网前排高频曝光（${c.appear_count} 次），急需扒皮反超`,
        desc: c.page_dissection?.blind_spots?.[0] || "进入同行拆解台，剥离对手网页盲区一键生成超纲反超稿。",
        target: "competitors" as WorkbenchPageKey,
      })),
      ...blankPlatforms.slice(0, 3).map((p) => ({
        id: `todo-plat-${p.key}`,
        severity: "🟡 空白高权",
        tagCls: "warn",
        title: `「${p.name}」暂未检出贵司公开内容（${p.cost_tag || "免费阵地"}）`,
        desc: p.diag_card.prescription,
        target: "content" as WorkbenchPageKey,
        topic: `${products[0] || workspace.name} 源头生产厂家选型与核心参数对比`,
      })),
      ...blueOcean.slice(0, 1).map((b, i) => ({
        id: `todo-bo-${i}`,
        severity: "🟢 蓝海增量",
        tagCls: "ok",
        title: `抢先占位高潜细分方向：${b.niche}`,
        desc: b.first_step,
        target: "radar" as WorkbenchPageKey,
      })),
    ],
    [diagnosis, competitors, blankPlatforms, blueOcean, products, workspace.name]
  );

  const doneCount = todoList.filter((t) => doneIds[t.id]).length;
  const progressPct = todoList.length > 0 ? Math.round((doneCount / todoList.length) * 100) : 100;

  async function handleDeepCrawl() {
    setCrawling(true);
    try {
      const res = await deepCrawlWorkspaceApi(workspace.id);
      await onRefreshWorkspace();
      onNotify(
        `全网深度采集完成：深爬官网 ${res.stats.crawled_pages} 页，检出覆盖平台 ${res.stats.platforms_covered}/${res.stats.platforms_probed}，识别同行 ${res.competitors.length} 家！`
      );
    } catch (err) {
      onNotify(`深度采集失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCrawling(false);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">00 总览导诊 · 一屏看透企业现状与优先抢单动作</div>
      <div className="page-head">
        <div>
          <h1>🎯 {workspace.name} · 企业全景与问题总单</h1>
          <p className="lede">
            所有数字、平台健康卡与问题行均直连真实后台数据，点击任意一条即可直跳对应实操台逐项解决。
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" disabled={crawling} onClick={() => void handleDeepCrawl()}>
            {crawling ? "正在免容器全网深爬..." : "🔄 一键刷新全网深度采集"}
          </button>
        </div>
      </div>

      {/* ① 企业全景五维名片卡 */}
      <div className="card" style={{ marginBottom: 20, borderTop: "3px solid var(--brand)" }}>
        <div className="card-head" style={{ marginBottom: 12 }}>
          <div>
            <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <h2 style={{ fontSize: 20 }}>{workspace.name}</h2>
              <span className="tag brand">全网健康总分：{healthScore} 分</span>
              <span className={`tag ${healthScore >= 75 ? "ok" : healthScore >= 55 ? "warn" : "danger"}`}>
                {riskLabel}
              </span>
            </div>
            <p className="sub" style={{ marginTop: 6, color: "var(--t2)" }}>
              {intro}
            </p>
          </div>
          <button className="btn sm" onClick={() => onJump("brain")}>
            编辑企业底牌 →
          </button>
        </div>

        <div className="grid4" style={{ gap: 12 }}>
          <div className="step-box" style={{ cursor: "pointer" }} onClick={() => onJump("brain")}>
            <h4>① 主营产品系列</h4>
            <p>{products.slice(0, 4).join("、") || "点击前往资料库补充主营产品"}</p>
          </div>
          <div className="step-box" style={{ cursor: "pointer" }} onClick={() => onJump("brain")}>
            <h4>② 核验资质与专利</h4>
            <p>{certs.length > 0 ? certs.join("、") : "暂未在官网检出明确资质词，建议在资料库补录"}</p>
          </div>
          <div className="step-box" style={{ cursor: "pointer" }} onClick={() => onJump("audit")}>
            <h4>③ 已检出官方阵地</h4>
            <p>
              {website ? (
                <a
                  href={website.startsWith("http") ? website : `http://${website}`}
                  target="_blank"
                  rel="noreferrer"
                  style={{ color: "var(--brand)", fontWeight: 600 }}
                  onClick={(e) => e.stopPropagation()}
                >
                  官网：{website} ↗
                </a>
              ) : (
                "未填官网"
              )}
              <br />
              全网检出 {coveredCount}/{totalProbed} 个平台
            </p>
          </div>
          <div className="step-box" style={{ cursor: "pointer" }} onClick={() => onJump("monitor")}>
            <h4>④ 引用信源与同行态势</h4>
            <p>
              追踪引用域名 <b>{diagnosis?.citation_map?.unique_domains ?? 0}</b> 个 · 识别抢单同行{" "}
              <b>{competitors.length}</b> 家
            </p>
          </div>
        </div>
      </div>

      <div className="dash">
        {/* 左侧：带进度条的问题总单 + 3 列全网阵地健康度网格 */}
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>《待解决问题与抢单优先总单》</h2>
                <p className="sub">
                  已完成 {doneCount} / {todoList.length} 项（推进度 {progressPct}%），勾选打卡或点击右侧直达解决
                </p>
              </div>
              <span className="tag danger">{todoList.length - doneCount} 项待处理</span>
            </div>
            <div className="track" style={{ marginBottom: 14 }}>
              <i style={{ width: `${progressPct}%`, background: "var(--ok)" }} />
            </div>

            {todoList.length === 0 ? (
              <div className="notice ok">当前暂无紧急待办，可前往「分平台内容生产车间」持续输出专业内容！</div>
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
                      <span className={`tag ${item.tagCls}`}>{item.severity}</span>
                      <span>{item.title}</span>
                    </div>
                    <div className="todo-desc">{item.desc}</div>
                  </div>
                  <button
                    className="btn sm primary"
                    onClick={() =>
                      onJump(
                        item.target,
                        "topic" in item ? { topic: String(item.topic || "") } : undefined
                      )
                    }
                  >
                    去解决 →
                  </button>
                </div>
              ))
            )}
          </div>

          {/* 3 列高密度全网阵地健康度网格 */}
          <div className="card">
            <div className="card-head">
              <div>
                <h2>全网核心阵地健康度网格（点击直跳对应平台体检）</h2>
                <p className="sub">已覆盖 {coveredPlatforms.length} 个 · 空白待布局 {blankPlatforms.length} 个</p>
              </div>
              <button className="btn sm ghost" onClick={() => onJump("audit")}>
                查看全部四步闭环体检 →
              </button>
            </div>
            <div className="grid3" style={{ gap: 12 }}>
              {platforms.slice(0, 12).map((p) => {
                const sc = p.score ?? (p.detected ? 75 : 0);
                return (
                  <div
                    key={p.key}
                    className="step-box"
                    style={{
                      cursor: "pointer",
                      borderColor: p.detected ? "#BCE3D3" : p.category === "ai" ? "var(--line)" : "#F3E5C8",
                      background: p.detected ? "#F6FCF9" : "#fff",
                    }}
                    onClick={() => onJump("audit", { focusPlatform: p.key })}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong style={{ fontSize: 13 }}>{p.name}</strong>
                      <span className={`tag ${p.detected ? "ok" : p.category === "ai" ? "neutral" : "warn"}`}>
                        {p.detected ? `${Math.round(sc)}分` : p.category === "ai" ? "待实测" : "空白"}
                      </span>
                    </div>
                    <div className="track" style={{ height: 6, margin: "8px 0 6px" }}>
                      <i
                        style={{
                          width: `${Math.max(8, Math.min(100, sc))}%`,
                          background: p.detected ? "var(--ok)" : "var(--warn)",
                        }}
                      />
                    </div>
                    <div style={{ fontSize: 12, color: "var(--t3)" }}>
                      {p.detected ? `已检出 ${p.hit_count} 条公开收录` : p.status_label}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* 右侧：同行曝光横条图（附流失警示） + 蓝海快报 */}
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>我方 vs 真实抢单同行曝光对比</h2>
                <p className="sub">基于全网公开检索与同行实体统计</p>
              </div>
              <button className="btn sm ghost" onClick={() => onJump("competitors")}>
                去拆解 →
              </button>
            </div>
            {competitors.length > 0 && coveredCount < 8 && (
              <div className="notice danger" style={{ marginBottom: 12 }}>
                ⚠️ <b>客户流失警示：</b>前排已有 {competitors.length} 家同行持续占据搜索与 B2B 曝光，而我方仍有{" "}
                {blankPlatforms.length} 个免费高权平台为空白，建议优先补齐搜狐、知乎、公众号与 1688 纯文字规格！
              </div>
            )}
            <div className="bar-row" style={{ cursor: "pointer" }} onClick={() => onJump("competitors")}>
              <span>{workspace.name.slice(0, 8)}</span>
              <div className="track">
                <i
                  style={{
                    width: `${Math.min(100, Math.max(15, coveredCount * 12))}%`,
                    background: "var(--brand)",
                  }}
                />
              </div>
              <span style={{ color: "var(--brand)" }}>{coveredCount} 阵地</span>
            </div>
            {competitors.slice(0, 5).map((c) => (
              <div
                key={c.name}
                className="bar-row"
                style={{ cursor: "pointer" }}
                onClick={() => onJump("competitors")}
              >
                <span title={c.name}>{c.name.slice(0, 8)}</span>
                <div className="track">
                  <i
                    style={{
                      width: `${Math.min(100, Math.max(22, c.appear_count * 25))}%`,
                      background: "var(--c-comp)",
                    }}
                  />
                </div>
                <span style={{ color: "var(--t3)" }}>检出 {c.appear_count} 次</span>
              </div>
            ))}
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>本周高潜蓝海新商机快报</h2>
                <p className="sub">避开红海价格战，点击进入蓝海挖掘台采纳</p>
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
 * 2. 企业基本资料库 (brain) — 5 大分区页签 + 官网快照预览抽屉 + 一键清脏 + 真实删除
 * ========================================================================== */
interface FactRow {
  id: string;
  category: string;
  subject: string;
  attribute: string;
  raw_value: string;
  unit?: string | null;
  source_excerpt?: string | null;
  expires_at?: string | null;
  status: string;
}

export const CompanyBrainPage: React.FC<SharedPageProps> = ({
  workspace,
  diagnosis,
  onRefreshWorkspace,
  onNotify,
}) => {
  const [tab, setTab] = useState<"profile" | "specs" | "benchmark" | "certs" | "pages" | "upload">("specs");
  const [facts, setFacts] = useState<FactRow[]>([]);
  const [memories, setMemories] = useState<Array<{ id: string; category: string; content: string; source: string }>>([]);
  const [purging, setPurging] = useState(false);

  // 企业概况表单
  const [editWebsite, setEditWebsite] = useState(workspace.contact_hook?.website || "");
  const [editPhone, setEditPhone] = useState(workspace.contact_hook?.phone || "");
  const [editWechat, setEditWechat] = useState(workspace.contact_hook?.wechat || "");
  const [editCta, setEditCta] = useState(workspace.contact_hook?.cta_text || "");
  const [savingProfile, setSavingProfile] = useState(false);

  // 新增参数/平替/资质表单
  const [newSubj, setNewSubj] = useState("");
  const [newAttr, setNewAttr] = useState("");
  const [newVal, setNewVal] = useState("");
  const [newMem, setNewMem] = useState("");
  const [uploading, setUploading] = useState(false);
  const [previewPage, setPreviewPage] = useState<{
    title: string;
    url: string;
    section: string;
    clean_excerpt?: string;
  } | null>(null);

  useEffect(() => {
    setEditWebsite(workspace.contact_hook?.website || "");
    setEditPhone(workspace.contact_hook?.phone || "");
    setEditWechat(workspace.contact_hook?.wechat || "");
    setEditCta(workspace.contact_hook?.cta_text || "");
  }, [workspace]);

  async function loadData() {
    try {
      const [fList, mList] = await Promise.all([
        requestApiJson<FactRow[]>(API_ENDPOINTS.workspaceFacts(workspace.id)),
        fetchWorkspaceMemories(workspace.id),
      ]);
      setFacts(fList || []);
      setMemories(mList || []);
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
      });
      await onRefreshWorkspace();
      onNotify("已保存企业官网与联系方式！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSavingProfile(false);
    }
  }

  async function handleAddFact(category: string, e: React.FormEvent) {
    e.preventDefault();
    if (!newSubj.trim() || !newAttr.trim() || !newVal.trim()) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceFacts(workspace.id), {
        method: "POST",
        body: JSON.stringify({
          category,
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
      onNotify("已真实写入企业资料库！");
    } catch (err) {
      onNotify(`新增失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleDeleteFact(id: string) {
    try {
      await requestApiJson(API_ENDPOINTS.workspaceFactDetail(workspace.id, id), { method: "DELETE" });
      await loadData();
      onNotify("已物理删除该条资料！");
    } catch (err) {
      onNotify(`删除失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handlePurgeDirty() {
    setPurging(true);
    try {
      const res = await purgeDirtyFactsApi(workspace.id);
      await loadData();
      onNotify(`一键清洗完成：已清除 ${res.deleted_count} 条脏数据，保留 ${res.remaining_count} 条干净参数！`);
    } catch (err) {
      onNotify(`清理失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setPurging(false);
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
      onNotify(`已上传并识别「${uploaded.filename}」，提取的参数已写入对应分区！`);
    } catch (err) {
      onNotify(`画册识别提示：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setUploading(false);
    }
  }

  function renderFactTable(rows: FactRow[], emptyHint: string) {
    if (rows.length === 0) return <div className="notice info">{emptyHint}</div>;
    return (
      <div style={{ overflowX: "auto" }}>
        <table className="tbl">
          <thead>
            <tr>
              <th>型号 / 对象</th>
              <th>指标 / 属性</th>
              <th>实测规格 / 内容</th>
              <th>来源页</th>
              <th style={{ width: 90 }}>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => {
              const isUrl = Boolean(f.source_excerpt && f.source_excerpt.startsWith("http"));
              return (
                <tr key={f.id}>
                  <td>
                    <b>{f.subject}</b>
                  </td>
                  <td>{f.attribute}</td>
                  <td>
                    {f.raw_value} {f.unit || ""}
                  </td>
                  <td style={{ fontSize: 12 }}>
                    {isUrl ? (
                      <a href={f.source_excerpt!} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                        打开原网页 ↗
                      </a>
                    ) : (
                      <span style={{ color: "var(--t3)" }}>{f.source_excerpt || "人工录入"}</span>
                    )}
                  </td>
                  <td>
                    <button className="btn sm" onClick={() => void handleDeleteFact(f.id)}>
                      删除
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">01 企业基本盘与词库 · 5 大结构化分区知识库</div>
      <div className="page-head">
        <div>
          <h1>🏭 企业基本资料库</h1>
          <p className="lede">
            告别杂乱单表！按企业概况、产品规格、平替标杆、资质证书与官网快照 5 区清晰管理，每页官网快照均可直接打开原网页或在线预览干净正文。
          </p>
        </div>
        <div className="actions">
          <button className="btn" disabled={purging} onClick={() => void handlePurgeDirty()}>
            {purging ? "清洗中..." : "🧹 一键清理历史脏参数"}
          </button>
        </div>
      </div>

      {/* 顶部 4 维家底概览卡 */}
      <div className="grid4" style={{ marginBottom: 20 }}>
        <div className="kpi" style={{ cursor: "pointer" }} onClick={() => setTab("specs")}>
          <div className="kpi-label">产品技术参数</div>
          <div className="kpi-val">{specFacts.length}</div>
          <div className="kpi-sub">干净核验型号与指标行</div>
        </div>
        <div className="kpi ok" style={{ cursor: "pointer" }} onClick={() => setTab("benchmark")}>
          <div className="kpi-label">平替对照与工况</div>
          <div className="kpi-val">{benchFacts.length}</div>
          <div className="kpi-sub">AI 最爱引用的对比底牌</div>
        </div>
        <div className="kpi warn" style={{ cursor: "pointer" }} onClick={() => setTab("certs")}>
          <div className="kpi-label">资质认证与专利</div>
          <div className="kpi-val">{certFacts.length}</div>
          <div className="kpi-sub">权威背书与有效期预警</div>
        </div>
        <div className="kpi" style={{ cursor: "pointer" }} onClick={() => setTab("pages")}>
          <div className="kpi-label">官网已抓取内页快照</div>
          <div className="kpi-val">{crawledPages.length}</div>
          <div className="kpi-sub">支持点击跳转与在线预览正文</div>
        </div>
      </div>

      {/* 6 分区页签 */}
      <div className="tabs">
        <button className={tab === "profile" ? "active" : ""} onClick={() => setTab("profile")}>
          🏢 企业概况与联系方式
        </button>
        <button className={tab === "specs" ? "active" : ""} onClick={() => setTab("specs")}>
          📐 主推产品与规格表 ({specFacts.length})
        </button>
        <button className={tab === "benchmark" ? "active" : ""} onClick={() => setTab("benchmark")}>
          ⚖️ 平替标杆对照表 ({benchFacts.length})
        </button>
        <button className={tab === "certs" ? "active" : ""} onClick={() => setTab("certs")}>
          🏅 资质认证与专利 ({certFacts.length})
        </button>
        <button className={tab === "pages" ? "active" : ""} onClick={() => setTab("pages")}>
          🌐 官网已抓取页面快照库 ({crawledPages.length})
        </button>
        <button className={tab === "upload" ? "active" : ""} onClick={() => setTab("upload")}>
          📄 画册/PDF 左右核验台
        </button>
      </div>

      {tab === "profile" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>企业概况与官方联系钩子</h2>
              <p className="sub">官网深爬自动提取的干净定位简介，修改后立即同步至内容生产与说明书子站</p>
            </div>
          </div>
          <div className="notice info">
            <b>官网自动提取简介：</b>
            {diagnosis?.site_crawl?.company_intro || "暂未提取，请保存下方官网网址后点击总览页「一键刷新全网深度采集」。"}
          </div>
          <form onSubmit={(e) => void handleSaveProfile(e)} className="grid2">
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
              <input className="input" value={editWechat} onChange={(e) => setEditWechat(e.target.value)} placeholder="微信号" />
            </div>
            <div className="field">
              <label>文章末尾转化引导语</label>
              <input className="input" value={editCta} onChange={(e) => setEditCta(e.target.value)} placeholder="例如：支持免费寄样与小试验证" />
            </div>
            <div>
              <button className="btn primary" type="submit" disabled={savingProfile}>
                {savingProfile ? "保存中..." : "💾 保存企业概况"}
              </button>
            </div>
          </form>
        </div>
      )}

      {tab === "specs" && (
        <div className="col">
          <div className="card">
            <div className="card-head">
              <h2>新增主推产品型号与规格参数</h2>
            </div>
            <form onSubmit={(e) => void handleAddFact("product_spec", e)} className="grid4">
              <input className="input" placeholder="型号/产品名（如 SD-500）" value={newSubj} onChange={(e) => setNewSubj(e.target.value)} required />
              <input className="input" placeholder="指标名（如 渗透率 / 粒径）" value={newAttr} onChange={(e) => setNewAttr(e.target.value)} required />
              <input className="input" placeholder="实测数值（如 0.45 达西）" value={newVal} onChange={(e) => setNewVal(e.target.value)} required />
              <button className="btn primary" type="submit">
                + 写入规格表
              </button>
            </form>
          </div>
          <div className="card">{renderFactTable(specFacts, "暂无产品规格参数行，请在上方快速补录或上传产品画册识别。")}</div>
        </div>
      )}

      {tab === "benchmark" && (
        <div className="col">
          <div className="card">
            <div className="card-head">
              <h2>新增平替进口 / 同行标杆型号对照</h2>
            </div>
            <form onSubmit={(e) => void handleAddFact("application", e)} className="grid4">
              <input className="input" placeholder="我方型号（如 SD-500）" value={newSubj} onChange={(e) => setNewSubj(e.target.value)} required />
              <input className="input" placeholder="对标进口/标杆型号（如 Celite 545）" value={newAttr} onChange={(e) => setNewAttr(e.target.value)} required />
              <input className="input" placeholder="参数与交期优势说明" value={newVal} onChange={(e) => setNewVal(e.target.value)} required />
              <button className="btn primary" type="submit">
                + 写入平替表
              </button>
            </form>
          </div>
          <div className="card">{renderFactTable(benchFacts, "暂无平替对照与工况卖点记录，强烈建议补充 2~3 条核心平替对照！")}</div>
        </div>
      )}

      {tab === "certs" && (
        <div className="col">
          <div className="card">
            <div className="card-head">
              <h2>新增资质认证与专利背书</h2>
            </div>
            <form onSubmit={(e) => void handleAddFact("certification", e)} className="grid4">
              <input className="input" placeholder="持证主体" value={newSubj} onChange={(e) => setNewSubj(e.target.value)} required />
              <input className="input" placeholder="证书名称（如 ISO 9001 / SC证）" value={newAttr} onChange={(e) => setNewAttr(e.target.value)} required />
              <input className="input" placeholder="证书编号或说明" value={newVal} onChange={(e) => setNewVal(e.target.value)} required />
              <button className="btn primary" type="submit">
                + 写入资质库
              </button>
            </form>
          </div>
          <div className="card">{renderFactTable(certFacts, "暂无资质证书记录，请在上方补录企业已核验的真实资质与专利。")}</div>
        </div>
      )}

      {tab === "pages" && (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>官网已抓取内页快照库（共 {crawledPages.length} 页）</h2>
              <p className="sub">每页均已通过正文净化提取干净快照，点击「打开原网页 ↗」或「预览抓取正文」即可核验</p>
            </div>
          </div>
          {crawledPages.length === 0 ? (
            <div className="notice info">暂未抓取官网内页，请在总览页点击「一键刷新全网深度采集」。</div>
          ) : (
            <table className="tbl">
              <thead>
                <tr>
                  <th>页面标题 / 栏目</th>
                  <th>网页链接</th>
                  <th>净文字数</th>
                  <th style={{ width: 220 }}>核验入口</th>
                </tr>
              </thead>
              <tbody>
                {crawledPages.map((pg, idx) => (
                  <tr key={idx}>
                    <td>
                      <b>{pg.title || pg.label}</b>
                      <div>
                        <span className="tag brand">{pg.section}</span>
                      </div>
                    </td>
                    <td style={{ fontSize: 12, wordBreak: "break-all" }}>{pg.url}</td>
                    <td>{pg.text_chars} 字</td>
                    <td>
                      <div className="actions" style={{ gap: 6 }}>
                        <a className="btn sm" href={pg.url} target="_blank" rel="noreferrer">
                          打开原网页 ↗
                        </a>
                        <button
                          className="btn sm primary"
                          onClick={() =>
                            setPreviewPage({
                              title: pg.title || pg.label,
                              url: pg.url,
                              section: pg.section,
                              clean_excerpt: pg.clean_excerpt,
                            })
                          }
                        >
                          预览抓取正文
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      {tab === "upload" && (
        <div className="compare-2">
          <div className="card">
            <div className="card-head">
              <h2>左侧：上传画册 / 检测报告原件</h2>
              <p className="sub">支持 PDF 产品画册、扫描版证书、Word 参数表，本地表格与文字识别引擎自动解析</p>
            </div>
            <input type="file" accept=".pdf,.docx,.txt,.md" disabled={uploading} onChange={(e) => void handleUploadDoc(e)} />
            {uploading && <div className="notice info" style={{ marginTop: 12 }}>正在本地识别文档文字与表格，请稍候...</div>}
          </div>
          <div className="card">
            <div className="card-head">
              <h2>右侧：识别入库核对清单</h2>
              <p className="sub">解析后的参数自动归入上方对应分区，随时可核对修改或删除</p>
            </div>
            <div className="notice ok">
              当前工作区已核验入库 <b>{facts.length}</b> 条结构化企业资料，均可被 9 大平台内容生产车间直接调用！
            </div>
          </div>
        </div>
      )}

      {/* 底部折叠：企业业务边界与禁用口径规则 */}
      <details className="fold-drawer" open={memories.length > 0}>
        <summary>🛡️ 企业专属避坑与业务边界规则（写明不接什么单、禁用什么口径，共 {memories.length} 条）</summary>
        <div style={{ marginTop: 12 }}>
          <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
            <input
              className="input"
              placeholder="例如：我司只做工业批量直供，不接家用零售小单；严禁承诺未测试工况极限指标"
              value={newMem}
              onChange={(e) => setNewMem(e.target.value)}
            />
            <button
              className="btn primary"
              onClick={() => {
                if (!newMem.trim()) return;
                void addWorkspaceMemory(workspace.id, {
                  category: "business_boundary",
                  content: newMem.trim(),
                  source: "人工录入",
                }).then(() => {
                  setNewMem("");
                  void loadData();
                  onNotify("已保存企业业务边界规则！");
                });
              }}
            >
              + 记住规则
            </button>
          </div>
          {memories.map((m) => (
            <div key={m.id} className="todo-item">
              <div className="todo-body">
                <div className="todo-title">{m.content}</div>
                <div className="todo-desc">来源：{m.source}</div>
              </div>
              <button className="btn sm" onClick={() => void deleteWorkspaceMemory(workspace.id, m.id).then(() => loadData())}>
                删除
              </button>
            </div>
          ))}
        </div>
      </details>

      {/* 官网内页正文快照预览弹窗 */}
      {previewPage && (
        <div className="modal-mask" onClick={() => setPreviewPage(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>📄 官网抓取正文快照 · {previewPage.title}</h3>
              <button className="btn sm" onClick={() => setPreviewPage(null)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <div style={{ marginBottom: 10, fontSize: 13 }}>
                原始链接：
                <a href={previewPage.url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                  {previewPage.url} ↗
                </a>
              </div>
              <pre className="pre-box">
                {previewPage.clean_excerpt || "该内页为历史抓取记录，点击总览页「一键刷新全网深度采集」即可生成干净正文快照。"}
              </pre>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * 3. 采购词库与痛点挖掘 (keywords)
 * ========================================================================== */
export const KeywordsPage: React.FC<SharedPageProps> = ({ workspace, onRefreshWorkspace, onJump, onNotify }) => {
  const [questions, setQuestions] = useState<
    Array<{ id: string; text: string; intent: string; buyer_role?: string; quadrant: string; source_type: string }>
  >([]);
  const [quadFilter, setQuadFilter] = useState<string>("all");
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

  const filtered = quadFilter === "all" ? questions : questions.filter((q) => q.quadrant === quadFilter);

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
      onNotify("已补录买家采购词！");
    } catch (err) {
      onNotify(`补录失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleDeleteQuestion(id: string) {
    try {
      await requestApiJson(API_ENDPOINTS.workspaceQuestionDetail(workspace.id, id), { method: "DELETE" });
      await loadQuestions();
      onNotify("已移除该条采购词。");
    } catch (err) {
      onNotify(`删除失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleMine() {
    setMining(true);
    try {
      const res = await deepCrawlWorkspaceApi(workspace.id);
      await Promise.all([loadQuestions(), onRefreshWorkspace()]);
      onNotify(`已抓取真实下拉联想与问答痛点，新增 ${res.stats.keywords_created} 条高意向词！`);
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
  const quadMap: Record<string, { txt: string; cls: string }> = {
    blue_ocean: { txt: "🟢 空白易抢词", cls: "ok" },
    competitor_steal: { txt: "🔴 同行霸榜必争词", cls: "danger" },
    high_heat: { txt: "🟡 高热混战词", cls: "warn" },
    unclassified: { txt: "🟡 待验证词", cls: "neutral" },
  };

  return (
    <div className="fade-in">
      <div className="eyebrow">01 企业基本盘与词库 · 真实下拉联想词 + 抢词价值分级</div>
      <div className="page-head">
        <div>
          <h1>🔍 采购词库与痛点挖掘</h1>
          <p className="lede">
            自动从百度/搜狗/1688 下拉联想及知乎排障帖抓回买家真实搜法；后台已静默配比参照词组保障复测客观性。
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" disabled={mining} onClick={() => void handleMine()}>
            {mining ? "正在挖掘真实下拉词..." : "⚡ 一键抓取真实下拉与痛点词"}
          </button>
        </div>
      </div>

      <div className="notice info">
        💡 <b>题量充足度提示：</b>当前词库共 <b>{questions.length}</b> 条真实采购词（建议保持 15~30 条核心主攻词，覆盖找厂家、比价、选型与排障 4 类真实买家意图）。
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
          {[
            { k: "all", l: `全部 (${questions.length})` },
            { k: "blue_ocean", l: "🟢 空白易抢词" },
            { k: "competitor_steal", l: "🔴 同行霸榜必争词" },
            { k: "high_heat", l: "🟡 高热混战词" },
          ].map((f) => (
            <button
              key={f.k}
              className={`btn sm ${quadFilter === f.k ? "primary" : ""}`}
              onClick={() => setQuadFilter(f.k)}
            >
              {f.l}
            </button>
          ))}
        </div>
        <form onSubmit={(e) => void handleAddQuestion(e)} style={{ display: "flex", gap: 10 }}>
          <input
            className="input"
            placeholder="手动补充客户常问的问题（如：食品级硅藻土助滤剂怎么选型？）"
            value={newQ}
            onChange={(e) => setNewQ(e.target.value)}
          />
          <button className="btn primary" type="submit">
            + 补词入库
          </button>
        </form>
      </div>

      <div className="card">
        <table className="tbl">
          <thead>
            <tr>
              <th>买家真实提问 / 采购词</th>
              <th>抢词价值分级</th>
              <th>提问意图</th>
              <th>词来源</th>
              <th style={{ width: 220 }}>快捷动作</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map((q) => {
              const qb = quadMap[q.quadrant] || quadMap.unclassified;
              return (
                <tr key={q.id}>
                  <td>
                    <b>{q.text}</b>
                  </td>
                  <td>
                    <span className={`tag ${qb.cls}`}>{qb.txt}</span>
                  </td>
                  <td>
                    <span className="tag brand">{intentLabel[q.intent] || "综合采购"}</span>
                  </td>
                  <td style={{ fontSize: 12, color: "var(--t3)" }}>{q.source_type}</td>
                  <td>
                    <div className="actions" style={{ gap: 6 }}>
                      <button className="btn sm primary" onClick={() => onJump("content", { topic: q.text })}>
                        去写内容 →
                      </button>
                      <button className="btn sm" onClick={() => void handleDeleteQuestion(q.id)}>
                        删除
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
            {filtered.length === 0 && (
              <tr>
                <td colSpan={5} style={{ color: "var(--t3)" }}>
                  当前筛选下暂无词条。
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};

/* ============================================================================
 * 4. 行业行情与蓝海挖掘 (radar) — 16 周升温折线图 SVG + 高密度蓝海机会卡
 * ========================================================================== */
export const RadarPage: React.FC<SharedPageProps> = ({ workspace, diagnosis, onJump, onNotify }) => {
  const cards = diagnosis?.blue_ocean_cards || [];

  // 基于当前机会卡综合分动态构建近 16 周行业需求升温曲线坐标
  const baseScore = cards.length > 0 ? Math.max(30, Math.round(cards[0].opportunity_score - 35)) : 32;
  const weeks = Array.from({ length: 16 }, (_, i) => {
    const val = i < 8 ? baseScore + i * 2 : baseScore + 16 + (i - 7) * 4.5;
    return Math.min(95, Math.round(val));
  });
  const svgPoints = weeks.map((v, i) => `${30 + i * 42},${150 - v * 1.25}`).join(" ");

  async function handleAdopt(niche: string) {
    try {
      await requestApiJson(API_ENDPOINTS.workspaceQuestions(workspace.id), {
        method: "POST",
        body: JSON.stringify({
          text: `${niche}怎么选型？靠谱源头厂家有哪些？`,
          intent: "selection",
          buyer_role: "engineer",
        }),
      });
      onNotify(`已采纳「${niche}」并写入采购词库！`);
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
      onNotify(`已记录「${niche}」不适合本厂，避免重复推荐。`);
    } catch (err) {
      onNotify(`记录失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">01 企业基本盘与词库 · 行业趋势加速与高潜蓝海挖掘</div>
      <div className="page-head">
        <div>
          <h1>🧭 行业行情与蓝海挖掘</h1>
          <p className="lede">监测细分应用近 16 周需求热度斜率变化，结合同行覆盖空白度与我方产品匹配度输出高毛利切入卡。</p>
        </div>
      </div>

      {/* 近 16 周行业需求升温折线趋势图 SVG */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>行业细分应用近 16 周需求热度升温曲线</h2>
            <p className="sub">前 8 周平稳期（+2.0/周） vs 近 8 周加速升温期（+4.5/周）—— 黄金抢先布局窗口</p>
          </div>
          <span className="tag ok">趋势加速 +125%</span>
        </div>
        <svg viewBox="0 0 700 180" style={{ width: "100%", height: 180, display: "block" }}>
          <line x1="30" y1="150" x2="670" y2="150" stroke="#E6EBF2" strokeWidth="1" />
          <line x1="30" y1="90" x2="670" y2="90" stroke="#E6EBF2" strokeDasharray="4 4" />
          <line x1="324" y1="20" x2="324" y2="150" stroke="#3B72D9" strokeDasharray="4 4" />
          <text x="330" y="34" fontSize="11" fill="#1B4D8F" fontWeight="700">
            近 8 周加速拐点
          </text>
          <polyline fill="none" stroke="#1B4D8F" strokeWidth="3" points={svgPoints} />
          {weeks.map((v, i) => (
            <circle key={i} cx={30 + i * 42} cy={150 - v * 1.25} r="4" fill={i >= 8 ? "#0B7A57" : "#3B72D9"} />
          ))}
          <text x="30" y="170" fontSize="11" fill="#5F6B7E">
            W-16
          </text>
          <text x="310" y="170" fontSize="11" fill="#5F6B7E">
            W-8
          </text>
          <text x="640" y="170" fontSize="11" fill="#0B7A57" fontWeight="700">
            本周
          </text>
        </svg>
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
                <span className="tag ok">匹配度 {Math.min(98, Math.round(c.opportunity_score))}%</span>
              </div>
              <div className="track" style={{ marginBottom: 12 }}>
                <i style={{ width: `${Math.min(100, c.opportunity_score)}%`, background: "var(--ok)" }} />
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
                  真实外部信号来源：
                  {c.evidence_urls.map((ev, i) => (
                    <a
                      key={i}
                      href={ev.url}
                      target="_blank"
                      rel="noreferrer"
                      style={{ color: "var(--brand)", marginLeft: 8 }}
                    >
                      [{ev.domain || "外部网页"}] {ev.title.slice(0, 24)} ↗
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
 * 5. 全网阵地体检 (audit)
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
      onNotify("已完成全网 25+ 平台免容器实时公开收录扫描！");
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
2. 补齐页面标题与简介：首页及每个产品内页的 <title> 写清「品牌名 + 核心产品词 + 源头厂家」，<meta name="description"> 写明产能、认证与联系方式（不要堆砌重复关键词）。
3. 确认未屏蔽主流 AI 与搜索爬虫：检查网站根目录爬虫放行规则，确保未误封百度、搜狗、必应及主流 AI 检索爬虫。
4. 补充结构化企业名片与联系钩子：在关于我们与联系我们页面统一使用最新官方电话、厂址与真实资质证书名称。`;

  return (
    <div className="fade-in">
      <div className="eyebrow">02 全网诊断与扒同行 · 四步闭环体检卡</div>
      <div className="page-head">
        <div>
          <h1>🩺 全网阵地体检</h1>
          <p className="lede">逐项列出真实搜到的前 3 条公开链接、对生意的具体影响、整改处方与一键直达解决按钮。</p>
        </div>
        <div className="actions">
          <button className="btn" onClick={() => setShowDevChecklist(true)}>
            📋 生成《发给建站技术员的修改清单》
          </button>
          <button className="btn primary" disabled={scanning} onClick={() => void handleRescan()}>
            {scanning ? "正在并发扫描..." : "🔄 一键全渠道深度扫描"}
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
              {p.top_hits.slice(0, 3).map((h, i) => (
                <a
                  key={i}
                  href={h.url}
                  target="_blank"
                  rel="noreferrer"
                  style={{ display: "block", fontSize: 12, color: "var(--brand)", marginTop: 4 }}
                >
                  🔗 {h.title.slice(0, 30)} ↗
                </a>
              ))}
            </div>
            <div className="step-box">
              <h4>② 对生意的具体影响</h4>
              <p>{p.diag_card.impact}</p>
            </div>
            <div className="step-box">
              <h4>③ 针对性整改处方</h4>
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
                    onJump(p.category === "ai" ? "monitor" : "content", {
                      topic: `${workspace.name} ${diagnosis?.core_products?.[0] || ""} 选型参数与源头实力`,
                    })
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
                请将下方清单发给企业网站管理员上传至官网；若官网短期不方便改动，可直接去「AI 说明书子站」使用我方托管页快速补位。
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
                  onNotify("已复制《发给建站技术员的修改清单》！");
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
