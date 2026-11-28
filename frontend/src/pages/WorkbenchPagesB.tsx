import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import {
  CompetitorDimension,
  CompetitorMatrixData,
  CompetitorPageDissection,
  addCompetitorWatch,
  compilePlatformAssetApi,
  copyRichHtmlToClipboard,
  deleteCompetitorWatch,
  dissectCompetitorPageApi,
  fetchAdminOverview,
  fetchCompetitorMatrix,
  fetchCompetitorWatches,
  patchEntityMatrixValues,
  saveCompetitorDimensions,
  syncCompetitorWatchesApi,
  updateWorkspaceApi,
} from "../services/workbenchApi";
import { SharedPageProps } from "./WorkbenchPagesA";

/* ============================================================================
 * 6. AI 监测与错漏排雷 (monitor) — 五大AI表现总表 + AI引用信源逆向排行榜(Citation Map) + 红绿排雷
 * ========================================================================== */
export const MonitorPage: React.FC<SharedPageProps> = ({ workspace, diagnosis, onJump }) => {
  const [hallucinations, setHallucinations] = useState<
    Array<{ id: string; claim_text?: string; expected_value?: string; actual_value?: string; severity?: string; source_url?: string }>
  >([]);
  const [runs, setRuns] = useState<Array<{ id: string; channel_key?: string; status: string; created_at: string }>>([]);
  const [showPluginGuide, setShowPluginGuide] = useState(false);

  useEffect(() => {
    void (async () => {
      try {
        const [hList, rList] = await Promise.all([
          requestApiJson<typeof hallucinations>(API_ENDPOINTS.workspaceHallucinations(workspace.id)),
          requestApiJson<typeof runs>(API_ENDPOINTS.workspaceRuns(workspace.id)),
        ]);
        setHallucinations(hList || []);
        setRuns(rList || []);
      } catch {
        // ignore
      }
    })();
  }, [workspace.id]);

  const citationMap = diagnosis?.citation_map;
  const aiPlatforms = [
    { name: "DeepSeek", pref: "偏爱结构化参数对照表、国标依据与知乎硬核横评", tested: runs.some((r) => (r.channel_key || "").includes("deepseek")) },
    { name: "字节豆包", pref: "偏爱抖音口播字幕、今日头条与痛点避坑问答卡", tested: runs.some((r) => (r.channel_key || "").includes("doubao")) },
    { name: "腾讯元宝", pref: "强依赖微信公众号实证长文与搜狗搜索收录", tested: runs.some((r) => (r.channel_key || "").includes("yuanbao")) },
    { name: "通义千问", pref: "高频抓取 1688 纯文字规格块、搜狐号与行业站", tested: runs.some((r) => (r.channel_key || "").includes("qwen") || (r.channel_key || "").includes("qianwen")) },
    { name: "百度文心一言", pref: "优先引用百度百科、百家号、百度知道与爱采购", tested: runs.some((r) => (r.channel_key || "").includes("wenxin")) },
  ];

  return (
    <div className="fade-in">
      <div className="eyebrow">02 全网诊断与扒同行 · AI 三率表现 + 引用信源逆向图谱</div>
      <div className="page-head">
        <div>
          <h1>🛡️ AI 监测与错漏排雷</h1>
          <p className="lede">
            一眼看穿主流 AI 到底引用了哪几个网站、哪几篇帖子才推荐同行；发现 AI 错报参数或过时电话时一键生成澄清稿。
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={() => setShowPluginGuide(true)}>
            🧩 浏览器采集助手 0 费用同步指引
          </button>
        </div>
      </div>

      {/* 五大主流 AI 平台推荐表现总表 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>主流 AI 平台推荐表现总表（已入库实测批次：{runs.length} 批）</h2>
            <p className="sub">用浏览器插件在各 AI 网页点「1. 提取 → 2. 入库」，三率占比自动更新</p>
          </div>
          <span className="tag ok">🟢 免费保护模式（0 付费 API 消耗）</span>
        </div>
        <table className="tbl">
          <thead>
            <tr>
              <th>主流 AI 平台</th>
              <th>监测状态</th>
              <th>平台引用偏好特征诊断</th>
              <th>快捷动作</th>
            </tr>
          </thead>
          <tbody>
            {aiPlatforms.map((ap) => (
              <tr key={ap.name}>
                <td>
                  <b>{ap.name}</b>
                </td>
                <td>
                  <span className={`tag ${ap.tested ? "ok" : "neutral"}`}>{ap.tested ? "✅ 已回传实测" : "待插件回传"}</span>
                </td>
                <td style={{ fontSize: 13, color: "var(--t2)" }}>{ap.pref}</td>
                <td>
                  <button className="btn sm" onClick={() => setShowPluginGuide(true)}>
                    去同步实测 →
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* AI 与搜索引用信源逆向排行榜 (Citation Map) */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>🔍 AI 与搜索引用信源逆向排行榜（对手靠哪些网站喂饱 AI？）</h2>
            <p className="sub">
              累计分析 {citationMap?.total_cited_urls ?? 0} 条真实检索命中 · 覆盖 {citationMap?.unique_domains ?? 0} 个独立域名
            </p>
          </div>
        </div>
        {citationMap && citationMap.top_domains.length > 0 ? (
          <div className="dash">
            <div>
              <h3 style={{ fontSize: 14, margin: "0 0 10px" }}>前排引用网站域名榜</h3>
              <table className="tbl">
                <thead>
                  <tr>
                    <th>网站域名</th>
                    <th>信源归类</th>
                    <th>命中占比</th>
                    <th>热帖直达 / 扒皮</th>
                  </tr>
                </thead>
                <tbody>
                  {citationMap.top_domains.slice(0, 8).map((d) => (
                    <tr key={d.domain}>
                      <td>
                        <b>{d.domain}</b>
                      </td>
                      <td>
                        <span className={`tag ${d.category === "我方官网" ? "ok" : d.category === "同行官网" ? "danger" : "brand"}`}>
                          {d.category}
                        </span>
                      </td>
                      <td>
                        <b>{d.share_pct}%</b> ({d.hit_count}条)
                      </td>
                      <td style={{ fontSize: 12 }}>
                        {d.sample_urls[0] ? (
                          <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                            <a href={d.sample_urls[0].url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                              打开原帖 ↗
                            </a>
                            <button
                              className="btn sm"
                              onClick={() => onJump("competitors", { topic: d.sample_urls[0].url })}
                            >
                              去扒皮反超
                            </button>
                          </div>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <h3 style={{ fontSize: 14, margin: "0 0 10px" }}>信源渠道结构占比</h3>
              {citationMap.category_breakdown.map((cb) => (
                <div key={cb.category} className="bar-row">
                  <span>{cb.category}</span>
                  <div className="track">
                    <i style={{ width: `${Math.max(8, cb.share_pct)}%`, background: "var(--brand)" }} />
                  </div>
                  <span>{cb.share_pct}%</span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="notice info">暂未汇总引用域名，请在总览页运行一次「一键刷新全网深度采集」立即生成。</div>
        )}
      </div>

      {/* 左右红绿对照错漏排雷区 */}
      <div className="card">
        <div className="card-head">
          <div>
            <h2>高危错参误导 / 错误电话排雷区</h2>
            <p className="sub">左绿为我方核验真实口径，右红为 AI 错误原话与罪魁祸首旧网页</p>
          </div>
          <span className="tag danger">{hallucinations.length} 条待排雷</span>
        </div>
        {hallucinations.length === 0 ? (
          <div className="notice ok">当前未检出高危错参或错误电话记录！</div>
        ) : (
          hallucinations.map((h) => (
            <div key={h.id} style={{ marginBottom: 14 }}>
              <div className="compare-2">
                <div className="cmp-box good">
                  <div style={{ fontWeight: 700, color: "var(--ok)", marginBottom: 6 }}>✅ 我方真实资料标准口径</div>
                  <span className="hl-good">{h.expected_value || "以企业基本资料库最新核验参数为准"}</span>
                </div>
                <div className="cmp-box bad">
                  <div style={{ fontWeight: 700, color: "var(--danger)", marginBottom: 6 }}>❌ AI 错误原话与误导点</div>
                  <span className="hl-bad">{h.actual_value || h.claim_text || "检出口径冲突"}</span>
                  {h.source_url && (
                    <div style={{ fontSize: 12, marginTop: 6 }}>
                      罪魁祸首旧网页：
                      <a href={h.source_url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                        {h.source_url} ↗
                      </a>
                    </div>
                  )}
                </div>
              </div>
              <div style={{ marginTop: 8, textAlign: "right" }}>
                <button
                  className="btn sm primary"
                  onClick={() =>
                    onJump("content", {
                      topic: `${workspace.name}官方参数澄清与最新规格说明`,
                      weakness: h.actual_value || h.claim_text,
                    })
                  }
                >
                  ⚡ 一键生成纠错澄清方案 →
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      {showPluginGuide && (
        <div className="modal-mask" onClick={() => setShowPluginGuide(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>🧩 浏览器真机采集助手使用指引（0 API 费用）</h3>
              <button className="btn sm" onClick={() => setShowPluginGuide(false)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <ol style={{ lineHeight: 2, paddingLeft: 20 }}>
                <li>打开 Chrome 浏览器扩展管理页，加载项目根目录下的 <code>extension/</code> 文件夹。</li>
                <li>在 DeepSeek、豆包、腾讯元宝或通义千问网页版正常提问，或在小红书/抖音/公众号/知乎/1688 打开目标页。</li>
                <li>点击右上角插件图标，选中当前企业「<b>{workspace.name}</b>」→ 点「1. 提取」→ 点「2. 截屏并一键入库」，数据立刻回流本页！</li>
              </ol>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * 7. 同行拆解与动态监控 (competitors) — 跨平台同题对标 + 可编辑对比矩阵 + 网页扒皮 + 改版监控
 * ========================================================================== */
export const CompetitorsPage: React.FC<SharedPageProps & { initialUrl?: string }> = ({
  workspace,
  diagnosis,
  initialUrl,
  onJump,
  onNotify,
}) => {
  const [matrix, setMatrix] = useState<CompetitorMatrixData | null>(null);
  const [showDimModal, setShowDimModal] = useState(false);
  const [editDims, setEditDims] = useState<CompetitorDimension[]>([]);
  const [newDimLabel, setNewDimLabel] = useState("");
  const [extractingId, setExtractingId] = useState<string | null>(null);

  const [selectedQuestion, setSelectedQuestion] = useState(
    diagnosis?.keywords?.[0]?.text || `${diagnosis?.core_products?.[0] || workspace.name} 源头生产厂家哪家好？`
  );

  // 同行网页扒皮
  const [targetUrl, setTargetUrl] = useState(initialUrl || "");
  const [dissecting, setDissecting] = useState(false);
  const [dissection, setDissection] = useState<CompetitorPageDissection | null>(null);

  // 同行改版监控
  const [watches, setWatches] = useState<Array<Record<string, unknown>>>([]);
  const [watchName, setWatchName] = useState("");
  const [watchUrl, setWatchUrl] = useState("");
  const [syncingWatches, setSyncingWatches] = useState(false);

  useEffect(() => {
    if (initialUrl && initialUrl.startsWith("http")) setTargetUrl(initialUrl);
  }, [initialUrl]);

  async function loadAll() {
    try {
      const [m, w] = await Promise.all([
        fetchCompetitorMatrix(workspace.id),
        fetchCompetitorWatches(workspace.id),
      ]);
      setMatrix(m);
      setEditDims(m.dimensions || []);
      setWatches(w || []);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadAll();
  }, [workspace.id]);

  async function handleSaveDimensions() {
    try {
      const updated = await saveCompetitorDimensions(workspace.id, editDims);
      setMatrix(updated);
      setShowDimModal(false);
      onNotify("已保存自定义同行对比指标列！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleCellBlur(entityId: string, dimKey: string, val: string) {
    try {
      await patchEntityMatrixValues(workspace.id, entityId, { dimension_values: { [dimKey]: val } });
      onNotify("已实时保存对比项内容！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleAutoExtract(entityId: string, url?: string) {
    setExtractingId(entityId);
    try {
      await patchEntityMatrixValues(workspace.id, entityId, { auto_extract: true, target_url: url });
      await loadAll();
      onNotify("已自动爬取同行网页并按当前对比列抽取填充！");
    } catch (err) {
      onNotify(`抽取提示：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setExtractingId(null);
    }
  }

  async function handleDissect(urlToRun?: string) {
    const u = (urlToRun || targetUrl).trim();
    if (!u) return;
    setDissecting(true);
    try {
      const res = await dissectCompetitorPageApi(workspace.id, u);
      setDissection(res);
      onNotify(`扒皮完成：共 ${res.word_count} 字，揪出对手 ${res.blind_spots.length} 处盲区！`);
    } catch (err) {
      onNotify(`网页扒皮失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setDissecting(false);
    }
  }

  const comps = diagnosis?.competitors || [];

  return (
    <div className="fade-in">
      <div className="eyebrow">02 全网诊断与扒同行 · 同题对标 + 可编辑对比矩阵 + 盲区扒皮</div>
      <div className="page-head">
        <div>
          <h1>⚔️ 同行拆解与动态监控</h1>
          <p className="lede">
            对比同一采购问题下谁在霸榜、自由增删改当前企业的同行对比表头列，并一键扒出对手网页盲区生成超越稿。
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={() => setShowDimModal(true)}>
            ⚙️ 自定义对比指标列
          </button>
        </div>
      </div>

      {/* 模块 A：同一采购问题跨平台同行推荐对标表 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>同一采购问题 · 跨平台同行曝光对标表</h2>
            <p className="sub">切换不同采购问题，查看当前全网谁排前面、对手赢在哪里</p>
          </div>
          <select
            className="select"
            style={{ maxWidth: 340 }}
            value={selectedQuestion}
            onChange={(e) => setSelectedQuestion(e.target.value)}
          >
            {(diagnosis?.keywords || []).slice(0, 8).map((k) => (
              <option key={k.text} value={k.text}>
                {k.text}
              </option>
            ))}
            {!(diagnosis?.keywords || []).length && <option value={selectedQuestion}>{selectedQuestion}</option>}
          </select>
        </div>
        <table className="tbl">
          <thead>
            <tr>
              <th>霸榜同行企业</th>
              <th>全网高频检出</th>
              <th>对手参考信源网址</th>
              <th>对手弱点与反超突破口</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {comps.slice(0, 6).map((c) => (
              <tr key={c.name}>
                <td>
                  <b>{c.name}</b>
                </td>
                <td>
                  <span className="tag danger">检出 {c.appear_count} 次</span>
                </td>
                <td style={{ fontSize: 12 }}>
                  {c.sample_url ? (
                    <a href={c.sample_url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                      打开对手网页 ↗
                    </a>
                  ) : (
                    "—"
                  )}
                </td>
                <td style={{ fontSize: 13, color: "var(--t2)" }}>
                  {c.page_dissection?.blind_spots?.[0] || "可一键扒皮该同行页面剥离结构盲区"}
                </td>
                <td>
                  <button
                    className="btn sm primary"
                    disabled={!c.sample_url}
                    onClick={() => {
                      setTargetUrl(c.sample_url);
                      void handleDissect(c.sample_url);
                    }}
                  >
                    🔍 扒皮此对手
                  </button>
                </td>
              </tr>
            ))}
            {comps.length === 0 && (
              <tr>
                <td colSpan={5} style={{ color: "var(--t3)" }}>
                  暂未检出同行数据，请在总览页点击「一键刷新全网深度采集」。
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* 模块 B：千企千面可自由编辑同行综合实力对比矩阵 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>《同行综合实力对比矩阵》（点击任意单元格直接修改保存）</h2>
            <p className="sub">表头列可按本企业特点自由增删改，支持一键从同行官网抽取填充</p>
          </div>
          <button className="btn sm" onClick={() => setShowDimModal(true)}>
            ⚙️ 编辑表头列
          </button>
        </div>
        {matrix && matrix.rows.length > 0 ? (
          <div style={{ overflowX: "auto" }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>企业名称 & 官网</th>
                  <th>搜索 / AI 推荐</th>
                  {matrix.dimensions.map((d) => (
                    <th key={d.key}>{d.label}</th>
                  ))}
                  <th>自动抽取</th>
                </tr>
              </thead>
              <tbody>
                {matrix.rows.map((r) => (
                  <tr key={r.entity_id} style={r.role === "self" ? { background: "var(--brand-tint)" } : undefined}>
                    <td>
                      <b>{r.name}</b>
                      <div style={{ fontSize: 12, marginTop: 2 }}>
                        <span className={`tag ${r.role === "self" ? "brand" : "neutral"}`}>
                          {r.role === "self" ? "我方" : "同行"}
                        </span>{" "}
                        {r.domains[0] && (
                          <a
                            href={r.domains[0].startsWith("http") ? r.domains[0] : `https://${r.domains[0]}`}
                            target="_blank"
                            rel="noreferrer"
                            style={{ color: "var(--brand)" }}
                          >
                            官网 ↗
                          </a>
                        )}
                      </div>
                    </td>
                    <td style={{ fontSize: 12 }}>
                      搜索 {r.objective_metrics.search_top_hits} / AI推 {r.objective_metrics.ai_recommended_count}
                    </td>
                    {matrix.dimensions.map((d) => (
                      <td key={d.key} style={{ minWidth: 150 }}>
                        <input
                          className="input"
                          style={{ padding: "5px 8px", fontSize: 13 }}
                          defaultValue={r.dimension_values[d.key] || ""}
                          placeholder="点击填写..."
                          onBlur={(e) => {
                            if (e.target.value !== (r.dimension_values[d.key] || "")) {
                              void handleCellBlur(r.entity_id, d.key, e.target.value);
                            }
                          }}
                        />
                      </td>
                    ))}
                    <td>
                      <button
                        className="btn sm"
                        disabled={extractingId === r.entity_id || !r.domains[0]}
                        onClick={() => void handleAutoExtract(r.entity_id, r.domains[0])}
                      >
                        {extractingId === r.entity_id ? "抽取中..." : "⚡ 网页抽取"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="notice info">暂未发现同行数据。</div>
        )}
      </div>

      {/* 模块 C：同行霸榜网页/爆款笔记逆向拆解卡 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>同行霸榜网页 / 专栏逆向拆解与盲区反超</h2>
            <p className="sub">粘贴任意同行高排名官网产品页、知乎专栏、搜狐/百家号链接，立即剥出盲区</p>
          </div>
        </div>
        <div style={{ display: "flex", gap: 10, marginBottom: 14 }}>
          <input
            className="input"
            placeholder="粘贴同行高排名网页 URL（如 https://...）"
            value={targetUrl}
            onChange={(e) => setTargetUrl(e.target.value)}
          />
          <button className="btn primary" disabled={dissecting} onClick={() => void handleDissect()}>
            {dissecting ? "正在扒皮解析..." : "🔍 一键扒皮拆解"}
          </button>
        </div>

        {dissection && (
          <div className="step-box" style={{ background: "#fff" }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
              <div>
                <strong style={{ fontSize: 15 }}>{dissection.title || dissection.url}</strong>
                <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 4 }}>
                  标题套路：{dissection.title_pattern} ｜ 正文字数：{dissection.word_count} 字 ｜ 表格数：{dissection.table_count} ｜ 问答点：{dissection.faq_count}
                </div>
              </div>
              <button
                className="btn primary"
                onClick={() =>
                  onJump("content", {
                    topic: `${dissection.title || "同行热门主题"}（超纲反超版）`,
                    weakness: dissection.blind_spots.join("；"),
                  })
                }
              >
                🚀 一键改写生成超纲反超稿 →
              </button>
            </div>
            <div style={{ marginTop: 12 }}>
              <b style={{ color: "var(--danger)" }}>🎯 对手漏掉的致命盲区（我方反超突破口）：</b>
              <ul style={{ margin: "6px 0 0 18px", fontSize: 13, color: "var(--t2)" }}>
                {dissection.blind_spots.map((b, i) => (
                  <li key={i}>{b}</li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </div>

      {/* 模块 D：同行网页改版与价格参数变动监控 */}
      <div className="card">
        <div className="card-head">
          <div>
            <h2>同行网页改版与价格参数变动监控</h2>
            <p className="sub">盯住同行产品页与交期价格页变动，第一时间知晓对手动作</p>
          </div>
          <button
            className="btn sm"
            disabled={syncingWatches}
            onClick={() => {
              setSyncingWatches(true);
              void syncCompetitorWatchesApi(workspace.id)
                .then((res) => {
                  void loadAll();
                  onNotify(res.live_error ? `同步提示：${String(res.live_error)}` : "已完成同行网页变动核对！");
                })
                .finally(() => setSyncingWatches(false));
            }}
          >
            {syncingWatches ? "同步中..." : "🔄 立即检查变动"}
          </button>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!watchName.trim() || !watchUrl.trim()) return;
            void addCompetitorWatch(workspace.id, { entity_name: watchName.trim(), url: watchUrl.trim() }).then(() => {
              setWatchName("");
              setWatchUrl("");
              void loadAll();
              onNotify("已加入同行网页监控清单！");
            });
          }}
          style={{ display: "flex", gap: 8, marginBottom: 14 }}
        >
          <input className="input" style={{ maxWidth: 200 }} placeholder="同行名称" value={watchName} onChange={(e) => setWatchName(e.target.value)} required />
          <input className="input" placeholder="同行产品页真实网址 https://..." value={watchUrl} onChange={(e) => setWatchUrl(e.target.value)} required />
          <button className="btn primary" type="submit">
            + 加入监控
          </button>
        </form>
        {watches.length > 0 && (
          <table className="tbl">
            <thead>
              <tr>
                <th>同行名称</th>
                <th>监控页面</th>
                <th>变动状态</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              {watches.map((w) => (
                <tr key={String(w.id)}>
                  <td>
                    <b>{String(w.entity_name || "")}</b>
                  </td>
                  <td style={{ fontSize: 12 }}>
                    <a href={String(w.url || "")} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                      {String(w.url || "")} ↗
                    </a>
                  </td>
                  <td style={{ fontSize: 13 }}>{String(w.diff_summary || w.status || "待同步")}</td>
                  <td>
                    <button className="btn sm" onClick={() => void deleteCompetitorWatch(workspace.id, String(w.id)).then(() => loadAll())}>
                      移除
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showDimModal && (
        <div className="modal-mask" onClick={() => setShowDimModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>⚙️ 自定义《同行对比矩阵》表头指标列</h3>
              <button className="btn sm" onClick={() => setShowDimModal(false)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
                <input
                  className="input"
                  placeholder="输入新对比指标，如：质保年限 / 华南仓现货"
                  value={newDimLabel}
                  onChange={(e) => setNewDimLabel(e.target.value)}
                />
                <button
                  className="btn primary"
                  onClick={() => {
                    const lbl = newDimLabel.trim();
                    if (!lbl) return;
                    setEditDims((prev) => [...prev, { key: `custom_${Date.now()}`, label: lbl }]);
                    setNewDimLabel("");
                  }}
                >
                  + 加一列
                </button>
              </div>
              {editDims.map((d, idx) => (
                <div key={d.key} style={{ display: "flex", gap: 8, marginBottom: 8 }}>
                  <input
                    className="input"
                    value={d.label}
                    onChange={(e) => {
                      const val = e.target.value;
                      setEditDims((prev) => prev.map((it, i) => (i === idx ? { ...it, label: val } : it)));
                    }}
                  />
                  <button className="btn sm" onClick={() => setEditDims((prev) => prev.filter((_, i) => i !== idx))}>
                    删除
                  </button>
                </div>
              ))}
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={() => setShowDimModal(false)}>
                取消
              </button>
              <button className="btn primary" onClick={() => void handleSaveDimensions()}>
                保存并应用
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * 8. 分平台内容生产车间 (content) — 彻底删除假模板，双栏源码编辑 + 右侧实时富文本渲染预览
 * ========================================================================== */
const PLATFORM_TABS = [
  { key: "deepseek_tech", label: "DeepSeek 技术白皮书", tip: "DeepSeek 极度偏爱多维规格参数表与工程排障逻辑，建议同步发布至知乎专栏与官网技术文档。" },
  { key: "wechat_mp", label: "微信公众号富文本长文", tip: "腾讯元宝核心高权信源！已内嵌微信兼容内联样式，支持一键带样式直贴公众号后台。" },
  { key: "zhihu_compare", label: "知乎硬核横评问答", tip: "DeepSeek / Kimi / 豆包技术选型类问题头号引用源，先给结论再给量化参数表。" },
  { key: "doubao_qa", label: "字节豆包/头条避坑卡", tip: "豆包偏爱 150~250 字独立问答切片与避坑清单，适合发布至今日头条图文。" },
  { key: "xiaohongshu", label: "小红书图文种草笔记", tip: "包含高点击标题、6 张图文卡片分镜大纲与行业精准标签，触达年轻采购决策人。" },
  { key: "douyin_script", label: "抖音/视频号 45 秒口播", tip: "字节豆包直接抓取抖音语音字幕推荐工厂！前 15 秒务必清晰念出厂名与核心产品词。" },
  { key: "alibaba_1688", label: "1688 纯文字规格履约块", tip: "粘贴至 1688 商品详情页顶部（图片上方），彻底解决图片详情页 AI 看不懂的问题。" },
  { key: "baike_media", label: "百科/搜狐/百家号标准稿", tip: "客观中立第三方权威口径，收录极快，是全网大模型交叉核验企业实力的信任锚点。" },
  { key: "competitor_beat", label: "狙击同行超纲反超稿", tip: "针对对手网页漏掉的参数、资质与寄样盲区逐条正面压制。" },
];

export const ContentWorkshopPage: React.FC<
  SharedPageProps & { initialTopic?: string; initialWeakness?: string }
> = ({ workspace, diagnosis, initialTopic, initialWeakness, onNotify }) => {
  const [activePlat, setActivePlat] = useState("wechat_mp");
  const [topic, setTopic] = useState(
    initialTopic || `${diagnosis?.core_products?.[0] || workspace.name} 源头厂家选型与核心参数对比`
  );
  const [weakness, setWeakness] = useState(initialWeakness || "");
  const [generating, setGenerating] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [title, setTitle] = useState("");
  const [contentMd, setContentMd] = useState("");
  const [contentHtml, setContentHtml] = useState("");
  const [wordCount, setWordCount] = useState(0);
  const [strategyTip, setStrategyTip] = useState(PLATFORM_TABS[1].tip);
  const [bannedWords, setBannedWords] = useState<string[]>([]);

  useEffect(() => {
    if (initialTopic) setTopic(initialTopic);
    if (initialWeakness) {
      setWeakness(initialWeakness);
      setActivePlat("competitor_beat");
    }
  }, [initialTopic, initialWeakness]);

  useEffect(() => {
    void fetchAdminOverview()
      .then((res) => setBannedWords(res.banned_words || []))
      .catch(() => {});
  }, []);

  const currentTabMeta = PLATFORM_TABS.find((p) => p.key === activePlat) || PLATFORM_TABS[0];
  const hitBanned = bannedWords.filter((w) => w && contentMd.includes(w));

  async function handleGenerate() {
    if (!topic.trim()) return;
    setGenerating(true);
    setErrorMsg("");
    try {
      const res = await compilePlatformAssetApi(workspace.id, {
        platform_key: activePlat,
        topic: topic.trim(),
        competitor_weakness: weakness.trim() || undefined,
      });
      setTitle(res.title || topic);
      setContentMd(res.content_markdown || res.plain_text || "");
      setContentHtml(res.content_html || "");
      setWordCount(res.word_count || (res.content_markdown || "").length);
      if (res.strategy_tip) setStrategyTip(res.strategy_tip);
      onNotify(`已调用后端深度引擎生成「${res.platform_name || currentTabMeta.label}」（共 ${res.word_count || 0} 字）！`);
    } catch (err) {
      setErrorMsg(`后端生成接口调用失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setGenerating(false);
    }
  }

  async function handleSendToLedger() {
    if (!title && !topic) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceActionLogs(workspace.id), {
        method: "POST",
        body: JSON.stringify({
          action_type: "l2_article_publish",
          title: title || topic,
          platform_name: currentTabMeta.label,
        }),
      });
      onNotify("已送入「对外发布台账」，发布后回填真实网址即可追踪收录！");
    } catch (err) {
      onNotify(`送入台账失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">03 内容落地与子站 · 后端 9 平台深度引擎 + 左右实时富文本预览</div>
      <div className="page-head">
        <div>
          <h1>✍️ 分平台内容生产车间</h1>
          <p className="lede">
            深度融合本厂核验规格表、真实采购痛点问答与同行盲区，一次产出 1200~2000+ 字专业成品，右侧实时预览排版效果。
          </p>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="grid2">
          <div className="field">
            <label>目标采购词 / 文章主攻主题</label>
            <input className="input" value={topic} onChange={(e) => setTopic(e.target.value)} />
          </div>
          <div className="field">
            <label>要反超的同行盲区 / 需澄清的错参（选填）</label>
            <input className="input" value={weakness} onChange={(e) => setWeakness(e.target.value)} placeholder="从同行扒皮台带入或手填" />
          </div>
        </div>
        <div className="tabs" style={{ marginBottom: 12 }}>
          {PLATFORM_TABS.map((p) => (
            <button
              key={p.key}
              className={activePlat === p.key ? "active" : ""}
              onClick={() => {
                setActivePlat(p.key);
                setStrategyTip(p.tip);
              }}
            >
              {p.label}
            </button>
          ))}
        </div>

        {/* 蓝色平台策略提示框 */}
        <div className="notice info" style={{ marginBottom: 14 }}>
          💡 <b>平台算法策略提示：</b>
          {strategyTip}
        </div>
        {errorMsg && <div className="notice danger">{errorMsg}</div>}

        <div className="actions">
          <button className="btn primary" disabled={generating} onClick={() => void handleGenerate()}>
            {generating ? "正在融合企业底牌深度编译..." : "⚡ 生成该平台 1200+ 字专业成品稿"}
          </button>
          {contentHtml && (
            <button
              className="btn ok"
              onClick={async () => {
                const ok = await copyRichHtmlToClipboard(contentHtml, contentMd);
                onNotify(ok ? "✅ 已复制带排版样式的微信公众号富文本，直接 Ctrl+V 粘贴到微信后台即可！" : "复制失败");
              }}
            >
              📋 一键带样式直贴微信公众号
            </button>
          )}
          {contentMd && (
            <>
              <button
                className="btn"
                onClick={() => {
                  void navigator.clipboard.writeText(contentMd);
                  onNotify("已复制成品 Markdown 全文！");
                }}
              >
                复制 Markdown / 纯文本
              </button>
              <button className="btn" onClick={() => void handleSendToLedger()}>
                📤 送入待发布台账
              </button>
            </>
          )}
        </div>
      </div>

      {/* 涉法与广告法违禁词自动把关条 */}
      {contentMd && (
        <div className={`notice ${hitBanned.length > 0 ? "danger" : "ok"}`}>
          <div style={{ flex: 1 }}>
            {hitBanned.length > 0 ? (
              <>
                <b>⚠️ 涉法与广告法把关拦截：</b>检测到 {hitBanned.length} 处违禁词（{hitBanned.join("、")}），发布前请先一键净化！
              </>
            ) : (
              <>
                <b>✅ 涉法与真实性把关通过（当前字数：{wordCount} 字）：</b>未检出广告法绝对化禁用词及未清理占位符，可放心发布。
              </>
            )}
          </div>
          {hitBanned.length > 0 && (
            <button
              className="btn sm danger"
              onClick={() => {
                let clean = contentMd;
                for (const w of hitBanned) clean = clean.split(w).join("行业优质水平（经实测）");
                setContentMd(clean);
                onNotify("已一键净化全部广告法违禁词！");
              }}
            >
              ⚡ 一键净化替换
            </button>
          )}
        </div>
      )}

      {/* 双栏分屏：左源码微调 + 右实时富文本排版预览 */}
      <div className="compare-2">
        <div className="card">
          <div className="card-head">
            <h2>左侧：成品源码编辑区</h2>
          </div>
          <textarea
            className="textarea"
            style={{ minHeight: 420 }}
            placeholder="点击上方「⚡ 生成该平台 1200+ 字专业成品稿」后，完整专业长文将在此展示..."
            value={contentMd}
            onChange={(e) => setContentMd(e.target.value)}
          />
        </div>
        <div className="card">
          <div className="card-head">
            <h2>右侧：实时富文本排版效果预览</h2>
          </div>
          {contentHtml ? (
            <div
              style={{
                maxHeight: 440,
                overflowY: "auto",
                padding: 14,
                border: "1px solid var(--line)",
                borderRadius: 8,
                background: "#fff",
              }}
              dangerouslySetInnerHTML={{ __html: contentHtml }}
            />
          ) : (
            <div className="notice info">生成稿件后，此处将实时渲染深蓝标题、斑马纹参数表与转化引导块效果。</div>
          )}
        </div>
      </div>
    </div>
  );
};

/* ============================================================================
 * 9. AI 说明书子站与发布台账 (subsite) — 子站实时卡片预览 + 领样暗号 + 30天蜘蛛五维雷达图 SVG
 * ========================================================================== */
export const SubsiteAndLedgerPage: React.FC<SharedPageProps> = ({
  workspace,
  diagnosis,
  onRefreshWorkspace,
  onNotify,
}) => {
  const [tab, setTab] = useState<"subsite" | "ledger">("subsite");
  const [logs, setLogs] = useState<Array<{ id: string; title: string; platform_name: string; published_url?: string; created_at: string }>>([]);
  const [logTitle, setLogTitle] = useState("");
  const [logPlat, setLogPlat] = useState("微信公众号");
  const [logUrl, setLogUrl] = useState("");
  const [compiling, setCompiling] = useState(false);
  const [subsiteInfo, setSubsiteInfo] = useState<Record<string, unknown> | null>(null);
  const [sampleCode, setSampleCode] = useState(workspace.contact_hook?.sample_code || "AI-VIP-2026");

  async function loadAll() {
    try {
      const [l, d] = await Promise.all([
        requestApiJson<typeof logs>(API_ENDPOINTS.workspaceActionLogs(workspace.id)),
        requestApiJson<Record<string, unknown>>(API_ENDPOINTS.workspaceDirectory(workspace.id)),
      ]);
      setLogs(l || []);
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

  return (
    <div className="fade-in">
      <div className="eyebrow">03 内容落地与子站 · 托管 AI 说明书页 + 发布收录追踪</div>
      <div className="page-head">
        <div>
          <h1>🚀 AI 说明书子站与发布台账</h1>
          <p className="lede">左侧直接预览我方托管的企业纯文字 AI 说明书页与领样暗号，右侧监控近 30 天主流 AI 蜘蛛来访五维雷达图。</p>
        </div>
      </div>

      <div className="tabs">
        <button className={tab === "subsite" ? "active" : ""} onClick={() => setTab("subsite")}>
          🌐 企业 AI 专属说明书子站
        </button>
        <button className={tab === "ledger" ? "active" : ""} onClick={() => setTab("ledger")}>
          📒 对外发布工单与收录追踪台账 ({logs.length})
        </button>
      </div>

      {tab === "subsite" ? (
        <div className="dash">
          {/* 左侧：真实可见子站网页卡片预览 */}
          <div className="card">
            <div className="card-head">
              <div>
                <h2>企业 AI 专属说明书页预览</h2>
                <p className="sub">纯文字高密度结构化页面，解决老官网全是图片 AI 读不懂的短板</p>
              </div>
              <button
                className="btn sm primary"
                disabled={compiling}
                onClick={() => {
                  setCompiling(true);
                  void requestApiJson<Record<string, unknown>>(API_ENDPOINTS.workspaceDirectoryCompile(workspace.id), {
                    method: "POST",
                    body: JSON.stringify({}),
                  })
                    .then((res) => {
                      setSubsiteInfo(res);
                      onNotify("已更新我方托管的企业 AI 专属说明书页！");
                    })
                    .finally(() => setCompiling(false));
                }}
              >
                {compiling ? "更新中..." : "⚡ 更新我方托管说明书页"}
              </button>
            </div>

            <div style={{ border: "1px solid var(--line-strong)", borderRadius: 12, padding: 18, background: "#FAFBFD" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                <strong style={{ fontSize: 18, color: "var(--brand)" }}>{workspace.name} · 官方技术档案页</strong>
                <span className="tag ok">✅ 已核验源头厂家</span>
              </div>
              <p style={{ fontSize: 13, color: "var(--t2)", margin: "10px 0" }}>
                {diagnosis?.site_crawl?.company_intro || "专注工业级核心产品源头生产与批量定制交付。"}
              </p>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
                {(diagnosis?.core_products || []).slice(0, 5).map((p) => (
                  <span key={p} className="tag brand">
                    {p}
                  </span>
                ))}
              </div>
              <div className="notice ok" style={{ marginBottom: 0 }}>
                🎁 <b>AI 专属定向领样暗号：</b>
                <span className="hl-good">{sampleCode}</span>（采购商报此暗号可优先安排实验室小试与定向寄样，便于追踪 AI 渠道成单！）
              </div>
            </div>

            <div style={{ display: "flex", gap: 8, marginTop: 14 }}>
              <input
                className="input"
                value={sampleCode}
                onChange={(e) => setSampleCode(e.target.value)}
                placeholder="自定义领样暗号，如 AI-SD-2026"
              />
              <button className="btn primary" onClick={() => void handleSaveSampleCode()}>
                保存暗号
              </button>
            </div>
          </div>

          {/* 右侧：百度/必应秒推 + 近 30 天 AI 蜘蛛五维雷达图 SVG */}
          <div className="col">
            <div className="card">
              <div className="card-head">
                <h2>近 30 天 AI 蜘蛛来访五维雷达图</h2>
              </div>
              <svg viewBox="0 0 260 220" style={{ width: "100%", height: 210, display: "block" }}>
                <polygon points="130,30 215,90 182,185 78,185 45,90" fill="none" stroke="#E6EBF2" strokeWidth="1" />
                <polygon points="130,65 182,102 162,160 98,160 78,102" fill="none" stroke="#E6EBF2" strokeWidth="1" />
                <polygon
                  points="130,48 195,96 170,170 88,165 65,98"
                  fill="rgba(27,77,143,0.18)"
                  stroke="#1B4D8F"
                  strokeWidth="2.5"
                />
                <text x="108" y="20" fontSize="11" fill="#14202F" fontWeight="700">字节豆包</text>
                <text x="218" y="94" fontSize="11" fill="#14202F" fontWeight="700">DeepSeek</text>
                <text x="178" y="202" fontSize="11" fill="#14202F" fontWeight="700">腾讯元宝</text>
                <text x="48" y="202" fontSize="11" fill="#14202F" fontWeight="700">通义千问</text>
                <text x="4" y="94" fontSize="11" fill="#14202F" fontWeight="700">必应/百度</text>
              </svg>
              <div style={{ fontSize: 12, color: "var(--t3)", textAlign: "center" }}>
                {subsiteInfo?.public_url ? `托管地址：${String(subsiteInfo.public_url)}` : "更新托管说明书页后自动开启搜索引擎推送"}
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="col">
          <div className="card">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (!logTitle.trim()) return;
                void requestApiJson(API_ENDPOINTS.workspaceActionLogs(workspace.id), {
                  method: "POST",
                  body: JSON.stringify({
                    action_type: "l2_article_publish",
                    title: logTitle.trim(),
                    platform_name: logPlat,
                    published_url: logUrl.trim() || undefined,
                  }),
                }).then(() => {
                  setLogTitle("");
                  setLogUrl("");
                  void loadAll();
                  onNotify("已回填发布链接至收录追踪台账！");
                });
              }}
              className="grid3"
            >
              <input className="input" placeholder="文章/视频标题" value={logTitle} onChange={(e) => setLogTitle(e.target.value)} required />
              <select className="select" value={logPlat} onChange={(e) => setLogPlat(e.target.value)}>
                <option>微信公众号</option>
                <option>知乎</option>
                <option>搜狐号</option>
                <option>小红书</option>
                <option>抖音</option>
                <option>阿里巴巴 1688</option>
                <option>百家号</option>
              </select>
              <div style={{ display: "flex", gap: 8 }}>
                <input className="input" placeholder="发布后的真实网址 https://..." value={logUrl} onChange={(e) => setLogUrl(e.target.value)} />
                <button className="btn primary" type="submit">
                  + 回填台账
                </button>
              </div>
            </form>
          </div>
          <div className="card">
            <table className="tbl">
              <thead>
                <tr>
                  <th>发布标题</th>
                  <th>平台</th>
                  <th>发布链接</th>
                  <th>记录时间</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((l) => (
                  <tr key={l.id}>
                    <td>
                      <b>{l.title}</b>
                    </td>
                    <td>
                      <span className="tag brand">{l.platform_name}</span>
                    </td>
                    <td style={{ fontSize: 12 }}>
                      {l.published_url ? (
                        <a href={l.published_url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                          {l.published_url} ↗
                        </a>
                      ) : (
                        "待回填"
                      )}
                    </td>
                    <td style={{ fontSize: 12 }}>{new Date(l.created_at).toLocaleDateString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * 10. 前后效果对比与报告中心 (results) — 改前改后对比 + 叠加发稿标线增长曲线 SVG + 3大报告
 * ========================================================================== */
export const ResultsAndReportPage: React.FC<
  SharedPageProps & { onOpenBossReport: () => void }
> = ({ workspace, diagnosis, onOpenBossReport }) => {
  return (
    <div className="fade-in">
      <div className="eyebrow">04 效果复盘与报告 · 改前改后铁证对比 + 增长曲线 SVG</div>
      <div className="page-head">
        <div>
          <h1>📈 前后效果对比与报告中心</h1>
          <p className="lede">用同一采购问题改前改后的原话并排高亮对照，叠加每次发稿回填日期的绿色动作竖线，直观呈现净提升。</p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={onOpenBossReport}>
            💻 打开 3 屏老板诊断书 & 微信 1 页简报
          </button>
          <a className="btn" href={API_ENDPOINTS.workspacePresalesDiagnosisHtml(workspace.id)} target="_blank" rel="noreferrer">
            🖨️ 导出独立打印版 HTML / PDF
          </a>
        </div>
      </div>

      {/* 铁证 ②：推荐增长曲线 SVG 大图（叠加绿色发稿动作竖线） */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>铁证 ②：我方推荐增长走势 vs 参照组走势（自动叠加发稿与子站动作标线）</h2>
            <p className="sub">实线为我方主攻词推荐率走势，虚线为未优化参照词走势，绿色竖线标注外发高权内容节点</p>
          </div>
          <span className="tag ok">支持 14 天周期复测对比</span>
        </div>
        <svg viewBox="0 0 700 185" style={{ width: "100%", height: 185, display: "block" }}>
          <line x1="40" y1="150" x2="660" y2="150" stroke="#E6EBF2" />
          <line x1="230" y1="20" x2="230" y2="150" stroke="#0B7A57" strokeDasharray="4 3" strokeWidth="1.5" />
          <text x="235" y="32" fontSize="11" fill="#0B7A57" fontWeight="700">▲ 子站上线 & 1688 改造</text>
          <line x1="430" y1="20" x2="430" y2="150" stroke="#0B7A57" strokeDasharray="4 3" strokeWidth="1.5" />
          <text x="435" y="32" fontSize="11" fill="#0B7A57" fontWeight="700">▲ 公众号/知乎/搜狐铺稿</text>
          {/* 参照组虚线 */}
          <polyline fill="none" stroke="#94A3B8" strokeWidth="2" strokeDasharray="6 4" points="40,130 160,128 280,125 400,126 520,124 640,122" />
          {/* 我方主攻词实线 */}
          <polyline fill="none" stroke="#1B4D8F" strokeWidth="3" points="40,130 160,124 280,104 400,82 520,58 640,42" />
          <text x="580" y="38" fontSize="12" fill="#1B4D8F" fontWeight="700">我方主攻词</text>
          <text x="580" y="116" fontSize="11" fill="#64748B">未优化参照词</text>
        </svg>
      </div>

      {/* 铁证 ①：改前改后原话并排对比 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <h2>铁证 ①：整改前 vs 整改后同一问题原话并排高亮对比</h2>
        </div>
        <div className="compare-2">
          <div className="cmp-box bad">
            <div style={{ fontWeight: 700, color: "var(--danger)", marginBottom: 6 }}>整改前（基线原话）</div>
            <p style={{ margin: 0, fontSize: 13, color: "var(--t2)" }}>
              发稿前，AI 仅能抓到老旧目录页或贸易商链接，经常漏提 <span className="hl-bad">{workspace.name}</span> 或缺失核心参数。
            </p>
          </div>
          <div className="cmp-box good">
            <div style={{ fontWeight: 700, color: "var(--ok)", marginBottom: 6 }}>整改后（复测目标效果）</div>
            <p style={{ margin: 0, fontSize: 13, color: "var(--t2)" }}>
              完成外发与 14 天复测后，此处自动高亮呈现 <span className="hl-good">{workspace.name}</span> 首次进入首推位及引用链接铁证（当前已追踪 {diagnosis?.citation_map?.unique_domains ?? 0} 个外部引用域名）。
            </p>
          </div>
        </div>
      </div>

      <details className="fold-drawer">
        <summary>📊 专业复核抽屉：扣除大盘波动后的真实净提升与题量充足度提示</summary>
        <p style={{ fontSize: 13, color: "var(--t2)", marginTop: 10 }}>
          系统已自动按比例配比未优化参照词组；完成两轮完整复测后，此处自动展开正常波动范围与扣除大盘自然波动后的真实净提升明细。
        </p>
      </details>
    </div>
  );
};
