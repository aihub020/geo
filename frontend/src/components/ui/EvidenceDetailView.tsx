import React, { useState } from "react";
import type { MetricsOverviewResult } from "../../services/reportApi";
import type { RunDetailResult } from "../../services/runApi";
import { SourceBadge } from "./SourceBadge";

export interface HallucinationRiskItem {
  mention_id: string;
  run_id: string;
  answer_record_id: string;
  question_id: string;
  question_text: string;
  entity_id: string;
  entity_name: string;
  entity_role: string;
  judge_version: string;
  stance: string;
  has_hallucination: boolean;
  has_negative_risk: boolean;
  conflicts: Array<{
    fact_card_id?: string;
    attribute?: string;
    expected?: string;
    actual?: string;
    result?: string;
  }>;
  answer_excerpt: string;
  suspected_misleading_sources: Array<{
    raw_url: string;
    domain: string;
    platform_type: string;
  }>;
  created_at: string;
}

export type DrillMetricCode =
  | "EXPOSURE_RATE"
  | "BRAND_MENTION_RATE"
  | "BRAND_RECOMMEND_RATE"
  | "BRAND_FIRST_CHOICE_RATE"
  | "HALLUCINATION";

interface EvidenceDetailViewProps {
  metricCode: DrillMetricCode;
  backLabel: string;
  onBack: () => void;
  overview: MetricsOverviewResult | null;
  runDetail: RunDetailResult | null;
  hallucinations: HallucinationRiskItem[];
}

function fmtPct(v: number | undefined | null): string {
  if (v === undefined || v === null || Number.isNaN(v)) return "暂无有效样本";
  return `${(v * 100).toFixed(1)}%`;
}

export const EvidenceDetailView: React.FC<EvidenceDetailViewProps> = ({
  metricCode,
  backLabel,
  onBack,
  overview,
  runDetail,
  hallucinations,
}) => {
  const [tab, setTab] = useState<"raw" | "parsed" | "struct">("raw");
  const sm = overview?.self_metrics;

  const metaMap: Record<DrillMetricCode, { title: string; value: string; formula: string }> = {
    EXPOSURE_RATE: {
      title: "曝光率 · 口径与原始证据下钻",
      value: sm && sm.sample_count > 0 ? fmtPct(sm.exposure_rate) : "暂无有效样本",
      formula: "宽口径命中目标品牌及关联主体的有效回答数 ÷ 有效回答总数 × 100%",
    },
    BRAND_MENTION_RATE: {
      title: "提及率 · 口径与原始证据下钻",
      value: sm && sm.sample_count > 0 ? fmtPct(sm.mention_rate) : "暂无有效样本",
      formula: "明确提及目标品牌的有效回答数 ÷ 有效回答总数 × 100%",
    },
    BRAND_RECOMMEND_RATE: {
      title: "推荐率 · 口径与原始证据下钻",
      value: sm && sm.sample_count > 0 ? fmtPct(sm.recommendation_rate) : "暂无有效样本",
      formula: "明确推荐目标品牌的有效回答数 ÷ 有效回答总数 × 100%",
    },
    BRAND_FIRST_CHOICE_RATE: {
      title: "首选率 · 口径与原始证据下钻",
      value: sm && sm.sample_count > 0 ? fmtPct(sm.top1_rate) : "暂无有效样本",
      formula: "明确处于第一顺位推荐的有效回答数 ÷ 有效回答总数 × 100%",
    },
    HALLUCINATION: {
      title: "AI 幻觉与负面风险 · 原始证据下钻",
      value: `${hallucinations.length} 条风险`,
      formula: "AI 回答中提取的参数/事实断言与已签收事实卡比对存在冲突或负面评价",
    },
  };

  const info = metaMap[metricCode];
  const answers = runDetail?.answer_records ?? [];

  return (
    <div className="fade-in">
      <button type="button" className="btn sm" style={{ marginBottom: 12 }} onClick={onBack}>
        ← 返回 {backLabel}
      </button>
      <div className="page-head">
        <div>
          <div className="eyebrow">原话与引用证据下钻</div>
          <h1>{info.title}</h1>
          <p className="lede">
            所有数值均由后端指标引擎纯函数计算，原始回答只增不改，支持逐条核对原话与引用链接。
          </p>
        </div>
        <SourceBadge
          kind={answers.length > 0 ? "real_crawl" : "not_detected"}
          capturedAt={runDetail?.run?.created_at}
          note={answers.length > 0 ? `共 ${answers.length} 条有效存证` : undefined}
        />
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <table className="tbl" style={{ marginTop: 0 }}>
          <tbody>
            <tr>
              <th style={{ width: 150 }}>当前口径值</th>
              <td>
                <strong style={{ fontSize: 18, color: "var(--brand)" }}>{info.value}</strong>
              </td>
            </tr>
            <tr>
              <th>计算公式</th>
              <td>{info.formula}</td>
            </tr>
            <tr>
              <th>有效样本 / 题数</th>
              <td>
                n = {sm?.sample_count ?? answers.length} 条 · {sm?.question_count ?? 0} 题
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <div className="tabs" style={{ marginBottom: 12 }}>
        <button className={tab === "raw" ? "active" : ""} onClick={() => setTab("raw")}>
          原始回答与引用 ({answers.length})
        </button>
        <button className={tab === "parsed" ? "active" : ""} onClick={() => setTab("parsed")}>
          AI 说错的信息 ({hallucinations.length})
        </button>
        <button className={tab === "struct" ? "active" : ""} onClick={() => setTab("struct")}>
          批次指标快照
        </button>
      </div>

      {tab === "raw" && (
        <div className="card">
          {answers.length === 0 ? (
            <div className="notice info">暂无已选批次的原始回答记录，请先在监测列表选择一条实测批次。</div>
          ) : (
            answers.map((ar, idx) => (
              <div
                key={ar.id}
                style={{ padding: 12, border: "1px solid var(--line)", borderRadius: 10, marginBottom: 10 }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8, marginBottom: 6 }}>
                  <b>
                    Q{idx + 1}. {ar.question_text}
                  </b>
                  <SourceBadge
                    kind={ar.is_valid ? "real_crawl" : "not_detected"}
                    capturedAt={ar.created_at}
                    note={ar.invalid_reason || undefined}
                  />
                </div>
                <div
                  style={{
                    fontSize: 13,
                    color: "var(--t2)",
                    whiteSpace: "pre-wrap",
                    lineHeight: 1.7,
                    background: "var(--card-sub)",
                    padding: 10,
                    borderRadius: 8,
                  }}
                >
                  {ar.answer_text}
                </div>
                {ar.citations.length > 0 && (
                  <div style={{ marginTop: 8, fontSize: 12 }}>
                    <b>AI 引用来源（{ar.citations.length} 条）：</b>
                    {ar.citations.map((c) => (
                      <a
                        key={c.id}
                        href={c.normalized_url || c.raw_url}
                        target="_blank"
                        rel="noreferrer"
                        style={{ color: "var(--brand)", marginRight: 10 }}
                      >
                        [{c.domain}] ↗
                      </a>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {tab === "parsed" && (
        <div className="card">
          {hallucinations.length === 0 ? (
            <div className="notice ok">当前工作区未检出幻觉冲突或负面立场。</div>
          ) : (
            hallucinations.map((h) => (
              <div
                key={h.mention_id}
                style={{ padding: 12, border: "1px solid var(--line)", borderRadius: 10, marginBottom: 10 }}
              >
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 6 }}>
                  <span className="tag danger">{h.entity_name}</span>
                  <span className="tag warn">冲突 {h.conflicts.length} 处</span>
                  <span className="tag neutral">立场：{h.stance}</span>
                </div>
                <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 4 }}>问题：{h.question_text}</div>
                <div style={{ fontSize: 13, color: "var(--t2)" }}>{h.answer_excerpt}</div>
                {h.suspected_misleading_sources.length > 0 && (
                  <div style={{ fontSize: 12, color: "var(--danger)", marginTop: 6 }}>
                    疑似误导信源：{h.suspected_misleading_sources.map((s) => s.raw_url).join(" · ")}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      )}

      {tab === "struct" && (
        <div className="card">
          <table className="tbl" style={{ marginTop: 0 }}>
            <thead>
              <tr>
                <th>指标字段</th>
                <th>后端计算值</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>工作区名称</td>
                <td>{overview?.workspace_name ?? "—"}</td>
              </tr>
              <tr>
                <td>加权可见度</td>
                <td>{fmtPct(sm?.weighted_visibility)}</td>
              </tr>
              <tr>
                <td>声量占比 / 引用占比</td>
                <td>
                  {fmtPct(sm?.share_of_voice)} / {fmtPct(sm?.citation_share)}
                </td>
              </tr>
              <tr>
                <td>通道指纹</td>
                <td>{overview?.run?.channel_fingerprint ?? "—"}</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
