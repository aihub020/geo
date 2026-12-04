import React, { useEffect, useState } from "react";
import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";

interface ThreeTierData {
  tier1_rank_matrix: {
    columns: Array<{ entity_id: string; name: string; role: string }>;
    rows: Array<{
      question_id: string;
      question_text: string;
      sample_count: number;
      cells: Record<string, { mentioned: boolean; best_rank: number | null; display: string }>;
      cited_urls: Array<{ url: string; domain: string; channel: string; ai_model: string }>;
    }>;
  };
  tier2_citation_share: {
    total_citations: number;
    channels: Array<{
      channel: string;
      total_hits: number;
      total_share_pct: number;
      self_hits: number;
      self_share_pct: number;
      competitor_hits: number;
      competitor_share_pct: number;
      sample_urls: string[];
    }>;
    channel_gaps: string[];
  };
}

interface CitationGapResult {
  url: string;
  domain: string;
  competitor_name: string;
  question_text: string;
  fetch_ok: boolean;
  fetch_error: string;
  page_elements: {
    title: string;
    word_count: number;
    table_count: number;
    spec_items: string[];
    standards_certs: string[];
    quantified_cases: string[];
    faq_items: string[];
  };
  knowledge_gap: {
    missing_count: number;
    missing_facts: Array<{
      category: string;
      label: string;
      competitor_evidence: string;
      suggested_attribute: string;
      plain_reason: string;
    }>;
    competitor_wins: string[];
    plain_summary: string;
  };
}

interface CompetitorThreeTierPanelProps {
  workspaceId: string;
  onJumpContent: (topic: string, weakness?: string) => void;
  onJumpBrain: () => void;
  onNotify: (msg: string) => void;
}

export const CompetitorThreeTierPanel: React.FC<CompetitorThreeTierPanelProps> = ({
  workspaceId,
  onJumpContent,
  onJumpBrain,
  onNotify,
}) => {
  const [data, setData] = useState<ThreeTierData | null>(null);
  const [loading, setLoading] = useState(false);
  const [dissectingUrl, setDissectingUrl] = useState<string | null>(null);
  const [gapResult, setGapResult] = useState<CitationGapResult | null>(null);

  useEffect(() => {
    setLoading(true);
    void requestApiJson<ThreeTierData>(API_ENDPOINTS.workspaceCompetitorsThreeTier(workspaceId))
      .then((res) => setData(res))
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, [workspaceId]);

  async function handleAnalyzeCitedUrl(url: string, competitorName = "", questionText = "") {
    setDissectingUrl(url);
    try {
      const res = await requestApiJson<CitationGapResult>(
        API_ENDPOINTS.workspaceCompetitorsCitationGap(workspaceId),
        {
          method: "POST",
          body: JSON.stringify({
            url,
            competitor_name: competitorName,
            question_text: questionText,
          }),
        },
        REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
      );
      setGapResult(res);
      onNotify(
        res.fetch_ok
          ? `第三层原网页扒皮完成：揪出 ${res.knowledge_gap.missing_count} 项我方知识库证据缺口！`
          : res.fetch_error
      );
    } catch (err) {
      onNotify(`抓同行原网页对比失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setDissectingUrl(null);
    }
  }

  if (loading) {
    return <div className="notice info" style={{ marginBottom: 20 }}>正在汇总竞品三层扒皮数据（排名对照表 + 引文来源占比）...</div>;
  }

  const cols = data?.tier1_rank_matrix.columns || [];
  const rows = data?.tier1_rank_matrix.rows || [];
  const channels = data?.tier2_citation_share.channels || [];
  const gaps = data?.tier2_citation_share.channel_gaps || [];

  return (
    <div style={{ display: "grid", gap: 20, marginBottom: 20 }}>
      {/* 第一层：核心问题排名对照表 */}
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-head">
          <div>
            <h2>📊 第一层：核心问题排名对照表（我方 vs 主要同行）</h2>
            <p className="sub">行是实测过的核心客户问题，列是我方与主要同行；点击引用网页直接进入第三层知识库差集扒皮</p>
          </div>
          <span className="tag brand">已实测 {rows.length} 题</span>
        </div>
        {rows.length === 0 ? (
          <div className="notice info" style={{ margin: 0 }}>
            暂无已实测的核心问题排名对照数据，请先在「5. AI 排名与纠错监测」跑一轮 AI 实测。
          </div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th style={{ minWidth: 220 }}>核心客户问题</th>
                  {cols.map((c) => (
                    <th key={c.entity_id} style={{ textAlign: "center" }}>
                      {c.name}
                      <div>
                        <span className={`tag ${c.role === "self" ? "brand" : "neutral"}`}>
                          {c.role === "self" ? "我方" : "同行"}
                        </span>
                      </div>
                    </th>
                  ))}
                  <th>支撑排名的引用网页（点此三层扒皮）</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.question_id}>
                    <td><b>{r.question_text}</b></td>
                    {cols.map((c) => {
                      const cell = r.cells[c.entity_id];
                      const isSelf = c.role === "self";
                      const cls = cell?.mentioned
                        ? isSelf
                          ? "ok"
                          : "warn"
                        : isSelf
                          ? "danger"
                          : "neutral";
                      return (
                        <td key={c.entity_id} style={{ textAlign: "center" }}>
                          <span className={`tag ${cls}`}>{cell?.display || "未上榜"}</span>
                        </td>
                      );
                    })}
                    <td style={{ fontSize: 12 }}>
                      {r.cited_urls.length > 0 ? (
                        <div style={{ display: "grid", gap: 4 }}>
                          {r.cited_urls.slice(0, 2).map((u, idx) => (
                            <div key={idx} style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                              <a href={u.url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                                [{u.channel}] {u.domain} ↗
                              </a>
                              <button
                                className="btn sm"
                                disabled={dissectingUrl === u.url}
                                onClick={() => void handleAnalyzeCitedUrl(u.url, "", r.question_text)}
                              >
                                {dissectingUrl === u.url ? "比对中..." : "🔍 扒皮比差集"}
                              </button>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <span style={{ color: "var(--t3)" }}>暂无引用链接</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 第二层：引文来源占比 Citation Share */}
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-head">
          <div>
            <h2>🌐 第二层：引文来源占比（Citation Share · 渠道短板定位）</h2>
            <p className="sub">统计我方与同行被推荐时 AI 真实引用的网站渠道分布，直观暴露缺失渠道</p>
          </div>
          <span className="tag brand">累计引文 {data?.tier2_citation_share.total_citations ?? 0} 条</span>
        </div>
        {gaps.length > 0 && (
          <div className="notice warn" style={{ marginBottom: 12 }}>
            <b>⚠️ 渠道短板预警：</b>
            {gaps.join("；")}
          </div>
        )}
        {channels.length === 0 ? (
          <div className="notice info" style={{ margin: 0 }}>
            当前尚无 AI 引文记录，完成联网实测后自动生成各渠道 Citation Share 分布。
          </div>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>引文渠道类型</th>
                <th>全网引用占比</th>
                <th>我方被推荐时引文</th>
                <th>同行被推荐时引文</th>
                <th>同行高频样板页（点击扒皮）</th>
              </tr>
            </thead>
            <tbody>
              {channels.map((ch) => (
                <tr key={ch.channel}>
                  <td><b>{ch.channel}</b></td>
                  <td><b>{ch.total_share_pct}%</b> ({ch.total_hits}次)</td>
                  <td>
                    <span className={`tag ${ch.self_hits > 0 ? "ok" : "danger"}`}>
                      {ch.self_hits} 次 ({ch.self_share_pct}%)
                    </span>
                  </td>
                  <td>
                    <span className={`tag ${ch.competitor_hits > 0 ? "warn" : "neutral"}`}>
                      {ch.competitor_hits} 次 ({ch.competitor_share_pct}%)
                    </span>
                  </td>
                  <td style={{ fontSize: 12 }}>
                    {ch.sample_urls[0] ? (
                      <button
                        className="btn sm"
                        disabled={dissectingUrl === ch.sample_urls[0]}
                        onClick={() => void handleAnalyzeCitedUrl(ch.sample_urls[0], ch.channel)}
                      >
                        {dissectingUrl === ch.sample_urls[0] ? "抓取中..." : "🔍 抓原网页对比知识库"}
                      </button>
                    ) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* 第三层：同行被引用原网页要素抓取与我方知识库差集 */}
      {gapResult && (
        <div className="card" style={{ marginBottom: 0, borderTop: "3px solid var(--danger)" }}>
          <div className="card-head">
            <div>
              <h2>🔬 第三层：同行原网页要素 vs 我方知识库差集结论</h2>
              <p className="sub">
                来源网页：
                <a href={gapResult.url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                  {gapResult.page_elements.title || gapResult.url} ↗
                </a>
                （正文 {gapResult.page_elements.word_count} 字 · 表格 {gapResult.page_elements.table_count} 个 · 问答 {gapResult.page_elements.faq_items.length} 条）
              </p>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <button className="btn sm" onClick={onJumpBrain}>去知识库补填证据</button>
              <button
                className="btn sm primary"
                onClick={() =>
                  onJumpContent(
                    gapResult.question_text || gapResult.page_elements.title || "同行反超专题",
                    gapResult.knowledge_gap.plain_summary
                  )
                }
              >
                🚀 带入差距去写超越文章 →
              </button>
            </div>
          </div>
          {!gapResult.fetch_ok && <div className="notice warn">{gapResult.fetch_error}</div>}
          <div className="notice info" style={{ marginBottom: 12 }}>
            <b>人话结论：</b>{gapResult.knowledge_gap.plain_summary}
          </div>
          {gapResult.knowledge_gap.missing_facts.length > 0 && (
            <table className="tbl">
              <thead>
                <tr>
                  <th>缺口类型</th>
                  <th>对手原网页亮出的真实证据</th>
                  <th>我方知识库缺口说明</th>
                </tr>
              </thead>
              <tbody>
                {gapResult.knowledge_gap.missing_facts.map((mf, i) => (
                  <tr key={i}>
                    <td><span className="tag danger">{mf.label}</span></td>
                    <td style={{ fontSize: 13 }}><b>{mf.competitor_evidence}</b></td>
                    <td style={{ fontSize: 13, color: "var(--t2)" }}>{mf.plain_reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </div>
  );
};
