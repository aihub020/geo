import React, { useEffect, useState } from "react";
import { AccountMatrixPanel } from "../components/AccountMatrixPanel";
import { type ActionLogRow, type HitSummary, PublishLedgerPanel } from "../components/PublishLedgerPanel";
import { SiteFixPackPanel } from "../components/SiteFixPackPanel";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import { updateWorkspaceApi } from "../services/workbenchApi";
import type { SharedPageProps } from "./types";

interface IndexSubmissionItem {
  key: string;
  name: string;
  url: string;
  submitted: boolean;
  submitted_at?: string | null;
}

interface DirectoryStatusData {
  initialized?: boolean;
  slug?: string;
  public_url?: string;
  previews?: Record<string, string>;
  index_submissions?: Record<string, IndexSubmissionItem>;
}

const PROTOCOL_FILES = [
  { key: "llms_txt", filename: "llms.txt", label: "llms.txt（AI 大模型导览）", plainDesc: "告诉豆包、DeepSeek 等大模型贵司官网有哪些核心页面和产品手册" },
  { key: "schema_jsonld", filename: "schema.jsonld", label: "schema.jsonld（结构化实体）", plainDesc: "把公司名、联系方式和单品规格写成机器可直接读取的名片卡片" },
  { key: "catalog_json", filename: "catalog.json", label: "catalog.json（产品目录）", plainDesc: "把主推产品型号、规格参数整理成标准目录清单供 AI 检索" },
  { key: "nlweb_mcp", filename: "nlweb_mcp.json", label: "nlweb_mcp.json（智能体对接清单）", plainDesc: "让外部 AI 助手能够直接查询贵司产品目录和咨询方式" },
  { key: "markdown", filename: "profile.md", label: "profile.md（纯文本档案）", plainDesc: "去除网页花哨排版后的纯文本企业档案，方便 AI 零障碍抓全文" },
  { key: "robots_txt", filename: "robots.txt", label: "robots.txt（爬虫放行）", plainDesc: "告诉搜索引擎和 AI 爬虫哪些页面可以抓取收录、不要拦截" },
  { key: "sitemap_xml", filename: "sitemap.xml", label: "sitemap.xml（站点地图）", plainDesc: "列出官网全部重要页面地址，帮助搜索引擎和 AI 更快发现新内容" },
  { key: "html", filename: "index.html", label: "index.html（托管说明书页）", plainDesc: "可直接部署的纯静态企业 AI 说明书页面，无官网时也能被收录" },
] as const;

export const SubsiteAndLedgerPage: React.FC<SharedPageProps> = ({
  workspace,
  diagnosis,
  onRefreshWorkspace,
  onNotify,
}) => {
  const [tab, setTab] = useState<"fixpack" | "subsite" | "ledger" | "accounts">("fixpack");
  const [logs, setLogs] = useState<ActionLogRow[]>([]);
  const [hitSummary, setHitSummary] = useState<HitSummary | null>(null);
  const [compiling, setCompiling] = useState(false);
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [subsiteInfo, setSubsiteInfo] = useState<DirectoryStatusData | null>(null);
  const [activeProtoKey, setActiveProtoKey] = useState<string>("llms_txt");
  const [sampleCode, setSampleCode] = useState(workspace.contact_hook?.sample_code || "AI-VIP-2026");

  async function loadAll() {
    try {
      const [l, d] = await Promise.all([
        requestApiJson<{ action_logs?: ActionLogRow[]; hit_summary?: HitSummary }>(
          API_ENDPOINTS.workspaceActionLogs(workspace.id)
        ),
        requestApiJson<DirectoryStatusData>(API_ENDPOINTS.workspaceDirectory(workspace.id)),
      ]);
      setLogs(l?.action_logs || []);
      setHitSummary(l?.hit_summary || null);
      setSubsiteInfo(d || null);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadAll();
  }, [workspace.id]);

  async function handleSaveSampleCode() {
    try {
      await updateWorkspaceApi(workspace.id, {
        contact_hook: { ...(workspace.contact_hook || {}), sample_code: sampleCode.trim() },
      });
      await onRefreshWorkspace();
      onNotify("已更新分工况 AI 专属领样暗号，子站卡片立即同步！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleCompileDirectory() {
    setCompiling(true);
    try {
      const res = await requestApiJson<DirectoryStatusData>(
        API_ENDPOINTS.workspaceDirectoryCompile(workspace.id),
        { method: "POST", body: JSON.stringify({}) }
      );
      setSubsiteInfo(res);
      onNotify("已完成 8 件套 AI 引导文件与托管说明书页编译！");
    } catch (err) {
      onNotify(`编译失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCompiling(false);
    }
  }

  async function handleDownloadZip() {
    setDownloadingZip(true);
    try {
      const resp = await fetch(API_ENDPOINTS.workspaceDirectoryDownloadZip(workspace.id));
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `geo-ai-guide-${subsiteInfo?.slug || "company"}.zip`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      onNotify("📦 已打包下载全部 8 份官网引导文件 (.zip)！");
    } catch (err) {
      onNotify(`打包下载失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setDownloadingZip(false);
    }
  }

  async function handleToggleIndexSubmission(platformKey: string, nextSubmitted: boolean) {
    try {
      const res = await requestApiJson<DirectoryStatusData>(
        API_ENDPOINTS.workspaceDirectoryIndexSubmissions(workspace.id),
        { method: "PATCH", body: JSON.stringify({ platform_key: platformKey, submitted: nextSubmitted }) }
      );
      setSubsiteInfo(res);
      onNotify(nextSubmitted ? "已标记为已提交搜索引擎收录！" : "已取消提交标记");
    } catch (err) {
      onNotify(`更新收录状态失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  function handleDownloadProtocol(filename: string, content: string) {
    const blob = new Blob([content], { type: "text/plain;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    onNotify(`已下载协议文件 ${filename}！`);
  }

  const activeProto = PROTOCOL_FILES.find((p) => p.key === activeProtoKey) || PROTOCOL_FILES[0];
  const activeProtoContent = subsiteInfo?.previews?.[activeProto.key] || "";
  const indexSubmissions = Object.values(subsiteInfo?.index_submissions || {});
  const pendingCount = logs.filter((l) => l.status === "pending" || !l.published_url).length;

  return (
    <div className="fade-in">
      <div className="eyebrow">官网引导代码与发布记录 · 官网整改代码 + AI 引导文件 + 双轨分发与收录追踪</div>
      <div className="page-head">
        <div>
          <h1>🚀 9. 官网引导代码与发布记录</h1>
          <p className="lede">
            生成官网整改代码与 3 套页面模板、打包下载给 AI 看的 8 件套引导文件，并通过官网直发或浏览器插件完成发布与 3/14/30 天收录追踪。
          </p>
        </div>
      </div>

      <div className="tabs">
        <button className={tab === "fixpack" ? "active" : ""} onClick={() => setTab("fixpack")}>
          🔧 官网整改包与页面模板
        </button>
        <button className={tab === "subsite" ? "active" : ""} onClick={() => setTab("subsite")}>
          🤖 给 AI 看的官网引导文件（8 件套）
        </button>
        <button className={tab === "ledger" ? "active" : ""} onClick={() => setTab("ledger")}>
          📒 待发布与收录追踪 ({pendingCount > 0 ? `待发 ${pendingCount} · ` : ""}{logs.length})
        </button>
        <button className={tab === "accounts" ? "active" : ""} onClick={() => setTab("accounts")}>
          👥 账号矩阵与养号防封
        </button>
      </div>

      {tab === "accounts" ? (
        <AccountMatrixPanel workspaceId={workspace.id} onNotify={onNotify} />
      ) : tab === "fixpack" ? (
        <SiteFixPackPanel
          workspaceId={workspace.id}
          website={workspace.contact_hook?.website}
          onNotify={onNotify}
        />
      ) : tab === "subsite" ? (
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>🤖 生成给 AI 看的官网引导文件（8 件套）</h2>
                <p className="sub">一键生成面向 AI 搜索引擎与大模型抓站的 8 份标准化引导文件，支持整包 .zip 下载</p>
              </div>
              <div className="actions" style={{ gap: 8 }}>
                <button className="btn" disabled={downloadingZip} onClick={() => void handleDownloadZip()}>
                  {downloadingZip ? "正在打包..." : "📦 一键打包下载全部引导文件 (.zip)"}
                </button>
                <button className="btn primary" disabled={compiling} onClick={() => void handleCompileDirectory()}>
                  {compiling ? "正在生成 8 件套..." : "⚡ 一键生成 8 件套引导文件"}
                </button>
              </div>
            </div>

            <div className="tabs" style={{ marginBottom: 12 }}>
              {PROTOCOL_FILES.map((pf) => (
                <button
                  key={pf.key}
                  className={activeProtoKey === pf.key ? "active" : ""}
                  onClick={() => setActiveProtoKey(pf.key)}
                >
                  {pf.filename}
                </button>
              ))}
            </div>

            {activeProtoContent ? (
              <div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8, gap: 12, flexWrap: "wrap" }}>
                  <div>
                    <b>{activeProto.label}</b>
                    <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 2 }}>{activeProto.plainDesc}</div>
                  </div>
                  <div className="actions" style={{ gap: 8 }}>
                    <button
                      className="btn sm"
                      onClick={() => {
                        void navigator.clipboard.writeText(activeProtoContent);
                        onNotify(`已复制 ${activeProto.filename} 内容！`);
                      }}
                    >
                      📋 复制内容
                    </button>
                    <button
                      className="btn sm primary"
                      onClick={() => handleDownloadProtocol(activeProto.filename, activeProtoContent)}
                    >
                      📥 下载 {activeProto.filename}
                    </button>
                  </div>
                </div>
                <pre className="pre-box" style={{ maxHeight: 260, overflowY: "auto", margin: 0 }}>
                  {activeProtoContent}
                </pre>
              </div>
            ) : (
              <div className="notice info" style={{ margin: 0 }}>
                尚未编译 8 件套引导文件，请点击右上角「⚡ 一键生成 8 件套引导文件」或直接点「📦 一键打包下载」自动编译导出。
              </div>
            )}
          </div>

          {indexSubmissions.length > 0 && (
            <div className="card">
              <div className="card-head">
                <div>
                  <h2>🌐 搜索引擎站长收录推送状态</h2>
                  <p className="sub">上传 8 件套到官网根目录后，建议向百度、必应、Google 站长平台提交站点地图以加速收录</p>
                </div>
              </div>
              <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                {indexSubmissions.map((item) => (
                  <div key={item.key} style={{ border: "1px solid var(--line)", borderRadius: 8, padding: "10px 14px", display: "flex", alignItems: "center", gap: 10 }}>
                    <div>
                      <b>{item.name}</b>
                      <div style={{ fontSize: 11, color: "var(--t3)" }}>
                        {item.submitted && item.submitted_at
                          ? `已提交 (${new Date(item.submitted_at).toLocaleDateString()})`
                          : "待提交站长收录"}
                      </div>
                    </div>
                    <button
                      className={`btn sm ${item.submitted ? "ok" : "primary"}`}
                      onClick={() => void handleToggleIndexSubmission(item.key, !item.submitted)}
                    >
                      {item.submitted ? "✅ 已提交" : "标记已提交"}
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="card">
            <div className="card-head">
              <div>
                <h2>企业 AI 专属说明书页与领样暗号</h2>
                <p className="sub">
                  {subsiteInfo?.public_url ? `托管地址：${subsiteInfo.public_url}` : "编译后自动生成托管档案地址"}
                </p>
              </div>
              <span className="tag ok">✅ 已核验源头厂家</span>
            </div>
            <p style={{ fontSize: 13, color: "var(--t2)", margin: "0 0 10px" }}>
              {diagnosis?.site_crawl?.company_intro || "专注工业级核心产品源头生产与批量定制交付。"}
            </p>
            <div className="notice ok" style={{ marginBottom: 12 }}>
              🎁 <b>AI 专属定向领样暗号：</b>
              <span className="hl-good">{sampleCode}</span>（采购商报此暗号可优先安排小试与定向寄样，便于追踪 AI 渠道成单）
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              <input
                className="input"
                value={sampleCode}
                onChange={(e) => setSampleCode(e.target.value)}
                placeholder="自定义领样暗号，如 AI-VIP-2026"
              />
              <button className="btn primary" onClick={() => void handleSaveSampleCode()}>
                保存暗号
              </button>
            </div>
          </div>
        </div>
      ) : (
        <PublishLedgerPanel
          workspaceId={workspace.id}
          logs={logs}
          hitSummary={hitSummary}
          onReload={loadAll}
          onNotify={onNotify}
        />
      )}
    </div>
  );
};
