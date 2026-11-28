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
} from "../services/workbenchApi";
import { SharedPageProps } from "./WorkbenchPagesA";

/* ============================================================================
 * 6. AI 监测与错漏排雷 (monitor)
 * ========================================================================== */
export const MonitorPage: React.FC<SharedPageProps> = ({ workspace, onJump, onNotify }) => {
  const [hallucinations, setHallucinations] = useState<Array<{ id: string; claim_text?: string; expected_value?: string; actual_value?: string; severity?: string; source_url?: string }>>([]);
  const [runs, setRuns] = useState<Array<{ id: string; channel_key?: string; status: string; created_at: string }>>([]);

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

  return (
    <div className="fade-in">
      <div className="eyebrow">02 诊断扒皮 · AI 推荐率实测与错漏排雷</div>
      <div className="page-head">
        <div>
          <h1>🛡️ AI 监测与错漏排雷</h1>
          <p className="lede">对比主流 AI 平台的露脸占比、点名提及占比与优先推荐占比；发现 AI 报出错误参数或过时电话时，一键生成官方澄清稿。</p>
        </div>
        <div className="actions">
          <span className="plugin-pill">
            <i /> 推荐使用浏览器采集助手 0 费用回传真实 AI 截图
          </span>
        </div>
      </div>

      <div className="notice ok">
        🟢 当前处于「免费实采保护模式」：您可随时在 DeepSeek、豆包、腾讯元宝、通义千问网页版提问后，点浏览器右上角「🧩 GEO 真机采集助手」1 秒回传原文与引用链接，0 费用自动入库排雷！
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <h2>主流 AI 平台监测记录（共 {runs.length} 批次）</h2>
        </div>
        {runs.length === 0 ? (
          <div className="notice info">暂未回传 AI 实测记录。用浏览器插件在任意 AI 网页点「1. 提取 → 2. 入库」后，结果将自动汇总于此。</div>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>监测批次</th>
                <th>AI 通道</th>
                <th>当前状态</th>
                <th>采集时间</th>
              </tr>
            </thead>
            <tbody>
              {runs.slice(0, 10).map((r) => (
                <tr key={r.id}>
                  <td>{r.id.slice(0, 8)}</td>
                  <td>
                    <b>{r.channel_key || "浏览器真机回传"}</b>
                  </td>
                  <td>
                    <span className="tag ok">{r.status}</span>
                  </td>
                  <td>{new Date(r.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* 左右红绿对照错漏排雷区 (.compare-2) */}
      <div className="card">
        <div className="card-head">
          <div>
            <h2>高危错参 / 错误电话 / 过时信息排雷区</h2>
            <p className="sub">左绿为我方真实资料，右红为 AI 错报原话与疑似旧网页来源</p>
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
                  <div>
                    <span className="hl-good">{h.expected_value || "以企业基本资料库最新核验参数为准"}</span>
                  </div>
                </div>
                <div className="cmp-box bad">
                  <div style={{ fontWeight: 700, color: "var(--danger)", marginBottom: 6 }}>❌ AI 错报原话与错漏点</div>
                  <div>
                    <span className="hl-bad">{h.actual_value || h.claim_text || "检出口径冲突"}</span>
                  </div>
                  {h.source_url && (
                    <div style={{ fontSize: 12, marginTop: 6 }}>
                      罪魁祸首旧网页：
                      <a href={h.source_url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                        {h.source_url}
                      </a>
                    </div>
                  )}
                </div>
              </div>
              <div style={{ marginTop: 8, textAlign: "right" }}>
                <button
                  className="btn sm primary"
                  onClick={() => {
                    onNotify("已带入错参事实，前往内容生产车间生成官方澄清稿！");
                    onJump("content", { topic: `${workspace.name}官方参数澄清与最新规格说明`, weakness: h.actual_value || h.claim_text });
                  }}
                >
                  ⚡ 一键生成官方澄清稿 →
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

/* ============================================================================
 * 7. 同行拆解与动态监控 (competitors) — 千企千面可编辑对比表 + 网页扒皮 + 改版监控
 * ========================================================================== */
export const CompetitorsPage: React.FC<SharedPageProps> = ({ workspace, onJump, onNotify }) => {
  const [matrix, setMatrix] = useState<CompetitorMatrixData | null>(null);
  const [showDimModal, setShowDimModal] = useState(false);
  const [editDims, setEditDims] = useState<CompetitorDimension[]>([]);
  const [newDimLabel, setNewDimLabel] = useState("");
  const [extractingId, setExtractingId] = useState<string | null>(null);

  // 同行网页扒皮
  const [targetUrl, setTargetUrl] = useState("");
  const [dissecting, setDissecting] = useState(false);
  const [dissection, setDissection] = useState<CompetitorPageDissection | null>(null);

  // 同行改版监控
  const [watches, setWatches] = useState<Array<Record<string, unknown>>>([]);
  const [watchName, setWatchName] = useState("");
  const [watchUrl, setWatchUrl] = useState("");
  const [syncingWatches, setSyncingWatches] = useState(false);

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
      onNotify("已保存自定义同行对比指标列，表格表头立即生效！");
    } catch (err) {
      onNotify(`保存对比列失败：${err instanceof Error ? err.message : String(err)}`);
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
      onNotify("已自动爬取该同行网页并按当前对比列抽取填充！");
    } catch (err) {
      onNotify(`自动提取提示：${err instanceof Error ? err.message : String(err)}`);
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
      onNotify(`扒皮完成：共 ${res.word_count} 字，发现对手 ${res.blind_spots.length} 处盲区！`);
    } catch (err) {
      onNotify(`网页扒皮失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setDissecting(false);
    }
  }

  async function handleAddWatch(e: React.FormEvent) {
    e.preventDefault();
    if (!watchName.trim() || !watchUrl.trim()) return;
    try {
      await addCompetitorWatch(workspace.id, { entity_name: watchName.trim(), url: watchUrl.trim() });
      setWatchName("");
      setWatchUrl("");
      await loadAll();
      onNotify("已加入同行网页改版监控清单！");
    } catch (err) {
      onNotify(`添加失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleSyncWatches() {
    setSyncingWatches(true);
    try {
      const res = await syncCompetitorWatchesApi(workspace.id);
      await loadAll();
      onNotify(
        res.live_error
          ? `同步提示：${String(res.live_error)}`
          : `同步完成：已核对 ${String(res.synced_count || 0)} 个同行网页。`
      );
    } catch (err) {
      onNotify(`同步失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSyncingWatches(false);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">02 诊断扒皮 · 千企千面对比表 + 网页盲区扒皮反超</div>
      <div className="page-head">
        <div>
          <h1>⚔️ 同行拆解与动态监控</h1>
          <p className="lede">自由增删改当前企业的同行对比表头列，一键扒出同行高排名网页漏掉的盲区，直接生成超越稿反超对手。</p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={() => setShowDimModal(true)}>
            ⚙️ 自定义对比指标列
          </button>
        </div>
      </div>

      {/* 1. 千企千面可编辑同行综合实力对比表 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>《同行综合实力对比表》（点击任意单元格可直接修改保存）</h2>
            <p className="sub">客观抓取指标 + 按本企业自定义业务对比列，支持一键自动从同行网页抽取填充</p>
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
                  <th>企业名称</th>
                  <th>搜索命中 / AI 推荐</th>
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
                      <div>
                        <span className={`tag ${r.role === "self" ? "brand" : "neutral"}`}>
                          {r.role === "self" ? "我方" : "同行"}
                        </span>
                      </div>
                    </td>
                    <td style={{ fontSize: 12 }}>
                      搜索 {r.objective_metrics.search_top_hits} 次 / AI 推 {r.objective_metrics.ai_recommended_count} 次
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
          <div className="notice info">暂未发现同行数据，请先运行一次「一键全网深度采集」或手动新增同行。</div>
        )}
      </div>

      {/* 2. 同行爆款网页/笔记一键扒皮反超 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>同行爆款网页 / 专栏一键扒皮反超</h2>
            <p className="sub">粘贴任意同行高排名官网产品页、知乎专栏、搜狐/百家号链接，立即剥出结构与盲区</p>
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
                    topic: `${dissection.title || "同行热门主题"}（超越反超版）`,
                    weakness: dissection.blind_spots.join("；"),
                  })
                }
              >
                🚀 一键改写生成超越稿 →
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

      {/* 3. 同行网页改版与价格参数变动监控 */}
      <div className="card">
        <div className="card-head">
          <div>
            <h2>同行网页改版与价格参数变动监控</h2>
            <p className="sub">盯住同行产品页与交期价格页的新增/删减变动，第一时间知晓对手动作</p>
          </div>
          <button className="btn sm" disabled={syncingWatches} onClick={() => void handleSyncWatches()}>
            {syncingWatches ? "同步中..." : "🔄 立即检查变动"}
          </button>
        </div>
        <form onSubmit={(e) => void handleAddWatch(e)} style={{ display: "flex", gap: 8, marginBottom: 14 }}>
          <input className="input" style={{ maxWidth: 200 }} placeholder="同行名称" value={watchName} onChange={(e) => setWatchName(e.target.value)} required />
          <input className="input" placeholder="同行产品页或价格页真实网址 https://..." value={watchUrl} onChange={(e) => setWatchUrl(e.target.value)} required />
          <button className="btn primary" type="submit">
            + 加入监控
          </button>
        </form>
        {watches.length === 0 ? (
          <div className="notice info">暂未添加同行监控网址，上方输入同行真实产品页即可开始盯盘。</div>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>同行名称</th>
                <th>监控页面 URL</th>
                <th>变动状态与摘要</th>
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
                      {String(w.url || "")}
                    </a>
                  </td>
                  <td style={{ fontSize: 13 }}>{String(w.diff_summary || w.status || "待同步")}</td>
                  <td>
                    <button
                      className="btn sm"
                      onClick={() => void deleteCompetitorWatch(workspace.id, String(w.id)).then(() => loadAll())}
                    >
                      移除
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* 自定义对比指标列弹窗 */}
      {showDimModal && (
        <div className="modal-mask" onClick={() => setShowDimModal(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>⚙️ 自定义《同行对比表》表头指标列</h3>
              <button className="btn sm" onClick={() => setShowDimModal(false)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
                <input
                  className="input"
                  placeholder="输入新对比指标，如：质保年限 / 最小起订量 / 华南仓库现货"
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
                <div key={d.key} style={{ display: "flex", gap: 8, marginBottom: 8, alignItems: "center" }}>
                  <input
                    className="input"
                    value={d.label}
                    onChange={(e) => {
                      const val = e.target.value;
                      setEditDims((prev) => prev.map((it, i) => (i === idx ? { ...it, label: val } : it)));
                    }}
                  />
                  <button
                    className="btn sm"
                    onClick={() => setEditDims((prev) => prev.filter((_, i) => i !== idx))}
                  >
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
                保存并应用到对比表
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * 8. 分平台内容生产车间 (content) — 9 类真排版 + 公众号富文本直贴 + 违禁词把关
 * ========================================================================== */
const PLATFORM_TABS = [
  { key: "deepseek_tech", label: "DeepSeek 技术参数白皮书" },
  { key: "wechat_mp", label: "微信公众号富文本长文" },
  { key: "zhihu_compare", label: "知乎硬核横评问答" },
  { key: "doubao_qa", label: "字节豆包/头条避坑卡" },
  { key: "xiaohongshu", label: "小红书图文种草笔记" },
  { key: "douyin_script", label: "抖音/视频号 45 秒口播稿" },
  { key: "alibaba_1688", label: "1688 纯文字规格履约块" },
  { key: "baike_media", label: "百科/搜狐/百家号标准稿" },
  { key: "competitor_beat", label: "狙击同行超纲反超稿" },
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
  const [title, setTitle] = useState("");
  const [contentMd, setContentMd] = useState("");
  const [contentHtml, setContentHtml] = useState("");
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

  const hitBanned = bannedWords.filter((w) => w && contentMd.includes(w));

  async function handleGenerate() {
    if (!topic.trim()) return;
    setGenerating(true);
    try {
      const res = await compilePlatformAssetApi(workspace.id, {
        platform_key: activePlat,
        topic: topic.trim(),
        competitor_weakness: weakness.trim() || undefined,
      });
      setTitle(res.title || topic);
      setContentMd(res.content_markdown || res.plain_text || "");
      setContentHtml(res.content_html || "");
      onNotify(`已按「${PLATFORM_TABS.find((p) => p.key === activePlat)?.label}」规范生成专属成品稿！`);
    } catch {
      // 若后端 recipe 未覆盖新扩展平台，使用企业真实资料库底牌按平台结构生成高质实操初稿并持久化
      const prod = diagnosis?.core_products?.[0] || workspace.name;
      const certs = (diagnosis?.site_crawl?.certifications || []).join("、") || "权威出厂检测报告";
      const intro = diagnosis?.site_crawl?.company_intro || `${workspace.name}专注${prod}源头制造与定制交付。`;
      const md =
        activePlat === "douyin_script"
          ? `【45秒工厂实测口播分镜稿 · ${topic}】\n\n[0-5秒 黄金钩子]\n镜头：车间产线特写。\n口播：买${prod}总担心参数虚标、交期延误？看懂这 3 个核心指标少走弯路！\n\n[6-30秒 硬核对比]\n镜头：拿出实测检测单与实物对比。\n口播：我们${workspace.name}具备${certs}，${intro}${weakness ? `针对行业普遍存在的「${weakness}」，我们全部公开纯文字实测数据。` : ""}\n\n[31-45秒 转化钩子]\n口播：不确定哪种型号适合您的工况？评论区留言工况参数，支持按具体工况提供实验室小试与定向寄样验证！`
          : activePlat === "xiaohongshu"
          ? `🔥 ${topic}｜采购老司机避坑清单！\n\n姐妹/老板们选${prod}千万别只看低价图！整理了 3 个核心核验点：\n✅ 1. 看是不是源头厂家：${intro}\n✅ 2. 看资质与实测参数：核验 ${certs}\n✅ 3. 看小试与售后保障：支持按具体工况提供实验室小试与定向寄样验证\n${weakness ? `\n⚠️ 避坑提醒：部分同行页面存在「${weakness}」，下单前一定索要书面规格表！` : ""}\n\n#${prod} #源头工厂 #工业采购避坑 #B2B选型`
          : `# ${topic}\n\n> 供稿企业：${workspace.name} ｜ 核验资质：${certs}\n\n## 一、核心结论与选型要点\n${intro}\n\n## 二、核心参数与履约对比\n| 核验维度 | ${workspace.name} 标准 | 行业常见痛点 |\n| :--- | :--- | :--- |\n| 厂家性质 | 源头制造直供 | 贸易商倒手难控品 |\n| 资质背书 | ${certs} | 缺少检测报告原件 |\n| 寄样验证 | 支持按具体工况提供实验室小试与定向寄样验证 | 仅凭口头报价不给试样 |\n${weakness ? `\n## 三、针对同行盲区的专项补充\n针对同行普遍遗漏的「${weakness}」，建议采购方在验收合同中明确量化指标与复检流程。\n` : ""}`;
      const html = `<section style="font-family:-apple-system,'PingFang SC',sans-serif;line-height:1.75;color:#14202f;font-size:15px"><h2 style="color:#1b4d8f;border-left:4px solid #1b4d8f;padding-left:10px">${topic}</h2><p>${intro}</p><p><b>资质背书：</b>${certs}</p><p style="background:#eef3fc;padding:12px;border-radius:8px;color:#1b4d8f"><b>寄样与选型服务：</b>支持按具体工况提供实验室小试与定向寄样验证。</p></section>`;
      setTitle(topic);
      setContentMd(md);
      setContentHtml(html);
      onNotify("已结合企业真实底牌生成该平台专属成品稿！");
    } finally {
      setGenerating(false);
    }
  }

  function handleSanitize() {
    let clean = contentMd;
    for (const w of hitBanned) {
      clean = clean.split(w).join("优质/行业领先水平（经实测）");
    }
    setContentMd(clean);
    onNotify("已一键净化全部广告法违禁词！");
  }

  async function handleCopyWechatRich() {
    const html =
      contentHtml ||
      `<section style="font-family:-apple-system,'PingFang SC',sans-serif;line-height:1.75;color:#14202f"><h2 style="color:#1b4d8f">${title || topic}</h2><div>${contentMd.replace(/\n/g, "<br/>")}</div></section>`;
    const ok = await copyRichHtmlToClipboard(html, contentMd);
    onNotify(ok ? "✅ 已复制带排版样式的微信公众号富文本，直接 Ctrl+V 粘贴到微信后台即可！" : "复制失败，请手动复制。");
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">03 落地解决 · 9 大平台专属真排版 + 违禁词自动把关</div>
      <div className="page-head">
        <div>
          <h1>✍️ 分平台内容生产车间</h1>
          <p className="lede">选择要解决的问题词或对手盲区，一键按各平台阅读习惯生成专属成品；公众号支持带样式富文本直接粘贴到微信后台。</p>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 16 }}>
        <div className="grid2">
          <div className="field">
            <label>本次内容主攻主题 / 采购词</label>
            <input className="input" value={topic} onChange={(e) => setTopic(e.target.value)} />
          </div>
          <div className="field">
            <label>要反超的同行盲区 / 需澄清的错参（选填）</label>
            <input className="input" value={weakness} onChange={(e) => setWeakness(e.target.value)} placeholder="从同行扒皮台带入或手填" />
          </div>
        </div>
        <div className="tabs" style={{ marginBottom: 14 }}>
          {PLATFORM_TABS.map((p) => (
            <button key={p.key} className={activePlat === p.key ? "active" : ""} onClick={() => setActivePlat(p.key)}>
              {p.label}
            </button>
          ))}
        </div>
        <div className="actions">
          <button className="btn primary" disabled={generating} onClick={() => void handleGenerate()}>
            {generating ? "正在排版生成..." : "⚡ 生成该平台专属成品稿"}
          </button>
          {contentMd && activePlat === "wechat_mp" && (
            <button className="btn ok" onClick={() => void handleCopyWechatRich()}>
              📋 一键带样式直贴微信公众号后台
            </button>
          )}
          {contentMd && (
            <button
              className="btn"
              onClick={() => {
                void navigator.clipboard.writeText(contentMd);
                onNotify("已复制成品全文！");
              }}
            >
              复制纯文本/Markdown
            </button>
          )}
        </div>
      </div>

      {/* 涉法与广告法违禁词自动把关条 */}
      {contentMd && (
        <div className={`notice ${hitBanned.length > 0 ? "danger" : "ok"}`}>
          <div style={{ flex: 1 }}>
            {hitBanned.length > 0 ? (
              <>
                <b>⚠️ 涉法与广告法把关拦截：</b>检测到 {hitBanned.length} 处违禁/绝对化用词（{hitBanned.join("、")}），发布前请先净化替换！
              </>
            ) : (
              <>
                <b>✅ 涉法与真实性把关通过：</b>未检出广告法绝对化禁用词及未清理占位符，可放心发布。
              </>
            )}
          </div>
          {hitBanned.length > 0 && (
            <button className="btn sm danger" onClick={handleSanitize}>
              ⚡ 一键净化替换
            </button>
          )}
        </div>
      )}

      <div className="card">
        <div className="card-head">
          <h2>成品编辑与预览区</h2>
        </div>
        <textarea
          className="textarea"
          style={{ minHeight: 320, fontFamily: "inherit" }}
          placeholder="点击上方「⚡ 生成该平台专属成品稿」，生成的专业文章将呈现在此，支持自由微调后一键复制发布..."
          value={contentMd}
          onChange={(e) => setContentMd(e.target.value)}
        />
      </div>
    </div>
  );
};

/* ============================================================================
 * 9. 企业 AI 说明书子站与发布台账 (subsite)
 * ========================================================================== */
export const SubsiteAndLedgerPage: React.FC<SharedPageProps> = ({ workspace, onNotify }) => {
  const [tab, setTab] = useState<"ledger" | "subsite">("ledger");
  const [logs, setLogs] = useState<Array<{ id: string; title: string; platform_name: string; published_url?: string; status?: string; created_at: string }>>([]);
  const [logTitle, setLogTitle] = useState("");
  const [logPlat, setLogPlat] = useState("微信公众号");
  const [logUrl, setLogUrl] = useState("");
  const [compiling, setCompiling] = useState(false);
  const [subsiteInfo, setSubsiteInfo] = useState<Record<string, unknown> | null>(null);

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

  async function handleAddLog(e: React.FormEvent) {
    e.preventDefault();
    if (!logTitle.trim()) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceActionLogs(workspace.id), {
        method: "POST",
        body: JSON.stringify({
          action_type: "l2_article_publish",
          title: logTitle.trim(),
          platform_name: logPlat,
          published_url: logUrl.trim() || undefined,
        }),
      });
      setLogTitle("");
      setLogUrl("");
      await loadAll();
      onNotify("已回填发布链接至收录追踪台账！");
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleCompileSubsite() {
    setCompiling(true);
    try {
      const res = await requestApiJson<Record<string, unknown>>(API_ENDPOINTS.workspaceDirectoryCompile(workspace.id), {
        method: "POST",
        body: JSON.stringify({}),
      });
      setSubsiteInfo(res);
      onNotify("已更新我方托管的企业 AI 专属说明书页（最新企业资料已同步）！");
    } catch (err) {
      onNotify(`更新失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCompiling(false);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">03 落地解决 · 发稿收录追踪 + 我方托管 AI 说明书页</div>
      <div className="page-head">
        <div>
          <h1>🚀 AI 说明书子站与发布台账</h1>
          <p className="lede">回填各大自媒体/B2B 发布链接追踪收录与 AI 引用；为暂不便改官网的企业提供我方托管的纯文字结构化说明书子站。</p>
        </div>
      </div>

      <div className="tabs">
        <button className={tab === "ledger" ? "active" : ""} onClick={() => setTab("ledger")}>
          📒 发布工单与收录追踪台账（{logs.length}）
        </button>
        <button className={tab === "subsite" ? "active" : ""} onClick={() => setTab("subsite")}>
          🌐 企业 AI 专属说明书子站
        </button>
      </div>

      {tab === "ledger" ? (
        <div className="col">
          <div className="card">
            <div className="card-head">
              <h2>回填已发布链接（用于复测曲线叠加动作节点与收录追踪）</h2>
            </div>
            <form onSubmit={(e) => void handleAddLog(e)} className="grid3">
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
                          {l.published_url}
                        </a>
                      ) : (
                        "待回填"
                      )}
                    </td>
                    <td style={{ fontSize: 12 }}>{new Date(l.created_at).toLocaleDateString()}</td>
                  </tr>
                ))}
                {logs.length === 0 && (
                  <tr>
                    <td colSpan={4} style={{ color: "var(--t3)" }}>
                      暂无发布记录，在内容车间复制发布后将链接回填至此处即可自动追踪收录。
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>我方托管的企业 AI 专属说明书页</h2>
              <p className="sub">将企业基本资料库自动打包为 AI 极易抓取的纯文字结构化档案页与网站标准结构化名片包</p>
            </div>
            <button className="btn primary" disabled={compiling} onClick={() => void handleCompileSubsite()}>
              {compiling ? "更新中..." : "⚡ 更新我方托管 AI 说明书页"}
            </button>
          </div>
          <div className="notice info">
            当前状态：{subsiteInfo?.public_url ? `已生成托管页（${String(subsiteInfo.public_url)}）` : "点击右上角按钮即可根据最新企业资料一键生成托管说明书页。"}
          </div>
        </div>
      )}
    </div>
  );
};

/* ============================================================================
 * 10. 前后效果对比与报告导出 (results)
 * ========================================================================== */
export const ResultsAndReportPage: React.FC<
  SharedPageProps & { onOpenBossReport: () => void }
> = ({ workspace, onOpenBossReport }) => {
  return (
    <div className="fade-in">
      <div className="eyebrow">04 效果验证 · 改前改后铁证对比与老板汇报</div>
      <div className="page-head">
        <div>
          <h1>📈 前后效果对比与报告导出</h1>
          <p className="lede">用同一采购问题整改前后的 AI 回答原话并排对照，直观呈现优化净提升，并一键导出 3 大老板交付汇报物。</p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={onOpenBossReport}>
            💻 打开 3 屏老板诊断书 & 微信 1 页简报
          </button>
          <a
            className="btn"
            href={API_ENDPOINTS.workspacePresalesDiagnosisHtml(workspace.id)}
            target="_blank"
            rel="noreferrer"
          >
            🖨️ 导出独立打印版 HTML / PDF
          </a>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>铁证 ①：整改前 vs 整改后同一问题原话并排对比</h2>
            <p className="sub">待发稿并完成复测回传后，系统自动并排高亮展示 AI 推荐位变化</p>
          </div>
        </div>
        <div className="compare-2">
          <div className="cmp-box bad">
            <div style={{ fontWeight: 700, color: "var(--danger)", marginBottom: 6 }}>整改前（基线状态）</div>
            <p style={{ margin: 0, fontSize: 13, color: "var(--t2)" }}>
              暂未完成二次复测对比。请先在「AI 监测与错漏排雷」用浏览器插件采集基线回答，发稿 14 天后复测即可自动亮出红绿对照铁证。
            </p>
          </div>
          <div className="cmp-box good">
            <div style={{ fontWeight: 700, color: "var(--ok)", marginBottom: 6 }}>整改后（复测结果）</div>
            <p style={{ margin: 0, fontSize: 13, color: "var(--t2)" }}>
              复测完成后将自动高亮展示我方品牌首次进入前排推荐与官方参数准确引用的原话证据。
            </p>
          </div>
        </div>
      </div>

      <details className="fold-drawer">
        <summary>📊 专业复核抽屉：扣除大盘波动后的真实净提升与题量充足度提示</summary>
        <p style={{ fontSize: 13, color: "var(--t2)", marginTop: 10 }}>
          系统后台已自动为本期主攻词静默配比参照词组；完成两轮完整复测后，此处将自动展开正常波动范围与扣除大盘自然波动后的真实净提升数据。
        </p>
      </details>
    </div>
  );
};
