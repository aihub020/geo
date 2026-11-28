import React, { useMemo, useState } from "react";
import { WorkspaceItem } from "../services/workspaceApi";
import {
  FullDiagnosisSummary,
  convertToClientPortalApi,
  deepCrawlWorkspaceApi,
  runFullDiagnosisApi,
} from "../services/workbenchApi";

interface ArchiveHallPageProps {
  workspaces: WorkspaceItem[];
  onRefreshWorkspaces: () => Promise<void>;
  onEnterWorkbench: (workspaceId: string) => void;
  onOpenBossReport: (workspaceId: string) => void;
  onNotify: (msg: string) => void;
  showCreateModal: boolean;
  onCloseCreateModal: () => void;
  onOpenCreateModal: () => void;
}

export const ArchiveHallPage: React.FC<ArchiveHallPageProps> = ({
  workspaces,
  onRefreshWorkspaces,
  onEnterWorkbench,
  onOpenBossReport,
  onNotify,
  showCreateModal,
  onCloseCreateModal,
  onOpenCreateModal,
}) => {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "audit" | "managed" | "portal">("all");
  const [crawlingId, setCrawlingId] = useState<string | null>(null);
  const [portalModalWs, setPortalModalWs] = useState<WorkspaceItem | null>(null);
  const [portalLoading, setPortalLoading] = useState(false);

  // 新建一键全网诊断表单
  const [companyName, setCompanyName] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [mainProducts, setMainProducts] = useState("");
  const [industryLabel, setIndustryLabel] = useState("");
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return workspaces.filter((ws) => {
      const cfg = (ws.whitelabel_config || {}) as Record<string, unknown>;
      const portalEnabled = Boolean(cfg.client_portal_enabled);
      if (statusFilter === "portal" && !portalEnabled) return false;
      if (statusFilter === "managed" && ws.tier !== "managed") return false;
      if (statusFilter === "audit" && (ws.tier !== "audit" || portalEnabled)) return false;
      if (!q) return true;
      const ind = String(cfg.custom_industry_label || ws.industry_pack || "").toLowerCase();
      const prods = ((ws.exclusive_scope?.products || []) as string[]).join(" ").toLowerCase();
      return ws.name.toLowerCase().includes(q) || ind.includes(q) || prods.includes(q);
    });
  }, [workspaces, search, statusFilter]);

  async function handleCreateDiagnosis(e: React.FormEvent) {
    e.preventDefault();
    if (!companyName.trim()) {
      setCreateError("请填写企业名称");
      return;
    }
    setCreating(true);
    setCreateError("");
    try {
      const prods = mainProducts
        .split(/[,，、\n]/)
        .map((s) => s.trim())
        .filter(Boolean);
      const summary = await runFullDiagnosisApi({
        company_name: companyName.trim(),
        website_url: websiteUrl.trim(),
        main_products: prods.length > 0 ? prods : undefined,
        industry_label: industryLabel.trim(),
        industry_pack: "general_b2b",
      });
      await onRefreshWorkspaces();
      onCloseCreateModal();
      setCompanyName("");
      setWebsiteUrl("");
      setMainProducts("");
      setIndustryLabel("");
      onNotify(
        `已完成「${summary.company_name}」全网免费深度采集：深爬官网 ${summary.stats.crawled_pages} 页，自动入库资料 ${summary.stats.facts_created} 条，发现同行 ${summary.stats.competitors_created} 家！`
      );
      onEnterWorkbench(summary.workspace_id);
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : "全网诊断采集失败，请检查网络或网址");
    } finally {
      setCreating(false);
    }
  }

  async function handleRecrawl(ws: WorkspaceItem) {
    setCrawlingId(ws.id);
    try {
      const res = await deepCrawlWorkspaceApi(ws.id);
      await onRefreshWorkspaces();
      onNotify(
        `已刷新「${ws.name}」最新全网数据：官网深爬 ${res.stats.crawled_pages} 页，新增资料 ${res.stats.facts_created} 条，新增采购词 ${res.stats.keywords_created} 条。`
      );
    } catch (err) {
      onNotify(`重新采集失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCrawlingId(null);
    }
  }

  async function handleEnablePortal(ws: WorkspaceItem) {
    setPortalLoading(true);
    try {
      await convertToClientPortalApi(ws.id);
      await onRefreshWorkspaces();
      setPortalModalWs({
        ...ws,
        tier: "managed",
        whitelabel_config: { ...(ws.whitelabel_config || {}), client_portal_enabled: true },
      });
      onNotify(`已为「${ws.name}」开通专属客户前台，专属访问链接已生成！`);
    } catch (err) {
      onNotify(`开通失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setPortalLoading(false);
    }
  }

  const portalLink = portalModalWs
    ? `${window.location.origin}${window.location.pathname}?client_token=${encodeURIComponent(portalModalWs.id)}`
    : "";

  return (
    <div className="fade-in">
      <div className="eyebrow">企业档案总大厅 · 支持管理 100+ 诊断留底企业</div>
      <div className="page-head">
        <div>
          <h1>🗂️ 企业诊断档案大厅</h1>
          <p className="lede">
            日常可批量为潜在企业跑免费全网深度诊断并留底出报告；签约后点击「一键开通客户专属端」，即可生成干净的企业独立前台链接（无草稿审核拦截锁）。
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={onOpenCreateModal}>
            ⚡ 新建一键全网诊断
          </button>
        </div>
      </div>

      {/* 顶部统计与筛选条 */}
      <div className="grid4" style={{ marginBottom: 20 }}>
        <div className="kpi">
          <div className="kpi-label">已建档企业总数</div>
          <div className="kpi-val">{workspaces.length}</div>
          <div className="kpi-sub">全部数据多租户独立隔离</div>
        </div>
        <div className="kpi ok">
          <div className="kpi-label">已开通客户专属端</div>
          <div className="kpi-val">
            {workspaces.filter((w) => Boolean((w.whitelabel_config || {}).client_portal_enabled)).length}
          </div>
          <div className="kpi-sub">签约客户独立干净访问视图</div>
        </div>
        <div className="kpi warn">
          <div className="kpi-label">服务优化中</div>
          <div className="kpi-val">{workspaces.filter((w) => w.tier === "managed").length}</div>
          <div className="kpi-sub">持续发稿与效果复测跟进</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">仅诊断留底</div>
          <div className="kpi-val">
            {workspaces.filter((w) => w.tier === "audit" && !(w.whitelabel_config || {}).client_portal_enabled).length}
          </div>
          <div className="kpi-sub">随时可一键进入工作台或导出谈单报告</div>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>全部企业诊断档案</h2>
            <p className="sub">按企业名、行业或主营产品即时筛选，每家企业均可一键进入实操台或生成客户专属端</p>
          </div>
          <div className="actions">
            <input
              className="input"
              style={{ width: 240 }}
              placeholder="搜索企业名称 / 行业 / 主营产品..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <select
              className="select"
              style={{ width: 150 }}
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
            >
              <option value="all">全部状态</option>
              <option value="audit">仅诊断留底</option>
              <option value="managed">服务优化中</option>
              <option value="portal">已开通客户端</option>
            </select>
          </div>
        </div>

        {filtered.length === 0 ? (
          <div className="notice info">
            暂无匹配的企业档案。请点击右上角「⚡ 新建一键全网诊断」，输入企业名与官网即可 10 秒免费深爬建档！
          </div>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>企业名称 & 行业</th>
                  <th>主营产品 / 官网</th>
                  <th>最近采集与底牌统计</th>
                  <th>当前状态</th>
                  <th style={{ width: 340 }}>实操动作</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((ws) => {
                  const cfg = (ws.whitelabel_config || {}) as Record<string, unknown>;
                  const diag = cfg.latest_full_diagnosis as FullDiagnosisSummary | undefined;
                  const portalOn = Boolean(cfg.client_portal_enabled);
                  const products =
                    (diag?.core_products && diag.core_products.length > 0
                      ? diag.core_products
                      : ws.exclusive_scope?.products || []) as string[];
                  const website = ws.contact_hook?.website || diag?.website_url || "";
                  return (
                    <tr key={ws.id}>
                      <td>
                        <strong>{ws.name}</strong>
                        <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 3 }}>
                          {String(cfg.custom_industry_label || ws.industry_pack)}
                        </div>
                      </td>
                      <td>
                        <div style={{ fontSize: 13 }}>{products.slice(0, 3).join("、") || "待深爬提取"}</div>
                        {website ? (
                          <a
                            href={website.startsWith("http") ? website : `https://${website}`}
                            target="_blank"
                            rel="noreferrer"
                            style={{ fontSize: 12, color: "var(--brand)" }}
                          >
                            {website}
                          </a>
                        ) : (
                          <span style={{ fontSize: 12, color: "var(--t3)" }}>未填官网</span>
                        )}
                      </td>
                      <td>
                        {diag ? (
                          <div style={{ fontSize: 12, color: "var(--t2)" }}>
                            <div>
                              官网深爬 <b>{diag.stats?.crawled_pages ?? 0}</b> 页 · 覆盖平台{" "}
                              <b>{diag.stats?.platforms_covered ?? 0}</b>/{diag.stats?.platforms_probed ?? 0}
                            </div>
                            <div style={{ color: "var(--t3)", marginTop: 2 }}>
                              同行 {diag.competitors?.length ?? 0} 家 · 采购词 {diag.keywords?.length ?? 0} 条 ·{" "}
                              {new Date(diag.generated_at).toLocaleDateString()}
                            </div>
                          </div>
                        ) : (
                          <span style={{ fontSize: 12, color: "var(--t3)" }}>尚未跑全网深度采集</span>
                        )}
                      </td>
                      <td>
                        {portalOn ? (
                          <span className="tag ok">🔓 已开通客户端</span>
                        ) : ws.tier === "managed" ? (
                          <span className="tag brand">🛠️ 服务优化中</span>
                        ) : (
                          <span className="tag neutral">📋 仅诊断留底</span>
                        )}
                      </td>
                      <td>
                        <div className="actions" style={{ gap: 6 }}>
                          <button className="btn sm primary" onClick={() => onEnterWorkbench(ws.id)}>
                            🛠️ 进入解决工作台
                          </button>
                          <button className="btn sm" onClick={() => onOpenBossReport(ws.id)}>
                            📊 诊断书
                          </button>
                          <button
                            className="btn sm"
                            disabled={crawlingId === ws.id}
                            onClick={() => void handleRecrawl(ws)}
                          >
                            {crawlingId === ws.id ? "采集中..." : "🔄 重采"}
                          </button>
                          <button className="btn sm" onClick={() => setPortalModalWs(ws)}>
                            🔓 客户端
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 新建一键全网诊断弹窗 */}
      {showCreateModal && (
        <div className="modal-mask" onClick={onCloseCreateModal}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>⚡ 新建一键全网免费深度诊断</h3>
              <button className="btn sm" onClick={onCloseCreateModal}>
                关闭
              </button>
            </div>
            <form onSubmit={(e) => void handleCreateDiagnosis(e)}>
              <div className="modal-body">
                <div className="notice ok">
                  🟢 本次操作全程走免费公开网页深爬 + 真实搜索下拉联想，<b>零在线付费大模型 API 费用</b>！自动为您填满企业基本资料库、探测 25+ 平台、挖掘真实同行与买家采购词。
                </div>
                {createError && <div className="notice danger">{createError}</div>}
                <div className="field">
                  <label>企业名称（必填）</label>
                  <input
                    className="input"
                    required
                    placeholder="例如：江苏华东耐腐泵业有限公司"
                    value={companyName}
                    onChange={(e) => setCompanyName(e.target.value)}
                  />
                </div>
                <div className="field">
                  <label>企业官网网址（选填，填写后自动顺着导航深爬 15~25 个核心内页提取产品与参数）</label>
                  <input
                    className="input"
                    placeholder="例如：https://www.example-factory.com"
                    value={websiteUrl}
                    onChange={(e) => setWebsiteUrl(e.target.value)}
                  />
                </div>
                <div className="grid2">
                  <div className="field">
                    <label>主营产品词（选填，逗号分隔；填官网时可自动提取）</label>
                    <input
                      className="input"
                      placeholder="例如：氟塑料磁力泵, 耐酸碱化工泵"
                      value={mainProducts}
                      onChange={(e) => setMainProducts(e.target.value)}
                    />
                  </div>
                  <div className="field">
                    <label>所属细分行业（选填，支持任意行业）</label>
                    <input
                      className="input"
                      placeholder="例如：化工泵阀 / 包装机械 / 环保新材料"
                      value={industryLabel}
                      onChange={(e) => setIndustryLabel(e.target.value)}
                    />
                  </div>
                </div>
              </div>
              <div className="modal-foot">
                <button type="button" className="btn" onClick={onCloseCreateModal}>
                  取消
                </button>
                <button type="submit" className="btn primary" disabled={creating}>
                  {creating ? "正在免费深爬官网与全网平台..." : "⚡ 立即启动免费深度诊断"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* 一键开通/管理客户专属端弹窗 */}
      {portalModalWs && (
        <div className="modal-mask" onClick={() => setPortalModalWs(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>🔓 客户专属前台管理 · {portalModalWs.name}</h3>
              <button className="btn sm" onClick={() => setPortalModalWs(null)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <p style={{ marginTop: 0, color: "var(--t2)" }}>
                客户通过专属链接进入后，系统将自动隐藏「企业诊断档案大厅」「系统后台配置」「内部同行扒皮工具与成本预算」，仅展示该企业自己的干净前台（看报告、改资料、领内容、看前后对比）。
              </p>
              {Boolean((portalModalWs.whitelabel_config || {}).client_portal_enabled) ? (
                <>
                  <div className="notice ok">✅ 该企业已开通专属客户前台，可直接复制下方链接发给客户老板！</div>
                  <div className="field">
                    <label>客户专属访问链接</label>
                    <div style={{ display: "flex", gap: 8 }}>
                      <input className="input" readOnly value={portalLink} />
                      <button
                        className="btn primary"
                        onClick={() => {
                          void navigator.clipboard.writeText(portalLink);
                          onNotify("已复制客户专属链接到剪贴板！");
                        }}
                      >
                        复制链接
                      </button>
                      <a className="btn" href={portalLink} target="_blank" rel="noreferrer">
                        新标签预览
                      </a>
                    </div>
                  </div>
                </>
              ) : (
                <div className="notice info">
                  当前企业处于「仅诊断留底」状态。点击下方按钮一键转正并开通专属客户前台。
                </div>
              )}
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setPortalModalWs(null)}>
                关闭
              </button>
              {!Boolean((portalModalWs.whitelabel_config || {}).client_portal_enabled) && (
                <button
                  className="btn primary"
                  disabled={portalLoading}
                  onClick={() => void handleEnablePortal(portalModalWs)}
                >
                  {portalLoading ? "开通中..." : "🔓 一键开通客户专属端"}
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
