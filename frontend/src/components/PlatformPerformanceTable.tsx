import React from "react";
import { RUN_TYPE_LABELS, formatDisplayLabel } from "../config/displayLabels";
import { SourceBadge } from "./ui/SourceBadge";
import type { DiscoveredCompetitorItem, MonitoringRunItem, PlatformPerformanceRow } from "../services/runApi";

interface PlatformPerformanceTableProps {
  platforms: PlatformPerformanceRow[];
  runs: MonitoringRunItem[];
  discoveredCompetitors: DiscoveredCompetitorItem[];
  confirmingName: string | null;
  loadingDetail: boolean;
  onInspectRun: (runId: string) => void;
  onOpenPluginGuide: () => void;
  onConfirmCompetitor: (name: string) => void;
}

function fmtPct(rate: number | null): string {
  if (rate === null || rate === undefined) return "未测";
  return `${(rate * 100).toFixed(1)}%`;
}

function fmtWilson(ci: [number, number] | null): string {
  if (!ci) return "";
  return `95% CI ${(ci[0] * 100).toFixed(0)}%–${(ci[1] * 100).toFixed(0)}%`;
}

export const PlatformPerformanceTable: React.FC<PlatformPerformanceTableProps> = ({
  platforms,
  runs,
  discoveredCompetitors,
  confirmingName,
  loadingDetail,
  onInspectRun,
  onOpenPluginGuide,
  onConfirmCompetitor,
}) => {
  return (
    <div>
      {platforms.length === 0 ? (
        <div className="notice info">暂未加载到可用 AI 通道配置，请稍后刷新重试。</div>
      ) : (
        <table className="tbl">
          <thead>
            <tr>
              <th>AI 平台 / 通道</th>
              <th>采集模式与样本数</th>
              <th>提及率（含 Wilson 区间）</th>
              <th>推荐率（含 Wilson 区间）</th>
              <th>引用份额</th>
              <th>真实高频引用域名 Top3</th>
              <th>快捷操作</th>
            </tr>
          </thead>
          <tbody>
            {platforms.map((p) => (
              <tr key={p.channel_key}>
                <td>
                  <div style={{ fontWeight: 600 }}>{p.channel_name}</div>
                  <div style={{ fontSize: 11, color: "var(--t3)", marginTop: 2 }}>
                    {p.model_id}
                    {p.mode_group === "api_live" ? (p.has_api_key ? " · 密钥就绪" : " · 未配密钥") : ""}
                  </div>
                </td>
                <td>
                  <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    <span className={`tag ${p.mode_group === "api_live" ? "brand" : "neutral"}`}>
                      {p.mode_label}
                    </span>
                    <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
                      <SourceBadge
                        kind={p.tested ? "real_crawl" : "not_detected"}
                        capturedAt={p.latest_run_at || undefined}
                      />
                      <span style={{ fontSize: 12, color: "var(--t2)" }}>
                        {p.tested ? `N=${p.valid_sample_count}` : "未测"}
                      </span>
                    </div>
                  </div>
                </td>
                <td>
                  {p.tested ? (
                    <div>
                      <b>{fmtPct(p.mention_rate)}</b>
                      <div style={{ fontSize: 11, color: "var(--t3)" }}>{fmtWilson(p.mention_ci_wilson)}</div>
                    </div>
                  ) : (
                    <span style={{ color: "var(--t3)", fontSize: 12 }}>未测</span>
                  )}
                </td>
                <td>
                  {p.tested ? (
                    <div>
                      <b>{fmtPct(p.recommendation_rate)}</b>
                      <div style={{ fontSize: 11, color: "var(--t3)" }}>
                        {fmtWilson(p.recommendation_ci_wilson)}
                      </div>
                    </div>
                  ) : (
                    <span style={{ color: "var(--t3)", fontSize: 12 }}>未测</span>
                  )}
                </td>
                <td>
                  {p.tested ? (
                    <div>
                      <b>{fmtPct(p.citation_share)}</b>
                      <div style={{ fontSize: 11, color: "var(--t3)" }}>
                        我方 {p.self_citations} / 总 {p.total_citations}
                      </div>
                    </div>
                  ) : (
                    <span style={{ color: "var(--t3)", fontSize: 12 }}>未测</span>
                  )}
                </td>
                <td style={{ fontSize: 12 }}>
                  {!p.tested ? (
                    <span style={{ color: "var(--t3)" }}>未测</span>
                  ) : p.top_cited_domains.length === 0 ? (
                    <span style={{ color: "var(--t3)" }}>暂无引用链接</span>
                  ) : (
                    <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                      {p.top_cited_domains.map((d) => (
                        <span key={d.domain}>
                          <b>{d.domain}</b> ({d.count}次 · {d.share_pct}%)
                        </span>
                      ))}
                    </div>
                  )}
                </td>
                <td>
                  {p.tested && p.latest_run_id ? (
                    <button
                      className="btn sm primary"
                      disabled={loadingDetail}
                      onClick={() => onInspectRun(p.latest_run_id!)}
                    >
                      查看原文 →
                    </button>
                  ) : p.mode_group === "plugin_calibration" ? (
                    <button className="btn sm" onClick={onOpenPluginGuide}>
                      插件采集指引 →
                    </button>
                  ) : (
                    <span style={{ fontSize: 12, color: "var(--t3)" }}>待实测</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {discoveredCompetitors.length > 0 && (
        <div
          style={{
            marginTop: 14,
            padding: "12px 14px",
            borderRadius: 10,
            background: "var(--card-sub)",
            border: "1px solid var(--line)",
          }}
        >
          <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>
            🔎 AI 真实回答中发现的高频未追踪同行（确认后将加入竞品库并参与后续引文归因）
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {discoveredCompetitors.slice(0, 12).map((c) => (
              <div
                key={c.candidate_name}
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 6,
                  padding: "4px 8px",
                  borderRadius: 8,
                  background: "#fff",
                  border: "1px solid var(--line)",
                  fontSize: 12,
                }}
              >
                <span>
                  <b>{c.candidate_name}</b>（出现 {c.appearances} 次 · 最佳第 {c.best_rank} 位）
                </span>
                <button
                  className="btn sm primary"
                  disabled={confirmingName === c.candidate_name}
                  onClick={() => onConfirmCompetitor(c.candidate_name)}
                >
                  {confirmingName === c.candidate_name ? "入库中..." : "+ 确认入库"}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
      {runs.length > 0 && (
        <>
          <h3 style={{ fontSize: 14, margin: "16px 0 8px" }}>历史实测批次存证</h3>
          <table className="tbl">
            <thead>
              <tr>
                <th>通道名称</th>
                <th>采集模式</th>
                <th>类型</th>
                <th>有效存证</th>
                <th>来源状态</th>
                <th>时间</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {runs.slice(0, 8).map((r) => (
                <tr key={r.id}>
                  <td><b>{r.channel_name || r.channel_key}</b></td>
                  <td>
                    <span className={`tag ${r.kind === "consumer_manual" ? "neutral" : "brand"}`}>
                      {r.kind === "consumer_manual" ? "插件C端真机校准" : "API联网实测"}
                    </span>
                  </td>
                  <td><span className="tag neutral">{formatDisplayLabel(RUN_TYPE_LABELS, r.run_type)}</span></td>
                  <td><b>{r.valid_records_count ?? 0} 条</b></td>
                  <td>
                    <SourceBadge
                      kind={(r.valid_records_count ?? 0) > 0 ? "real_crawl" : "not_detected"}
                      capturedAt={r.created_at}
                    />
                  </td>
                  <td style={{ fontSize: 12 }}>{new Date(r.created_at).toLocaleString()}</td>
                  <td>
                    <button
                      className="btn sm primary"
                      disabled={loadingDetail}
                      onClick={() => onInspectRun(r.id)}
                    >
                      🔍 查看原文与引用
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
};
