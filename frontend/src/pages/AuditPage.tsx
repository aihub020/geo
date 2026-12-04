import React, { useState } from "react";
import { VideoGeoAuditTab } from "../components/VideoGeoAuditTab";
import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import { deepCrawlWorkspaceApi } from "../services/workbenchApi";
import type { SharedPageProps } from "./types";

interface WhiteboxMetric {
  key: string;
  name: string;
  status: string;
  deduction: number;
  detail: string;
  evidence_url?: string;
}

interface WhiteboxAuditResult {
  target_url: string;
  reachable: boolean;
  http_status?: number;
  page_title?: string;
  total_score: number;
  max_score: number;
  grade: string;
  metrics: WhiteboxMetric[];
}

interface ExportChecklistResult {
  filename: string;
  issue_count: number;
  content: string;
  format: string;
}

export const AuditPage: React.FC<SharedPageProps> = ({
  workspace,
  diagnosis,
  onRefreshWorkspace,
  onJump,
  onNotify,
}) => {
  const [activeMainTab, setActiveMainTab] = useState<"web" | "video">("web");
  const [scanning, setScanning] = useState(false);
  const [catFilter, setCatFilter] = useState("all");
  const [targetUrl, setTargetUrl] = useState(
    workspace.contact_hook?.website || diagnosis?.website_url || ""
  );
  const [runningWhitebox, setRunningWhitebox] = useState(false);
  const [whiteboxResult, setWhiteboxResult] = useState<WhiteboxAuditResult | null>(null);
  const [exporting, setExporting] = useState(false);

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

  async function handleWhiteboxAudit(e: React.FormEvent) {
    e.preventDefault();
    const url = targetUrl.trim();
    if (!url) {
      onNotify("请输入需要体检的企业官网网址（如 https://example.com）");
      return;
    }
    setRunningWhitebox(true);
    try {
      const res = await requestApiJson<WhiteboxAuditResult>(
        API_ENDPOINTS.workspaceWhiteboxGeoAudit(workspace.id),
        {
          method: "POST",
          body: JSON.stringify({ target_url: url }),
        },
        REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
      );
      setWhiteboxResult(res);
      onNotify(`白盒 GEO 可读性体检完成：综合得分 ${res.total_score}/${res.max_score}（评级 ${res.grade}）`);
    } catch (err) {
      onNotify(`白盒体检失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setRunningWhitebox(false);
    }
  }

  async function handleExportChecklist(format: "markdown" | "html") {
    setExporting(true);
    try {
      const res = await requestApiJson<ExportChecklistResult>(
        API_ENDPOINTS.workspaceAuditExportChecklist(workspace.id),
        {
          method: "POST",
          body: JSON.stringify({ format }),
        }
      );
      const mime = format === "html" ? "text/html;charset=utf-8" : "text/markdown;charset=utf-8";
      const blob = new Blob([res.content], { type: mime });
      const blobUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = res.filename || `geo_audit_checklist.${format === "html" ? "html" : "md"}`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(blobUrl);
      onNotify(`已导出整改清单「${res.filename}」（共 ${res.issue_count} 项问题）！`);
    } catch (err) {
      onNotify(`导出整改清单失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">官网与各平台体检 · 四步闭环体检卡 + 官网友好度检测</div>
      <div className="page-head">
        <div>
          <h1>🩺 6. 官网与各平台体检</h1>
          <p className="lede">
            逐项列出真实搜到的前 3 条公开链接、官网 AI 友好度检测、对生意的具体影响与可交接建站人员的整改清单。
          </p>
        </div>
        <div className="actions">
          <button className="btn" disabled={exporting} onClick={() => void handleExportChecklist("markdown")}>
            {exporting ? "导出中..." : "📥 导出整改清单 (文本版)"}
          </button>
          <button className="btn" disabled={exporting} onClick={() => void handleExportChecklist("html")}>
            📄 导出清单 (HTML)
          </button>
          <button className="btn" onClick={() => onJump("execution")}>
            🔧 去生成官网整改代码包
          </button>
          <button className="btn primary" disabled={scanning} onClick={() => void handleRescan()}>
            {scanning ? "正在并发扫描..." : "🔄 一键全渠道深度扫描"}
          </button>
        </div>
      </div>

      <div className="tabs" style={{ marginBottom: 16 }}>
        <button className={activeMainTab === "web" ? "active" : ""} onClick={() => setActiveMainTab("web")}>
          🌐 官网与全网平台体检
        </button>
        <button className={activeMainTab === "video" ? "active" : ""} onClick={() => setActiveMainTab("video")}>
          🎬 短视频 GEO 5 维诊断与老视频急救
        </button>
      </div>

      {activeMainTab === "video" ? (
        <VideoGeoAuditTab workspaceId={workspace.id} onNotify={onNotify} />
      ) : (
        <>
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>🔬 官网 AI 友好度检测（5 项硬指标扣分制）</h2>
            <p className="sub">
              实测检测 AI 爬虫放行、结构化数据、AI 说明书索引、正文渲染保留率与纯文本参数表
            </p>
          </div>
          {whiteboxResult && (
            <span className={`tag ${whiteboxResult.total_score >= 80 ? "ok" : whiteboxResult.total_score >= 50 ? "warn" : "danger"}`}>
              得分 {whiteboxResult.total_score}/{whiteboxResult.max_score} · 评级 {whiteboxResult.grade}
            </span>
          )}
        </div>

        <form onSubmit={(e) => void handleWhiteboxAudit(e)} style={{ display: "flex", gap: 10, marginBottom: whiteboxResult ? 14 : 0 }}>
          <input
            className="input"
            placeholder="输入官网网址，如 https://www.example.com"
            value={targetUrl}
            onChange={(e) => setTargetUrl(e.target.value)}
          />
          <button className="btn primary" type="submit" disabled={runningWhitebox}>
            {runningWhitebox ? "正在检测..." : "⚡ 检测官网 AI 友好度"}
          </button>
        </form>

        {whiteboxResult && (
          <div style={{ display: "grid", gap: 10 }}>
            <div style={{ fontSize: 13, color: "var(--t2)" }}>
              目标站点：<b>{whiteboxResult.target_url}</b> ｜ 连通状态：
              <b>{whiteboxResult.reachable ? `可达 (HTTP ${whiteboxResult.http_status ?? 200})` : "不可达"}</b>
              {whiteboxResult.page_title ? ` ｜ 标题：${whiteboxResult.page_title}` : ""}
            </div>
            <table className="tbl">
              <thead>
                <tr>
                  <th>检测项</th>
                  <th>状态</th>
                  <th>扣分</th>
                  <th>实测明细与整改建议</th>
                </tr>
              </thead>
              <tbody>
                {whiteboxResult.metrics.map((m) => (
                  <tr key={m.key}>
                    <td><b>{m.name}</b></td>
                    <td>
                      <span className={`tag ${m.status === "pass" ? "ok" : m.status === "warn" ? "warn" : "danger"}`}>
                        {m.status === "pass" ? "✅ 通过" : m.status === "warn" ? "⚠️ 预警" : "❌ 未通过"}
                      </span>
                    </td>
                    <td>{m.deduction > 0 ? `-${m.deduction} 分` : "0 分"}</td>
                    <td style={{ fontSize: 12, color: "var(--t2)" }}>
                      {m.detail}
                      {m.evidence_url && (
                        <a href={m.evidence_url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)", marginLeft: 8 }}>
                          查看链接 ↗
                        </a>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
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
              {p.search_query && (
                <div style={{ fontSize: 11, color: "var(--t3)", marginTop: 6 }}>
                  检索词：<code>{p.search_query}</code>
                  {p.verify_search_url && (
                    <a
                      href={p.verify_search_url}
                      target="_blank"
                      rel="noreferrer"
                      style={{ color: "var(--brand)", marginLeft: 8, fontWeight: 600 }}
                    >
                      去搜索引擎亲眼核验 ↗
                    </a>
                  )}
                </div>
              )}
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
                  <button className="btn sm primary" onClick={() => onJump("execution")}>
                    🔧 去生成真实官网整改代码包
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
        </>
      )}
    </div>
  );
};
