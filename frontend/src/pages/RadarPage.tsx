import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { EVIDENCE_SOURCE_LABELS, formatDisplayLabel } from "../config/displayLabels";
import { requestApiJson } from "../services/apiClient";
import type { SharedPageProps } from "./types";

interface TopicItem {
  id: string;
  topic_label: string;
  keywords: string[];
  weekly_counts: number[];
  growth_acceleration: number;
  trend_metrics: {
    is_qualified?: boolean;
    growth_acceleration?: number;
    total_docs?: number;
  };
}

interface OpportunityCardItem {
  id: string;
  title: string;
  summary: string;
  total_score: number;
  confidence: "credible" | "hypothesis";
  time_window: string;
  recommended_actions: string[];
  status: "new" | "accepted" | "dismissed";
  linked_question_count: number;
  evidence_items: Array<{
    id: string;
    source_type: string;
    excerpt: string;
    url?: string;
  }>;
}

interface FourSignalItem {
  question_id: string;
  question_text: string;
  hit_signal_count: number;
  hit_signal_labels: string[];
  easy_win_score: number;
  matched_fact_advantages: string[];
}

export const RadarPage: React.FC<SharedPageProps> = ({ workspace, diagnosis, onJump, onNotify }) => {
  const [topics, setTopics] = useState<TopicItem[]>([]);
  const [cards, setCards] = useState<OpportunityCardItem[]>([]);
  const [fourSignals, setFourSignals] = useState<FourSignalItem[]>([]);
  const [fetchingSignals, setFetchingSignals] = useState(false);
  const [analyzingTopics, setAnalyzingTopics] = useState(false);
  const [analyzingBlueOcean, setAnalyzingBlueOcean] = useState(false);
  const [promotingId, setPromotingId] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<"all" | "new" | "accepted" | "dismissed">("all");

  async function loadRadarData() {
    try {
      const [topicRes, oppRes, sigRes] = await Promise.all([
        requestApiJson<{ topics?: TopicItem[] }>(
          `${API_ENDPOINTS.SIGNALS_TOPICS_LIST}?workspace_id=${encodeURIComponent(workspace.id)}`
        ).catch(() => ({ topics: [] })),
        requestApiJson<{ cards?: OpportunityCardItem[] }>(
          API_ENDPOINTS.workspaceOpportunities(workspace.id)
        ).catch(() => ({ cards: [] })),
        requestApiJson<{ items?: FourSignalItem[] }>(
          API_ENDPOINTS.workspaceOpportunitiesFourSignals(workspace.id)
        ).catch(() => ({ items: [] })),
      ]);
      setTopics(topicRes?.topics || []);
      setCards(oppRes?.cards || []);
      setFourSignals(sigRes?.items || []);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadRadarData();
  }, [workspace.id]);

  async function handleFetchSignalsAndAnalyze() {
    setFetchingSignals(true);
    try {
      const fetchRes = await requestApiJson<{
        stored_count?: number;
        fetched_count?: number;
        total_fetched?: number;
        provider_results?: Array<{ display_name?: string; status?: string; message?: string }>;
      }>(
        API_ENDPOINTS.SIGNALS_FETCH,
        {
          method: "POST",
          body: JSON.stringify({
            workspace_id: workspace.id,
            industry_pack: workspace.industry_pack,
          }),
        }
      );
      setAnalyzingTopics(true);
      const topicRes = await requestApiJson<{ topic_count?: number; public_signal_count?: number }>(
        API_ENDPOINTS.SIGNALS_TOPICS_ANALYZE,
        {
          method: "POST",
          body: JSON.stringify({
            workspace_id: workspace.id,
            industry_pack: workspace.industry_pack,
          }),
        }
      );
      await loadRadarData();
      const fetchedTotal = fetchRes.total_fetched ?? fetchRes.fetched_count ?? fetchRes.stored_count ?? 0;
      const offlineProviders = (fetchRes.provider_results || [])
        .filter((p) => p.status === "degraded")
        .map((p) => p.display_name || "外部源");
      if (fetchedTotal === 0 && offlineProviders.length > 0) {
        onNotify(`外部监测源未启动（${offlineProviders.join("、")}），已诚实返回空列表。`);
      } else {
        onNotify(
          `已拉取 ${fetchedTotal} 条真实行业信号，完成 ${topicRes.topic_count ?? 0} 个动态需求主题聚类！`
        );
      }
    } catch (err) {
      onNotify(`拉取行业信号失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setFetchingSignals(false);
      setAnalyzingTopics(false);
    }
  }

  async function handleAnalyzeBlueOcean() {
    setAnalyzingBlueOcean(true);
    try {
      const res = await requestApiJson<{ card_count?: number; message?: string }>(
        API_ENDPOINTS.workspaceBlueOceanAnalyze(workspace.id),
        { method: "POST", body: JSON.stringify({}) }
      );
      await loadRadarData();
      if ((res.card_count ?? 0) === 0 && res.message) {
        onNotify(res.message);
      } else {
        onNotify(`已结合本厂核验参数与行业动态主题，生成 ${res.card_count ?? 0} 张蓝海机会卡！`);
      }
    } catch (err) {
      onNotify(`蓝海机会分析失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setAnalyzingBlueOcean(false);
    }
  }

  async function handlePromoteToQuestions(card: OpportunityCardItem) {
    setPromotingId(card.id);
    try {
      const res = await requestApiJson<{ created_count: number; skipped_duplicate_count: number }>(
        API_ENDPOINTS.workspaceOpportunityPromoteQuestions(workspace.id, card.id),
        { method: "POST", body: JSON.stringify({}) }
      );
      await loadRadarData();
      onNotify(
        `已采纳「${card.title}」，一键转化 ${res.created_count} 条高意向采购词入库（跳过重复 ${res.skipped_duplicate_count} 条）！`
      );
    } catch (err) {
      onNotify(`转采购词失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setPromotingId(null);
    }
  }

  async function handleDismiss(card: OpportunityCardItem) {
    try {
      await requestApiJson(API_ENDPOINTS.workspaceOpportunityDetail(workspace.id, card.id), {
        method: "PATCH",
        body: JSON.stringify({ status: "dismissed", dismiss_reason: "不适合本厂当前业务方向" }),
      });
      await loadRadarData();
      onNotify(`已将「${card.title}」标记为暂缓/不适合。`);
    } catch (err) {
      onNotify(`状态更新失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  const filteredCards =
    statusFilter === "all" ? cards : cards.filter((c) => c.status === statusFilter);
  const diagFallbackCards = diagnosis?.blue_ocean_cards || [];

  return (
    <div className="fade-in">
      <div className="eyebrow">市场空白机会 · 行业商情信号拉取 + 需求趋势 + 空白机会卡</div>
      <div className="page-head">
        <div>
          <h1>🧭 4. 市场空白机会</h1>
          <p className="lede">
            拉取真实行业商情信号并分析近期提问热度变化，结合本厂已核验资料生成可一键转为客户常问词的空白机会卡。
          </p>
        </div>
        <div className="actions">
          <button
            className="btn"
            disabled={fetchingSignals || analyzingTopics}
            onClick={() => void handleFetchSignalsAndAnalyze()}
          >
            {fetchingSignals || analyzingTopics ? "正在拉取并分析信号..." : "📡 立即拉取行业信号"}
          </button>
          <button
            className="btn primary"
            disabled={analyzingBlueOcean}
            onClick={() => void handleAnalyzeBlueOcean()}
          >
            {analyzingBlueOcean ? "正在分析蓝海机会..." : "💎 生成/刷新蓝海机会卡"}
          </button>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20, borderTop: "3px solid var(--ok)" }}>
        <div className="card-head">
          <div>
            <h2>🎯 4 信号空白好词机筛榜（自动识别最容易抢下的采购问题）</h2>
            <p className="sub">① 核心同行未出现 · ② AI 泛泛套话未点名 · ③ 高权重参考页不足 2 篇或全黄页 · ④ 命中我方知识库优势</p>
          </div>
          <span className="tag ok">高潜易抢 {fourSignals.filter((s) => s.hit_signal_count >= 2).length} 题</span>
        </div>
        {fourSignals.length === 0 ? (
          <div className="notice info" style={{ margin: 0 }}>
            暂无可机筛的采购问题，请先在「3. 客户常问词库」挖词并跑一轮实测，系统将自动按 4 个易抢信号排序。
          </div>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>空白好词（按 4 信号易抢分排序）</th>
                <th>命中易抢信号</th>
                <th>易抢分</th>
                <th style={{ width: 210 }}>一键转入</th>
              </tr>
            </thead>
            <tbody>
              {fourSignals.slice(0, 10).map((item) => (
                <tr key={item.question_id}>
                  <td>
                    <b>{item.question_text}</b>
                    {item.matched_fact_advantages.length > 0 && (
                      <div style={{ fontSize: 12, color: "var(--ok)", marginTop: 2 }}>
                        命中我方底牌：{item.matched_fact_advantages.slice(0, 2).join("；")}
                      </div>
                    )}
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                      {item.hit_signal_labels.length > 0 ? (
                        item.hit_signal_labels.map((lbl) => (
                          <span key={lbl} className="tag ok">{lbl}</span>
                        ))
                      ) : (
                        <span className="tag neutral">待实测触发信号</span>
                      )}
                    </div>
                  </td>
                  <td><b style={{ color: item.easy_win_score >= 50 ? "var(--ok)" : "var(--brand)" }}>{item.easy_win_score} 分</b></td>
                  <td>
                    <div className="actions" style={{ gap: 6 }}>
                      <button className="btn sm" onClick={() => onJump("monitor")}>去监测</button>
                      <button className="btn sm primary" onClick={() => onJump("content", { topic: item.question_text })}>去写稿 →</button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>行业细分应用需求趋势（真实动态主题聚类）</h2>
            <p className="sub">基于已入库行业商情信号的时序斜率与主题聚类计算</p>
          </div>
          <span className={`tag ${topics.length > 0 ? "ok" : "neutral"}`}>
            {topics.length > 0 ? `已聚类 ${topics.length} 个需求主题` : "暂无信号主题"}
          </span>
        </div>
        {topics.length === 0 ? (
          <div className="notice info" style={{ margin: 0, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <span>当前行业尚未完成商情信号拉取与主题聚类，点击右侧按钮立即拉取并计算趋势。</span>
            <button
              className="btn sm primary"
              disabled={fetchingSignals || analyzingTopics}
              onClick={() => void handleFetchSignalsAndAnalyze()}
            >
              📡 立即拉取并聚类分析
            </button>
          </div>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>细分需求主题</th>
                <th>核心高频词</th>
                <th>样本量</th>
                <th>近期提问热度变化</th>
                <th>趋势判定</th>
              </tr>
            </thead>
            <tbody>
              {topics.slice(0, 8).map((t) => {
                const accel = Number(t.trend_metrics?.growth_acceleration ?? t.growth_acceleration ?? 0);
                const qualified = Boolean(t.trend_metrics?.is_qualified);
                return (
                  <tr key={t.id}>
                    <td><b>{t.topic_label}</b></td>
                    <td>
                      <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                        {(t.keywords || []).slice(0, 4).map((kw) => (
                          <span key={kw} className="tag neutral">{kw}</span>
                        ))}
                      </div>
                    </td>
                    <td>{t.trend_metrics?.total_docs ?? 0} 条</td>
                    <td>
                      <b style={{ color: accel > 0 ? "var(--ok)" : "var(--t2)" }}>
                        {accel > 0 ? `+${accel.toFixed(2)}` : accel.toFixed(2)}
                      </b>
                    </td>
                    <td>
                      <span className={`tag ${qualified ? "ok" : "brand"}`}>
                        {qualified ? "🔥 达标上升期" : "持续观察"}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      <div className="tabs" style={{ marginBottom: 14 }}>
        {[
          { k: "all", l: `全部蓝海卡 (${cards.length})` },
          { k: "new", l: "待评估" },
          { k: "accepted", l: "已采纳转词" },
          { k: "dismissed", l: "已暂缓" },
        ].map((f) => (
          <button
            key={f.k}
            className={statusFilter === f.k ? "active" : ""}
            onClick={() => setStatusFilter(f.k as typeof statusFilter)}
          >
            {f.l}
          </button>
        ))}
      </div>

      {filteredCards.length > 0 ? (
        <div className="grid2">
          {filteredCards.map((c) => {
            const pct = Math.min(99, Math.round(c.total_score * 100));
            return (
              <div key={c.id} className="card">
                <div className="card-head">
                  <div>
                    <h2>{c.title}</h2>
                    <p className="sub">
                      窗口期：{c.time_window} · 已转采购词：{c.linked_question_count} 条
                    </p>
                  </div>
                  <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    <span className={`tag ${c.confidence === "credible" ? "ok" : "warn"}`}>
                      {c.confidence === "credible" ? "高可信证据" : "假设待验证"}
                    </span>
                    <span className="tag brand">匹配度 {pct}%</span>
                  </div>
                </div>
                <div className="track" style={{ marginBottom: 12 }}>
                  <i style={{ width: `${pct}%`, background: "var(--ok)" }} />
                </div>
                <p style={{ margin: "0 0 10px", fontSize: 14, color: "var(--t2)" }}>{c.summary}</p>
                {c.recommended_actions.length > 0 && (
                  <p style={{ margin: "0 0 10px", fontSize: 13, color: "var(--brand)" }}>
                    <b>建议切入动作：</b>
                    {c.recommended_actions[0]}
                  </p>
                )}
                {c.evidence_items.length > 0 && (
                  <div style={{ fontSize: 12, color: "var(--t3)", marginBottom: 12 }}>
                    证据来源：
                    {c.evidence_items.slice(0, 3).map((ev) =>
                      ev.url ? (
                        <a
                          key={ev.id}
                          href={ev.url}
                          target="_blank"
                          rel="noreferrer"
                          style={{ color: "var(--brand)", marginLeft: 8 }}
                        >
                          [{formatDisplayLabel(EVIDENCE_SOURCE_LABELS, ev.source_type)}] {ev.excerpt.slice(0, 22)} ↗
                        </a>
                      ) : (
                        <span key={ev.id} style={{ marginLeft: 8 }}>
                          [{formatDisplayLabel(EVIDENCE_SOURCE_LABELS, ev.source_type)}] {ev.excerpt.slice(0, 22)}
                        </span>
                      )
                    )}
                  </div>
                )}
                <div className="actions">
                  <button
                    className="btn sm primary"
                    disabled={promotingId === c.id}
                    onClick={() => void handlePromoteToQuestions(c)}
                  >
                    {promotingId === c.id ? "正在转入词库..." : "⚡ 采纳并一键转为采购词"}
                  </button>
                  <button className="btn sm" onClick={() => onJump("content", { topic: c.title })}>
                    去写内容 →
                  </button>
                  {c.status !== "dismissed" && (
                    <button className="btn sm" onClick={() => void handleDismiss(c)}>
                      不适合本厂
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="card">
          <div className="notice info" style={{ margin: 0 }}>
            {cards.length === 0
              ? `当前工作区尚未生成落库蓝海机会卡（${diagFallbackCards.length > 0 ? `诊断预览含 ${diagFallbackCards.length} 个候选方向，` : ""}请先点击右上角「📡 立即拉取行业信号」后再点击「💎 生成/刷新蓝海机会卡」）。`
              : "当前筛选状态下暂无蓝海机会卡。"}
          </div>
        </div>
      )}
    </div>
  );
};
