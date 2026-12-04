import React, { useEffect, useState } from "react";
import { RetestComparisonPanel } from "../components/RetestComparisonPanel";
import { API_ENDPOINTS } from "../config/apiConfig";
import { DEFAULT_THEME_TOKENS } from "../config/themeConfig";
import { requestApiJson } from "../services/apiClient";
import { type MetricsTimelineResult, fetchMetricsTimeline } from "../services/reportApi";
import type { MonitoringRunItem } from "../services/runApi";
import type { SharedPageProps } from "./types";

export const ResultsAndReportPage: React.FC<
  SharedPageProps & { onOpenBossReport: () => void }
> = ({ workspace, onJump, onOpenBossReport }) => {
  const [runs, setRuns] = useState<MonitoringRunItem[]>([]);
  const [timeline, setTimeline] = useState<MetricsTimelineResult | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      setLoading(true);
      try {
        const rList = await requestApiJson<MonitoringRunItem[]>(
          API_ENDPOINTS.workspaceRuns(workspace.id)
        );
        const completed = (rList || []).filter((r) => r.status === "completed");
        if (cancelled) return;
        setRuns(completed);

        const tl = await fetchMetricsTimeline(workspace.id).catch(() => null);
        if (!cancelled) setTimeline(tl);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [workspace.id]);

  const decayAlerts = timeline?.citation_decay_alerts ?? [];

  return (
    <div className="fade-in">
      <div className="eyebrow">优化前后效果对比 · 真实趋势与逐题原文对比</div>
      <div className="page-head">
        <div>
          <h1>📈 10. 优化前后效果对比</h1>
          <p className="lede">
            基于同一批锁定问题对比优化前后的 AI 提及率、推荐率与回答原文变化，并监测参考网页在线状态。
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={onOpenBossReport}>
            📊 打开客户老板诊断书
          </button>
          <a
            className="btn"
            href={API_ENDPOINTS.workspaceGrabOrderReportHtml(workspace.id)}
            target="_blank"
            rel="noreferrer"
          >
            🖨️ 导出独立打印版 HTML / PDF
          </a>
        </div>
      </div>

      {/* 常驻显示：参考网页掉线预警卡片 */}
      <div
        className="card"
        style={{
          marginBottom: 20,
          borderLeft: `4px solid ${decayAlerts.length > 0 ? "var(--warn)" : "var(--ok)"}`,
        }}
      >
        <div className="card-head">
          <div>
            <h2>
              {decayAlerts.length > 0
                ? `⚠️ 参考网页掉线预警（${decayAlerts.length} 条连续 2 轮未再被引用）`
                : "✅ 参考网页掉线预警"}
            </h2>
            <p className="sub">持续监测曾被 AI 引用的我方或第三方高权网页是否掉线或失效</p>
          </div>
          {decayAlerts.length > 0 && (
            <button className="btn sm" onClick={() => onJump("content")}>
              去生成更新内容 →
            </button>
          )}
        </div>
        {decayAlerts.length === 0 ? (
          <div className="notice ok" style={{ margin: 0 }}>
            当前所有已收录参考网页均正常在线
          </div>
        ) : (
          <div style={{ display: "grid", gap: 10 }}>
            {decayAlerts.map((al, idx) => (
              <div key={`${al.channel_id}-${al.url}-${idx}`} className="notice warn">
                <div style={{ fontWeight: 700 }}>
                  [{al.channel_name}] {al.title} · 已连续失踪 {al.missed_consecutive_runs} 轮
                </div>
                <div style={{ fontSize: 12, marginTop: 4, wordBreak: "break-all" }}>
                  失踪链接：{al.url}
                </div>
                <div style={{ fontSize: 12, marginTop: 4, color: "var(--t2)" }}>{al.suggestion}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      {!loading && runs.length < 2 && (
        <div className="notice info" style={{ marginBottom: 16, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <span>
            💡 当前仅有 <b>{runs.length}</b> 批已完成的 AI 实测。要看到真实的“优化前后对比曲线与逐题原文变化”，需要用<b>同一套锁定考卷</b>至少跑 2 次实测（优化前基线 1 次 + 优化后复测 1 次）。
          </span>
          <button className="btn sm primary" onClick={() => onJump("monitor")}>
            🛡️ 去 AI 排名监测跑实测 →
          </button>
        </div>
      )}

      {loading && runs.length === 0 ? (
        <div className="notice info">正在加载实测趋势与优化前后对比数据...</div>
      ) : (
        <RetestComparisonPanel
          tokens={DEFAULT_THEME_TOKENS}
          activeWorkspace={workspace}
          runs={runs}
          initialTimeline={timeline}
        />
      )}
    </div>
  );
};
