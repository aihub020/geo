import React, { useState } from "react";
import type { HallucinationRiskItem } from "../../services/judgeApi";
import type { MetricsOverviewResult } from "../../services/reportApi";
import type { RunDetailResult } from "../../services/runApi";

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

function fmtCi(ci: [number, number] | undefined): string {
  if (!ci) return "—";
  return `[${(ci[0] * 100).toFixed(1)}%, ${(ci[1] * 100).toFixed(1)}%]`;
}

export const EvidenceDetailView: React.FC<EvidenceDetailViewProps> = ({
  metricCode,
  backLabel,
  onBack,
  overview,
  runDetail,
  hallucinations,
}) => {
  const [tab, setTab] = useState<"raw" | "parsed" | "struct" | "history">("raw");
  const sm = overview?.self_metrics;

  const metaMap: Record<
    DrillMetricCode,
    { title: string; value: string; formula: string; ci: string; role: string }
  > = {
    EXPOSURE_RATE: {
      title: "曝光率 E · 口径与证据",
      value: sm && sm.sample_count > 0 ? fmtPct(sm.exposure_rate) : "暂无有效样本",
      formula: "宽口径命中目标品牌及关联主体的有效回答数 ÷ 有效回答总数 × 100%",
      ci: fmtCi(sm?.ci_bootstrap?.exposure_rate),
      role: "宽口径曝光（名称 / 别名 / 域名 / 候选清单）",
    },
    BRAND_MENTION_RATE: {
      title: "提及率 M · 口径与证据",
      value: sm && sm.sample_count > 0 ? fmtPct(sm.mention_rate) : "暂无有效样本",
      formula: "明确提及目标品牌的有效回答数 ÷ 有效回答总数 × 100%",
      ci: fmtCi(sm?.ci_bootstrap?.mention_rate),
      role: "NEUTRAL_MENTION / POSITIVE_RECOMMEND",
    },
    BRAND_RECOMMEND_RATE: {
      title: "推荐率 R · 口径与证据",
      value: sm && sm.sample_count > 0 ? fmtPct(sm.recommendation_rate) : "暂无有效样本",
      formula: "明确推荐目标品牌的有效回答数 ÷ 有效回答总数 × 100%",
      ci: fmtCi(sm?.ci_bootstrap?.recommendation_rate),
      role: "POSITIVE_RECOMMEND（强制满足 E ≥ M ≥ R）",
    },
    BRAND_FIRST_CHOICE_RATE: {
      title: "首选率 Top1 · 口径与证据",
      value: sm && sm.sample_count > 0 ? fmtPct(sm.top1_rate) : "暂无有效样本",
      formula: "明确处于第一顺位推荐的有效回答数 ÷ 有效回答总数 × 100%",
      ci: "—",
      role: "FIRST_CHOICE（顺位第一）",
    },
    HALLUCINATION: {
      title: "AI 幻觉与负面风险 · 证据明细",
      value: `${hallucinations.length} 条风险`,
      formula: "AI 回答中提取的参数/事实断言与已签收事实卡比对存在冲突或负面评价",
      ci: "—",
      role: "E1 原始回答 + E2 已核验事实卡",
    },
  };

  const info = metaMap[metricCode];
  const answers = runDetail?.answer_records ?? [];

  return (
    <div>
      <button type="button" className="back-btn" onClick={onBack}>
        ← 返回 {backLabel}
      </button>
      <div className="page-head">
        <div>
          <div className="eyebrow">Evidence · 口径与原始证据下钻</div>
          <h1>{info.title}</h1>
          <p className="lede">
            所有数值均由后端 <code>backend/app/metrics/</code> 纯函数计算，前端只消费展示，原始回答只增不改。
          </p>
        </div>
      </div>

      <div className="dash">
        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>口径定义 · MetricPoint</h2>
                <p className="sub">当前工作区最新有效评估批次的真实统计口径</p>
              </div>
            </div>
            <table className="geo-tbl" style={{ marginTop: 0 }}>
              <tbody>
                <tr>
                  <th style={{ width: 130 }}>当前值</th>
                  <td>
                    <strong style={{ fontSize: 18, color: "var(--brand)" }}>{info.value}</strong>
                  </td>
                </tr>
                <tr>
                  <th>计算公式</th>
                  <td>{info.formula}</td>
                </tr>
                <tr>
                  <th>样本量 / 题数</th>
                  <td>
                    n = {sm?.sample_count ?? 0} 条有效回答 · {sm?.question_count ?? 0} 题
                  </td>
                </tr>
                <tr>
                  <th>Bootstrap 95%CI</th>
                  <td>{info.ci}</td>
                </tr>
                <tr>
                  <th>判定版本 / 批次</th>
                  <td>
                    {overview?.judge_version ?? "未判定"} · 批次{" "}
                    {overview?.run ? overview.run.id.slice(0, 8) : "暂无"}（
                    {overview?.run?.channel_name ?? "—"}）
                  </td>
                </tr>
                <tr>
                  <th>语义角色</th>
                  <td>{info.role}</td>
                </tr>
              </tbody>
            </table>
          </section>

          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>证据四视图</h2>
                <p className="sub">从指标直接下钻到逐字保留的原始回答与冲突明细</p>
              </div>
            </div>
            <div className="detail-tabs">
              {(
                [
                  ["raw", `原始回答 (${answers.length})`],
                  ["parsed", `幻觉与解析 (${hallucinations.length})`],
                  ["struct", "结构化字段"],
                  ["history", "批次与版本"],
                ] as const
              ).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  className={`detail-tab ${tab === k ? "active" : ""}`}
                  onClick={() => setTab(k)}
                >
                  {label}
                </button>
              ))}
            </div>

            {tab === "raw" && (
              <div>
                {answers.length === 0 ? (
                  <p style={{ color: "var(--t3)" }}>
                    当前工作区暂无可下钻的原始回答，请先在首页或「GEO 监测」发起一次采样。
                  </p>
                ) : (
                  answers.slice(0, 12).map((a) => (
                    <div key={a.id} className="answer-card">
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                        <span className="geo-tag brand">第 {a.repeat_index} 轮</span>
                        <span className={`geo-tag ${a.is_valid ? "ok" : "danger"}`}>
                          {a.is_valid ? "有效回答" : `无效: ${a.invalid_reason ?? "异常"}`}
                        </span>
                        {a.search_triggered && <span className="geo-tag neutral">已联网</span>}
                        <span style={{ fontSize: 12, color: "var(--t3)" }}>{a.created_at}</span>
                      </div>
                      <p style={{ fontSize: 13, color: "var(--t2)", margin: "8px 0 0", fontWeight: 600 }}>
                        问题：{a.question_text}
                      </p>
                      <blockquote>{a.answer_text}</blockquote>
                      <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 8 }}>
                        引用信源：{a.citations.length > 0 ? a.citations.map((c) => c.domain).join(" / ") : "无引用链接"}
                      </div>
                    </div>
                  ))
                )}
              </div>
            )}

            {tab === "parsed" && (
              <div>
                {hallucinations.length === 0 ? (
                  <p style={{ color: "var(--ok)", fontWeight: 600 }}>
                    当前批次未检出 AI 参数幻觉冲突或负面风险。
                  </p>
                ) : (
                  hallucinations.map((h) => (
                    <div key={h.mention_id} className="answer-card">
                      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                        <span className="geo-tag danger">{h.entity_name}</span>
                        <span className="geo-tag warn">冲突 {h.conflicts.length} 处</span>
                        <span className="geo-tag neutral">立场：{h.stance}</span>
                      </div>
                      <p style={{ fontSize: 13, margin: "8px 0 4px", fontWeight: 600 }}>
                        问题：{h.question_text}
                      </p>
                      <blockquote>{h.answer_excerpt}</blockquote>
                      {h.suspected_misleading_sources.length > 0 && (
                        <div style={{ fontSize: 12, color: "var(--danger)", marginTop: 8 }}>
                          疑似误导信源：
                          {h.suspected_misleading_sources.map((s) => s.raw_url).join(" · ")}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            )}

            {tab === "struct" && (
              <table className="geo-tbl" style={{ marginTop: 0 }}>
                <thead>
                  <tr>
                    <th>字段</th>
                    <th>后端返回真实值</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>workspace_name</td>
                    <td>{overview?.workspace_name ?? "—"}</td>
                  </tr>
                  <tr>
                    <td>sample_count / question_count</td>
                    <td>
                      {sm?.sample_count ?? 0} / {sm?.question_count ?? 0}
                    </td>
                  </tr>
                  <tr>
                    <td>weighted_visibility</td>
                    <td>{fmtPct(sm?.weighted_visibility)}</td>
                  </tr>
                  <tr>
                    <td>share_of_voice / citation_share</td>
                    <td>
                      {fmtPct(sm?.share_of_voice)} / {fmtPct(sm?.citation_share)}
                    </td>
                  </tr>
                  <tr>
                    <td>channel_fingerprint</td>
                    <td>{overview?.run?.channel_fingerprint ?? "—"}</td>
                  </tr>
                </tbody>
              </table>
            )}

            {tab === "history" && (
              <ul className="check-list">
                <li>
                  <span className="check-mk y">✓</span>
                  <span>
                    原始回答 Append-only 不可变约束
                    <small>answer_records 表只增不改，所有重判均生成新版本记录</small>
                  </span>
                </li>
                <li>
                  <span className="check-mk y">✓</span>
                  <span>
                    三率防倒挂硬断言
                    <small>
                      E({fmtPct(sm?.exposure_rate)}) ≥ M({fmtPct(sm?.mention_rate)}) ≥ R(
                      {fmtPct(sm?.recommendation_rate)})
                    </small>
                  </span>
                </li>
                <li>
                  <span className="check-mk y">✓</span>
                  <span>
                    当前题库版本：{overview?.run?.question_set_version ?? "暂无"}
                    <small>冻结题库不可修改或删除，保证复测同口径</small>
                  </span>
                </li>
              </ul>
            )}
          </section>
        </div>

        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>下钻链路</h2>
                <p className="sub">全部在右侧主区内完成</p>
              </div>
            </div>
            <ul className="check-list">
              <li>
                <span className="check-mk y">1</span>
                <span>
                  指标卡 / 诊断项
                  <small>点击 KPI 数字或「查看」进入本页</small>
                </span>
              </li>
              <li>
                <span className="check-mk y">2</span>
                <span>
                  口径定义
                  <small>公式 / 样本量 / Bootstrap 95%CI / 批次指纹</small>
                </span>
              </li>
              <li>
                <span className="check-mk y">3</span>
                <span>
                  证据四视图
                  <small>原始回答 / 幻觉解析 / 结构化字段 / 历史约束</small>
                </span>
              </li>
            </ul>
          </section>
        </div>
      </div>
    </div>
  );
};
