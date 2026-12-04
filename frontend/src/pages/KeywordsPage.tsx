import React, { useEffect, useState } from "react";
import { QuestionSetFreezeModal } from "../components/QuestionSetFreezeModal";
import { API_ENDPOINTS } from "../config/apiConfig";
import { QUESTION_SOURCE_LABELS, formatDisplayLabel } from "../config/displayLabels";
import { requestApiJson } from "../services/apiClient";
import type { SharedPageProps } from "./types";

interface QuestionRow {
  id: string;
  text: string;
  cluster_id?: string | null;
  intent: string;
  buyer_role?: string;
  quadrant: string;
  source_type: string;
}

interface FanoutData {
  question_id: string;
  question_text: string;
  coverage_rate: number;
  sub_queries: Array<{
    dimension: string;
    sub_query: string;
    ai_purpose: string;
    covered_by_facts: boolean;
  }>;
}

interface IntentFunnelData {
  total: number;
  summary: { tier1_gold: number; tier2_silver: number; tier3_waste: number };
  items: Array<{
    question_id: string;
    text: string;
    tier: string;
    tier_label: string;
    intent_score: number;
    recommended_action?: string;
  }>;
}

export const KeywordsPage: React.FC<SharedPageProps> = ({
  workspace,
  diagnosis,
  onRefreshWorkspace,
  onJump,
  onNotify,
}) => {
  const [questions, setQuestions] = useState<QuestionRow[]>([]);
  const [quadFilter, setQuadFilter] = useState<string>("all");
  const [newQ, setNewQ] = useState("");
  const [newIntent, setNewIntent] = useState("supplier");
  const [newRole, setNewRole] = useState("procurement");
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editText, setEditText] = useState("");
  const [mining, setMining] = useState(false);
  const [classifying, setClassifying] = useState(false);
  const [clustering, setClustering] = useState(false);
  const [freezeOpen, setFreezeOpen] = useState(false);
  const [viewMode, setViewMode] = useState<"list" | "funnel">("list");
  const [funnelData, setFunnelData] = useState<IntentFunnelData | null>(null);
  const [loadingFunnel, setLoadingFunnel] = useState(false);
  const [fanoutData, setFanoutData] = useState<FanoutData | null>(null);
  const [loadingFanoutId, setLoadingFanoutId] = useState<string | null>(null);

  async function loadQuestions() {
    try {
      const list = await requestApiJson<QuestionRow[]>(API_ENDPOINTS.workspaceQuestions(workspace.id));
      setQuestions(list || []);
      setSelectedIds((prev) => prev.filter((id) => (list || []).some((q) => q.id === id)));
    } catch {
      // ignore
    }
  }

  async function loadIntentFunnel() {
    setLoadingFunnel(true);
    try {
      const res = await requestApiJson<IntentFunnelData>(
        API_ENDPOINTS.workspaceQuestionsIntentFunnel(workspace.id)
      );
      setFunnelData(res);
    } catch (err) {
      onNotify(`加载意图漏斗失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoadingFunnel(false);
    }
  }

  useEffect(() => {
    void loadQuestions();
    setFunnelData(null);
    setFanoutData(null);
  }, [workspace.id]);

  useEffect(() => {
    if (viewMode === "funnel") void loadIntentFunnel();
  }, [viewMode, workspace.id]);

  const filtered = quadFilter === "all" ? questions : questions.filter((q) => q.quadrant === quadFilter);

  const toggleSelect = (id: string) =>
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  async function handleAddQuestion(e: React.FormEvent) {
    e.preventDefault();
    if (!newQ.trim()) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceQuestions(workspace.id), {
        method: "POST",
        body: JSON.stringify({ text: newQ.trim(), intent: newIntent, buyer_role: newRole }),
      });
      setNewQ("");
      await loadQuestions();
      onNotify("已补录买家采购词！");
    } catch (err) {
      onNotify(`补录失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleSaveEdit(id: string) {
    if (!editText.trim()) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceQuestionDetail(workspace.id, id), {
        method: "PATCH",
        body: JSON.stringify({ text: editText.trim() }),
      });
      setEditingId(null);
      await loadQuestions();
      onNotify("已更新该条采购词！");
    } catch (err) {
      onNotify(`更新失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleBatchDelete() {
    if (selectedIds.length === 0) return;
    try {
      const res = await requestApiJson<{ deleted_count: number }>(
        API_ENDPOINTS.workspaceQuestionsBatchDelete(workspace.id),
        { method: "POST", body: JSON.stringify({ question_ids: selectedIds }) }
      );
      setSelectedIds([]);
      await loadQuestions();
      onNotify(`已批量删除 ${res.deleted_count} 条低价值词！`);
    } catch (err) {
      onNotify(`批量删除失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleAutoCluster() {
    setClustering(true);
    try {
      const res = await requestApiJson<{ cluster_count?: number; merged_questions?: number }>(
        API_ENDPOINTS.workspaceQuestionsCluster(workspace.id),
        { method: "POST", body: JSON.stringify({}) }
      );
      await loadQuestions();
      onNotify(`语义聚类去重完成：识别 ${res.cluster_count ?? 0} 个同义问题簇！`);
    } catch (err) {
      onNotify(`语义聚类失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setClustering(false);
    }
  }

  async function handleMergeSelected() {
    if (selectedIds.length < 2) {
      onNotify("请先勾选至少 2 条同义问题后再合并。");
      return;
    }
    try {
      await requestApiJson(API_ENDPOINTS.workspaceQuestionsClusterMerge(workspace.id), {
        method: "POST",
        body: JSON.stringify({ question_ids: selectedIds }),
      });
      setSelectedIds([]);
      await loadQuestions();
      onNotify(`已将勾选的 ${selectedIds.length} 条问题合并为同一语义簇！`);
    } catch (err) {
      onNotify(`合并同义词失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleGenerateVariants(questionId: string) {
    try {
      const res = await requestApiJson<{ created_count: number; total_variants: number }>(
        API_ENDPOINTS.workspaceQuestionVariants(workspace.id, questionId),
        { method: "POST" }
      );
      await loadQuestions();
      onNotify(`已生成同题 3 问组合（新增 ${res.created_count} 条同义换问，当前共 ${res.total_variants} 问），可在监测页查看稳定度！`);
    } catch (err) {
      onNotify(`生成同题 3 问失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleMine() {
    setMining(true);
    try {
      const res = await requestApiJson<{ created_count: number; skipped_duplicate_count: number }>(
        API_ENDPOINTS.workspaceQuestionsMine(workspace.id),
        {
          method: "POST",
          body: JSON.stringify({ include_inquiries: true, mine_web_signals: true, products: diagnosis?.core_products?.length ? diagnosis.core_products : undefined, max_expand: 30 }),
        }
      );
      await Promise.all([loadQuestions(), onRefreshWorkspace()]);
      onNotify(
        res.created_count === 0
          ? `真实词库挖掘完成：本轮新增 0 条（跳过重复 ${res.skipped_duplicate_count} 条；无新结果诚实返回 0 条）。`
          : `真实词库挖掘完成：新增 ${res.created_count} 条带来源凭证的买家词（跳过重复 ${res.skipped_duplicate_count} 条）！`
      );
    } catch (err) {
      onNotify(`挖词失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setMining(false);
    }
  }

  async function handleClassifyQuadrants() {
    setClassifying(true);
    try {
      const res = await requestApiJson<{ classified_non_branded?: number; untested_non_branded?: number }>(
        API_ENDPOINTS.workspaceQuestionsClassifyQuadrants(workspace.id),
        {
          method: "POST",
          body: JSON.stringify({ overrides: [] }),
        }
      );
      await loadQuestions();
      const done = res.classified_non_branded || 0;
      const untested = res.untested_non_branded || 0;
      if (done === 0 && untested > 0) {
        onNotify(`当前 ${untested} 条词尚未经过 AI 实测，已诚实标记为「待实测」；请先锁定考卷并在「AI 排名与纠错监测」跑一次实测后再分层。`);
      } else {
        onNotify(`已按真实 AI 实测结果完成 ${done} 条词的好抢程度分层${untested > 0 ? `（另有 ${untested} 条未实测保持待验证）` : ""}！`);
      }
    } catch (err) {
      onNotify(`分层失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setClassifying(false);
    }
  }

  async function handleOpenFanout(questionId: string) {
    setLoadingFanoutId(questionId);
    try {
      const res = await requestApiJson<FanoutData>(API_ENDPOINTS.workspaceQuestionFanout(workspace.id, questionId));
      setFanoutData(res);
    } catch (err) {
      onNotify(`获取追问拆解失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoadingFanoutId(null);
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
  const roleLabel: Record<string, string> = {
    procurement: "采购",
    engineer: "工程师",
    boss: "老板",
    unknown: "通用",
  };
  const quadMap: Record<string, { txt: string; cls: string }> = {
    blue_ocean: { txt: "🟢 空白易抢词", cls: "ok" },
    competitor_steal: { txt: "🔴 同行霸榜必争词", cls: "danger" },
    red_ocean: { txt: "🟡 高热混战词", cls: "warn" },
    drop: { txt: "⚪ 暂不建议投入", cls: "neutral" },
    unclassified: { txt: "🟡 待验证词", cls: "neutral" },
  };

  return (
    <div className="fade-in">
      <div className="eyebrow">客户常问词库 · 五要素真问法 + 语义聚类去重 + 同题 3 问 + 自主锁定监测题</div>
      <div className="page-head">
        <div>
          <h1>🔍 3. 客户常问词库</h1>
          <p className="lede">支持语义聚类去重、手动选角色与意向补词、编辑与批量删低价值词，以及自主勾选锁定核心监测题。</p>
        </div>
        <div className="actions">
          <button className="btn" disabled={clustering || questions.length < 2} onClick={() => void handleAutoCluster()}>
            {clustering ? "聚类中..." : "🧩 语义聚类去重"}
          </button>
          <button className="btn" disabled={classifying || questions.length === 0} onClick={() => void handleClassifyQuadrants()}>
            {classifying ? "分类中..." : "🧭 好抢程度分层"}
          </button>
          <button className="btn" disabled={questions.length === 0} onClick={() => setFreezeOpen(true)}>
            🔒 自主锁定监测题
          </button>
          <button className="btn primary" disabled={mining} onClick={() => void handleMine()}>
            {mining ? "挖词中..." : "⚡ 一键智能挖词"}
          </button>
        </div>
      </div>

      <div className="tabs" style={{ marginBottom: 14 }}>
        <button className={viewMode === "list" ? "active" : ""} onClick={() => setViewMode("list")}>
          📋 客户常问词库 ({questions.length})
        </button>
        <button className={viewMode === "funnel" ? "active" : ""} onClick={() => setViewMode("funnel")}>
          📊 客户购买意向分级
        </button>
      </div>

      {viewMode === "list" ? (
        <>
          <div className="card" style={{ marginBottom: 16 }}>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "space-between", marginBottom: 12 }}>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {[
                  { k: "all", l: `全部 (${questions.length})` },
                  { k: "blue_ocean", l: "🟢 空白易抢词" },
                  { k: "competitor_steal", l: "🔴 同行霸榜必争词" },
                  { k: "red_ocean", l: "🟡 高热混战词" },
                ].map((f) => (
                  <button key={f.k} className={`btn sm ${quadFilter === f.k ? "primary" : ""}`} onClick={() => setQuadFilter(f.k)}>
                    {f.l}
                  </button>
                ))}
              </div>
              {selectedIds.length > 0 && (
                <div style={{ display: "flex", gap: 6 }}>
                  <button className="btn sm" disabled={selectedIds.length < 2} onClick={() => void handleMergeSelected()}>
                    🔗 合并已选 ({selectedIds.length})
                  </button>
                  <button className="btn sm" style={{ color: "var(--danger)" }} onClick={() => void handleBatchDelete()}>
                    🗑️ 批量删除 ({selectedIds.length})
                  </button>
                </div>
              )}
            </div>
            <form onSubmit={(e) => void handleAddQuestion(e)} style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <select className="select" style={{ maxWidth: 120 }} value={newRole} onChange={(e) => setNewRole(e.target.value)}>
                <option value="procurement">采购</option>
                <option value="engineer">工程师</option>
                <option value="boss">老板</option>
              </select>
              <select className="select" style={{ maxWidth: 145 }} value={newIntent} onChange={(e) => setNewIntent(e.target.value)}>
                {Object.entries(intentLabel).map(([k, v]) => (
                  <option key={k} value={k}>{v}</option>
                ))}
              </select>
              <input
                className="input"
                style={{ flex: 1, minWidth: 260 }}
                placeholder="手动补充真实五要素长句提问（不限 30 字，如：我们是食品厂采购，批量订购需要国标检测报告怎么选？）"
                value={newQ}
                onChange={(e) => setNewQ(e.target.value)}
              />
              <button className="btn primary" type="submit">+ 补词入库</button>
            </form>
          </div>

          <div className="card">
            <table className="tbl">
              <thead>
                <tr>
                  <th style={{ width: 32 }}>
                    <input
                      type="checkbox"
                      checked={filtered.length > 0 && selectedIds.length === filtered.length}
                      onChange={(e) => setSelectedIds(e.target.checked ? filtered.map((q) => q.id) : [])}
                    />
                  </th>
                  <th>买家真实提问 / 采购词</th>
                  <th>抢词价值</th>
                  <th>角色 / 意图</th>
                  <th>来源</th>
                  <th style={{ width: 340 }}>快捷动作</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((q) => {
                  const qb = quadMap[q.quadrant] || quadMap.unclassified;
                  const isEditing = editingId === q.id;
                  return (
                    <tr key={q.id}>
                      <td>
                        <input type="checkbox" checked={selectedIds.includes(q.id)} onChange={() => toggleSelect(q.id)} />
                      </td>
                      <td>
                        {isEditing ? (
                          <div style={{ display: "flex", gap: 6 }}>
                            <input className="input" value={editText} onChange={(e) => setEditText(e.target.value)} />
                            <button className="btn sm primary" onClick={() => void handleSaveEdit(q.id)}>保存</button>
                            <button className="btn sm" onClick={() => setEditingId(null)}>取消</button>
                          </div>
                        ) : (
                          <div>
                            <b>{q.text}</b>
                            {q.cluster_id && <span className="tag brand" style={{ marginLeft: 6 }}>同义簇</span>}
                          </div>
                        )}
                      </td>
                      <td><span className={`tag ${qb.cls}`}>{qb.txt}</span></td>
                      <td>
                        <span className="tag neutral" style={{ marginRight: 4 }}>{roleLabel[q.buyer_role || "unknown"] || "通用"}</span>
                        <span className="tag brand">{intentLabel[q.intent] || "综合"}</span>
                      </td>
                      <td style={{ fontSize: 12, color: "var(--t3)" }}>{formatDisplayLabel(QUESTION_SOURCE_LABELS, q.source_type)}</td>
                      <td>
                        <div className="actions" style={{ gap: 4, flexWrap: "wrap" }}>
                          <button className="btn sm" onClick={() => { setEditingId(q.id); setEditText(q.text); }}>编辑</button>
                          <button className="btn sm" onClick={() => void handleGenerateVariants(q.id)}>🔁 同题3问</button>
                          <button className="btn sm" disabled={loadingFanoutId === q.id} onClick={() => void handleOpenFanout(q.id)}>
                            {loadingFanoutId === q.id ? "..." : "追问"}
                          </button>
                          <button className="btn sm primary" onClick={() => onJump("content", { topic: q.text })}>写稿 →</button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {filtered.length === 0 && (
                  <tr><td colSpan={6} style={{ color: "var(--t3)" }}>暂无词条，可点击「⚡ 一键智能挖词」或上方补词。</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      ) : (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>📊 客户购买意向分级</h2>
              <p className="sub">优先把内容与监测预算投向一级黄金词与二级白银词</p>
            </div>
            <button className="btn sm" disabled={loadingFunnel} onClick={() => void loadIntentFunnel()}>
              {loadingFunnel ? "刷新中..." : "🔄 刷新漏斗"}
            </button>
          </div>
          {funnelData && (
            <table className="tbl">
              <thead>
                <tr><th>采购词</th><th>意向层级</th><th>意向分</th><th>建议动作</th><th>操作</th></tr>
              </thead>
              <tbody>
                {funnelData.items.map((item) => (
                  <tr key={item.question_id}>
                    <td><b>{item.text}</b></td>
                    <td><span className="tag brand">{item.tier_label}</span></td>
                    <td><b>{Math.round(item.intent_score * 100)} 分</b></td>
                    <td style={{ fontSize: 12, color: "var(--t2)" }}>{item.recommended_action || "—"}</td>
                    <td><button className="btn sm primary" onClick={() => onJump("content", { topic: item.text })}>写稿 →</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}

      <QuestionSetFreezeModal
        workspaceId={workspace.id}
        open={freezeOpen}
        onClose={() => setFreezeOpen(false)}
        onFrozen={() => void onRefreshWorkspace()}
        onNotify={onNotify}
      />

      {fanoutData && (
        <div className="modal-mask" onClick={() => setFanoutData(null)}>
          <div className="modal" style={{ maxWidth: 740 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>🔀 拓展客户追问拆解</h3>
              <button className="btn sm" onClick={() => setFanoutData(null)}>关闭</button>
            </div>
            <div className="modal-body">
              <div className="notice info" style={{ marginBottom: 12 }}>
                主提问：<b>{fanoutData.question_text}</b> ｜ 参数底牌覆盖率：<b>{Math.round(fanoutData.coverage_rate * 100)}%</b>
              </div>
              {fanoutData.sub_queries.map((sq, idx) => (
                <div key={idx} style={{ padding: 10, border: "1px solid var(--line)", borderRadius: 8, marginBottom: 8, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10 }}>
                  <div>
                    <b>{sq.dimension}</b> <span className={`tag ${sq.covered_by_facts ? "ok" : "warn"}`}>{sq.covered_by_facts ? "有底牌" : "缺底牌"}</span>
                    <div style={{ fontSize: 13, color: "var(--brand)" }}>{sq.sub_query}</div>
                  </div>
                  <button className="btn sm primary" onClick={() => { setFanoutData(null); onJump("content", { topic: sq.sub_query }); }}>写稿 →</button>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
