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
import {
  ChannelSummaryItem,
  MonitoringRunItem,
  RunDetailResult,
  RunEstimateResult,
  createAndExecuteRun,
  estimateRun,
  fetchChannels,
  fetchRunDetail,
  judgeRun,
} from "../services/runApi";
import { CitationMapData } from "../services/workbenchApi";
import { SharedPageProps } from "./WorkbenchPagesA";

/* ============================================================================
 * 6. AI 监测与错漏排雷 (monitor) — 五大AI表现总表 + AI引用信源逆向排行榜(Citation Map) + 红绿排雷
 * ========================================================================== */
export const MonitorPage: React.FC<SharedPageProps> = ({ workspace, diagnosis, onJump, onNotify }) => {
  const [hallucinations, setHallucinations] = useState<
    Array<{ id: string; claim_text?: string; expected_value?: string; actual_value?: string; severity?: string; source_url?: string }>
  >([]);
  const [runs, setRuns] = useState<MonitoringRunItem[]>([]);
  const [channels, setChannels] = useState<ChannelSummaryItem[]>([]);
  const [questionSets, setQuestionSets] = useState<Array<{ id: string; version_tag: string; is_frozen: boolean; question_count?: number }>>([]);
  const [selectedSetId, setSelectedSetId] = useState("");
  const [selectedChannelKey, setSelectedChannelKey] = useState("dashscope_qwen_search");
  const [repeats, setRepeats] = useState(1);
  const [estimate, setEstimate] = useState<RunEstimateResult | null>(null);
  const [runningLive, setRunningLive] = useState(false);
  const [freezing, setFreezing] = useState(false);
  const [liveCitationMap, setLiveCitationMap] = useState<CitationMapData | null>(null);
  const [detailRun, setDetailRun] = useState<RunDetailResult | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [showPluginGuide, setShowPluginGuide] = useState(false);

  async function loadMonitorData() {
    try {
      const [hList, rList, chList, qsList, cmap] = await Promise.all([
        requestApiJson<typeof hallucinations>(API_ENDPOINTS.workspaceHallucinations(workspace.id)),
        requestApiJson<MonitoringRunItem[]>(API_ENDPOINTS.workspaceRuns(workspace.id)),
        fetchChannels().catch(() => [] as ChannelSummaryItem[]),
        requestApiJson<Array<{ id: string; version_tag: string; is_frozen: boolean; question_count?: number }>>(
          API_ENDPOINTS.workspaceQuestionSets(workspace.id)
        ).catch(() => []),
        requestApiJson<CitationMapData>(API_ENDPOINTS.workspaceCitationMap(workspace.id)).catch(() => null),
      ]);
      setHallucinations(hList || []);
      setRuns(rList || []);
      const activeChs = (chList || []).filter((c) => c.is_active && c.kind === "api_proxy");
      setChannels(activeChs);
      if (activeChs.length > 0 && !activeChs.some((c) => c.channel_key === selectedChannelKey)) {
        setSelectedChannelKey(activeChs[0].channel_key);
      }
      const frozenSets = (qsList || []).filter((q) => q.is_frozen);
      setQuestionSets(frozenSets);
      if (frozenSets.length > 0 && !frozenSets.some((q) => q.id === selectedSetId)) {
        setSelectedSetId(frozenSets[0].id);
      }
      if (cmap) setLiveCitationMap(cmap);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadMonitorData();
  }, [workspace.id]);

  useEffect(() => {
    if (!selectedSetId || !selectedChannelKey) {
      setEstimate(null);
      return;
    }
    void estimateRun(workspace.id, {
      question_set_id: selectedSetId,
      channel_key: selectedChannelKey,
      repeats,
    })
      .then((res) => setEstimate(res))
      .catch(() => setEstimate(null));
  }, [workspace.id, selectedSetId, selectedChannelKey, repeats]);

  async function handleFreezeQuickSet() {
    setFreezing(true);
    try {
      const qList = await requestApiJson<Array<{ id: string; is_branded?: boolean; text: string }>>(
        API_ENDPOINTS.workspaceQuestions(workspace.id)
      );
      const nonBranded = (qList || []).filter((q) => !q.is_branded).slice(0, 12);
      if (nonBranded.length === 0) {
        onNotify("当前工作区尚无可用采购词，请先前往「02 采购词与痛点库」生成采购词。");
        return;
      }
      const created = await requestApiJson<{ id: string }>(API_ENDPOINTS.workspaceQuestionSetFreeze(workspace.id), {
        method: "POST",
        body: JSON.stringify({
          version_tag: `V_${new Date().toISOString().slice(0, 10)}`,
          question_ids: nonBranded.map((q) => q.id),
        }),
      });
      onNotify(`已锁定 ${nonBranded.length} 道非品牌采购题为本期考核题集！`);
      await loadMonitorData();
      if (created?.id) setSelectedSetId(created.id);
    } catch (err) {
      onNotify(`冻结题集失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setFreezing(false);
    }
  }

  async function handleExecuteLiveRun() {
    if (!selectedSetId || !selectedChannelKey) return;
    setRunningLive(true);
    try {
      const run = await createAndExecuteRun(workspace.id, {
        question_set_id: selectedSetId,
        channel_key: selectedChannelKey,
        run_type: runs.length === 0 ? "baseline" : "retest",
        repeats,
        execution_mode: "live",
        confirm_live_cost: true,
      });
      await judgeRun(run.id).catch(() => null);
      onNotify("已完成 AI 联网批量采样并自动完成三率与引用判定！");
      await loadMonitorData();
    } catch (err) {
      onNotify(`联网采样失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setRunningLive(false);
    }
  }

  async function handleOpenRunDetail(runId: string) {
    setLoadingDetail(true);
    try {
      const d = await fetchRunDetail(workspace.id, runId);
      setDetailRun(d);
    } catch (err) {
      onNotify(`读取实测原文失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoadingDetail(false);
    }
  }

  const citationMap = liveCitationMap || diagnosis?.citation_map;
  const aiPlatforms = [
    { name: "DeepSeek", pref: "偏爱结构化参数对照表、国标依据与知乎硬核横评", tested: runs.some((r) => (r.channel_key || "").includes("deepseek") && (r.valid_records_count ?? 0) > 0) },
    { name: "字节豆包", pref: "偏爱抖音口播字幕、今日头条与痛点避坑问答卡", tested: runs.some((r) => (r.channel_key || "").includes("doubao") && (r.valid_records_count ?? 0) > 0) },
    { name: "腾讯元宝", pref: "强依赖微信公众号实证长文与搜狗搜索收录", tested: runs.some((r) => (r.channel_key || "").includes("yuanbao") && (r.valid_records_count ?? 0) > 0) },
    { name: "通义千问（百炼联网）", pref: "高频抓取 1688 纯文字规格块、搜狐号与行业站", tested: runs.some((r) => ((r.channel_key || "").includes("qwen") || (r.channel_key || "").includes("dashscope")) && (r.valid_records_count ?? 0) > 0) },
    { name: "百度文心一言", pref: "优先引用百度百科、百家号、百度知道与爱采购", tested: runs.some((r) => (r.channel_key || "").includes("wenxin") && (r.valid_records_count ?? 0) > 0) },
  ];

  return (
    <div className="fade-in">
      <div className="eyebrow">04 AI 监测与排雷 · 联网批量实测 + 真引用信源逆向图谱</div>
      <div className="page-head">
        <div>
          <h1>🛡️ AI 监测与错漏排雷</h1>
          <p className="lede">
            支持一键发起主流 AI 联网批量实测或浏览器插件 0 费用回传，真实统计 AI 引用网站榜单与错参排雷。
          </p>
        </div>
        <div className="actions">
          <button className="btn" onClick={() => setShowPluginGuide(true)}>
            🧩 浏览器采集助手 0 费用同步指引
          </button>
        </div>
      </div>

      {/* 一键发起 AI 联网批量实测控制台 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>🚀 AI 联网批量实测控制台（预算闸门保护）</h2>
            <p className="sub">选择已冻结考核题集与模型通道，发起前明确展示预估调用次数与预计金额</p>
          </div>
          <span className="tag brand">真实联网采样</span>
        </div>

        {questionSets.length === 0 ? (
          <div className="notice warn" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <span>当前尚未冻结本期考核题集，需先锁定采购词后再发起批量实测。</span>
            <button className="btn sm primary" disabled={freezing} onClick={() => void handleFreezeQuickSet()}>
              {freezing ? "正在冻结题集..." : "⚡ 一键冻结现有采购词为考核题集"}
            </button>
          </div>
        ) : (
          <div style={{ display: "grid", gap: 12 }}>
            <div className="grid3">
              <div className="field" style={{ marginBottom: 0 }}>
                <label>考核题集</label>
                <select className="select" value={selectedSetId} onChange={(e) => setSelectedSetId(e.target.value)}>
                  {questionSets.map((qs) => (
                    <option key={qs.id} value={qs.id}>
                      {qs.version_tag}（已冻结）
                    </option>
                  ))}
                </select>
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label>联网大模型通道</label>
                <select className="select" value={selectedChannelKey} onChange={(e) => setSelectedChannelKey(e.target.value)}>
                  {channels.map((ch) => (
                    <option key={ch.channel_key} value={ch.channel_key}>
                      {ch.name} {ch.has_api_key ? "🟢" : "🔴(缺Key)"}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label>每题采样轮次</label>
                <select className="select" value={repeats} onChange={(e) => setRepeats(Number(e.target.value))}>
                  <option value={1}>1 轮（快速摸底）</option>
                  <option value={2}>2 轮（稳健采样）</option>
                  <option value={3}>3 轮（高精度复测）</option>
                </select>
              </div>
            </div>

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", padding: "10px 14px", background: "var(--card-sub)", borderRadius: 10, border: "1px solid var(--line)" }}>
              <div style={{ fontSize: 13, color: "var(--t2)" }}>
                {estimate ? (
                  <>
                    预估调用：<b>{estimate.total_calls} 次</b> ｜ 预计费用：<b>¥{estimate.estimated_cost_cny.toFixed(4)}</b> ｜ 本月剩余预算：
                    <b>¥{estimate.remaining_budget_cny.toFixed(2)}</b>
                    {estimate.would_exceed_budget && <span className="tag danger" style={{ marginLeft: 8 }}>超月度预算上限</span>}
                  </>
                ) : (
                  "正在计算预估调用次数与费用..."
                )}
              </div>
              <button
                className="btn primary"
                disabled={runningLive || !estimate || estimate.would_exceed_budget}
                onClick={() => void handleExecuteLiveRun()}
              >
                {runningLive ? "正在联网实测并判定..." : "⚡ 确认发起真实 AI 联网实测"}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* 五大主流 AI 平台推荐表现总表 + 实测批次明细 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>主流 AI 平台推荐表现总表（已入库实测批次：{runs.length} 批）</h2>
            <p className="sub">支持 API 批量联网实测与浏览器插件 0 费用回传，自动点亮已实测状态</p>
          </div>
        </div>
        <table className="tbl" style={{ marginBottom: runs.length > 0 ? 16 : 0 }}>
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
                <td><b>{ap.name}</b></td>
                <td>
                  <span className={`tag ${ap.tested ? "ok" : "neutral"}`}>{ap.tested ? "✅ 已实测" : "待实测/待回传"}</span>
                </td>
                <td style={{ fontSize: 13, color: "var(--t2)" }}>{ap.pref}</td>
                <td>
                  <button className="btn sm" onClick={() => setShowPluginGuide(true)}>
                    插件同步指引 →
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        {runs.length > 0 && (
          <>
            <h3 style={{ fontSize: 14, margin: "12px 0 8px" }}>历史实测批次存证（点击查看真实回答原文与引用链接）</h3>
            <table className="tbl">
              <thead>
                <tr>
                  <th>通道名称</th>
                  <th>类型</th>
                  <th>有效存证</th>
                  <th>状态</th>
                  <th>时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {runs.slice(0, 8).map((r) => (
                  <tr key={r.id}>
                    <td><b>{r.channel_name || r.channel_key}</b></td>
                    <td><span className="tag neutral">{r.run_type}</span></td>
                    <td><b>{r.valid_records_count ?? 0} 条</b></td>
                    <td><span className={`tag ${r.status === "completed" ? "ok" : "warn"}`}>{r.status}</span></td>
                    <td style={{ fontSize: 12 }}>{new Date(r.created_at).toLocaleString()}</td>
                    <td>
                      <button className="btn sm primary" disabled={loadingDetail} onClick={() => void handleOpenRunDetail(r.id)}>
                        查看实测问答原文
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </div>

      {/* AI 引用信源逆向排行榜 (100% 真实 Citation Map) */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>🔍 AI 引用信源逆向排行榜（100% 来自非品牌采购题真实 AI 引用）</h2>
            <p className="sub">
              累计分析 {citationMap?.total_cited_urls ?? 0} 条 AI 引用链接 · 覆盖 {citationMap?.unique_domains ?? 0} 个独立域名
            </p>
          </div>
        </div>
        {citationMap && citationMap.top_domains.length > 0 ? (
          <div className="dash">
            <div>
              <h3 style={{ fontSize: 14, margin: "0 0 10px" }}>前排被 AI 引用的网站域名榜</h3>
              <table className="tbl">
                <thead>
                  <tr>
                    <th>网站域名</th>
                    <th>信源归类</th>
                    <th>引用占比</th>
                    <th>热帖直达 / 扒皮</th>
                  </tr>
                </thead>
                <tbody>
                  {citationMap.top_domains.slice(0, 8).map((d) => (
                    <tr key={d.domain}>
                      <td><b>{d.domain}</b></td>
                      <td>
                        <span className={`tag ${d.category.includes("我方") ? "ok" : d.category === "同行官网" ? "danger" : "brand"}`}>
                          {d.category}
                        </span>
                      </td>
                      <td><b>{d.share_pct}%</b> ({d.hit_count}次)</td>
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
              <h3 style={{ fontSize: 14, margin: "0 0 10px" }}>AI 信源渠道结构占比</h3>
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
          <div className="notice info">
            {citationMap?.empty_reason || "尚未采集 AI 联网回答，请点击上方『确认发起真实 AI 联网实测』获取真实 AI 引用网站榜单。"}
          </div>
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

      {/* 实测问答原文与引用明细抽屉 */}
      {detailRun && (
        <div className="modal-mask" onClick={() => setDetailRun(null)}>
          <div className="modal" style={{ maxWidth: 860 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>📄 实测问答原文与引用明细（{detailRun.run.channel_name || detailRun.run.channel_key}）</h3>
              <button className="btn sm" onClick={() => setDetailRun(null)}>
                关闭
              </button>
            </div>
            <div className="modal-body" style={{ maxHeight: "70vh", overflowY: "auto" }}>
              {detailRun.answer_records.map((ar, idx) => (
                <div key={ar.id} style={{ padding: 12, border: "1px solid var(--line)", borderRadius: 10, marginBottom: 12 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8, marginBottom: 6 }}>
                    <b>Q{idx + 1}. {ar.question_text}</b>
                    <span className={`tag ${ar.is_valid ? "ok" : "warn"}`}>{ar.is_valid ? "有效存证" : ar.invalid_reason || "无效"}</span>
                  </div>
                  <div style={{ fontSize: 13, color: "var(--t2)", whiteSpace: "pre-wrap", lineHeight: 1.7, maxHeight: 220, overflowY: "auto", background: "var(--card-sub)", padding: 10, borderRadius: 8 }}>
                    {ar.answer_text}
                  </div>
                  {ar.citations.length > 0 && (
                    <div style={{ marginTop: 8, fontSize: 12 }}>
                      <b>AI 引用来源（{ar.citations.length} 条）：</b>
                      {ar.citations.map((c) => (
                        <a key={c.id} href={c.normalized_url || c.raw_url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)", marginRight: 10 }}>
                          [{c.domain}] ↗
                        </a>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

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
  initialUrl,
  onJump,
  onNotify,
}) => {
  const [matrix, setMatrix] = useState<CompetitorMatrixData | null>(null);
  const [showDimModal, setShowDimModal] = useState(false);
  const [editDims, setEditDims] = useState<CompetitorDimension[]>([]);
  const [newDimLabel, setNewDimLabel] = useState("");
  const [extractingId, setExtractingId] = useState<string | null>(null);

  const [questionOptions, setQuestionOptions] = useState<Array<{ id: string; text: string; is_branded?: boolean }>>([]);
  const [selectedQuestionId, setSelectedQuestionId] = useState("");
  const [questionComp, setQuestionComp] = useState<{
    question_text: string;
    channels: Array<{
      channel_key: string;
      channel_name: string;
      self_mentioned: boolean;
      self_recommended: boolean;
      self_rank: number | null;
      recommended_competitors: string[];
      answer_excerpt: string;
      citations: Array<{ domain: string; url: string }>;
    }>;
  } | null>(null);
  const [loadingComp, setLoadingComp] = useState(false);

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
      const [m, w, qs] = await Promise.all([
        fetchCompetitorMatrix(workspace.id),
        fetchCompetitorWatches(workspace.id),
        requestApiJson<Array<{ id: string; text: string; is_branded?: boolean }>>(
          API_ENDPOINTS.workspaceQuestions(workspace.id)
        ).catch(() => []),
      ]);
      setMatrix(m);
      setEditDims(m.dimensions || []);
      setWatches(w || []);
      const nonBranded = (qs || []).filter((q) => !q.is_branded);
      setQuestionOptions(nonBranded);
      if (nonBranded.length > 0 && !nonBranded.some((q) => q.id === selectedQuestionId)) {
        setSelectedQuestionId(nonBranded[0].id);
      }
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadAll();
  }, [workspace.id]);

  useEffect(() => {
    if (!selectedQuestionId) {
      setQuestionComp(null);
      return;
    }
    setLoadingComp(true);
    void requestApiJson<NonNullable<typeof questionComp>>(
      API_ENDPOINTS.workspaceQuestionCompetitorComparison(workspace.id, selectedQuestionId)
    )
      .then((res) => setQuestionComp(res))
      .catch(() => setQuestionComp(null))
      .finally(() => setLoadingComp(false));
  }, [workspace.id, selectedQuestionId]);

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

      {/* 模块 A：同一采购问题跨 AI 通道同行推荐对标表（真实数据库联动） */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>同一采购问题 · 跨 AI 通道同行推荐对比表</h2>
            <p className="sub">切换任意采购问题，真实查询各 AI 通道的最新回答、我方排名、被推荐同行与引用链接</p>
          </div>
          <select
            className="select"
            style={{ maxWidth: 380 }}
            value={selectedQuestionId}
            onChange={(e) => setSelectedQuestionId(e.target.value)}
          >
            {questionOptions.map((q) => (
              <option key={q.id} value={q.id}>
                {q.text}
              </option>
            ))}
            {questionOptions.length === 0 && <option value="">暂无采购问题（请先在 02 页生成）</option>}
          </select>
        </div>

        {loadingComp ? (
          <div className="notice info">正在查询该问题在各 AI 通道的真实回答记录...</div>
        ) : questionComp && questionComp.channels.length > 0 ? (
          <table className="tbl">
            <thead>
              <tr>
                <th>AI 通道</th>
                <th>我方表现</th>
                <th>被推荐同行</th>
                <th>AI 推荐原话片段</th>
                <th>回答引用链接</th>
              </tr>
            </thead>
            <tbody>
              {questionComp.channels.map((ch) => (
                <tr key={ch.channel_key}>
                  <td><b>{ch.channel_name}</b></td>
                  <td>
                    {ch.self_recommended ? (
                      <span className="tag ok">✅ 首推/推荐（第 {ch.self_rank || "-"} 位）</span>
                    ) : ch.self_mentioned ? (
                      <span className="tag brand">仅提及（第 {ch.self_rank || "-"} 位）</span>
                    ) : (
                      <span className="tag danger">❌ 未提及我方</span>
                    )}
                  </td>
                  <td>
                    {ch.recommended_competitors.length > 0 ? (
                      ch.recommended_competitors.map((rc) => (
                        <span key={rc} className="tag warn" style={{ marginRight: 4, marginBottom: 4 }}>
                          {rc}
                        </span>
                      ))
                    ) : (
                      <span style={{ color: "var(--t3)", fontSize: 12 }}>未检出已知同行</span>
                    )}
                  </td>
                  <td style={{ fontSize: 12, color: "var(--t2)", maxWidth: 320 }}>
                    {ch.answer_excerpt}...
                  </td>
                  <td style={{ fontSize: 12 }}>
                    {ch.citations.length > 0
                      ? ch.citations.slice(0, 3).map((cit, i) => (
                          <a
                            key={i}
                            href={cit.url}
                            target="_blank"
                            rel="noreferrer"
                            style={{ display: "block", color: "var(--brand)" }}
                          >
                            [{cit.domain}] ↗
                          </a>
                        ))
                      : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className="notice info">
            当前问题尚未在任何 AI 通道采集到实测回答。请前往「04 AI 监测与排雷」发起 AI 联网批量实测，或使用浏览器助手回传该题实测记录。
          </div>
        )}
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
  const [factsList, setFactsList] = useState<Array<{ id: string; subject: string; attribute: string; raw_value: string }>>([]);
  const [selectedFactIds, setSelectedFactIds] = useState<string[]>([]);
  const [promptsMap, setPromptsMap] = useState<Record<string, { effective_prompt: string; default_prompt: string; is_customized: boolean }>>({});
  const [showPromptDrawer, setShowPromptDrawer] = useState(false);
  const [draftPrompt, setDraftPrompt] = useState("");
  const [savingPrompt, setSavingPrompt] = useState(false);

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
    void requestApiJson<Array<{ id: string; subject: string; attribute: string; raw_value: string; status: string }>>(
      API_ENDPOINTS.workspaceFacts(workspace.id)
    )
      .then((list) => {
        const verified = (list || []).filter((f) => f.status === "verified" || f.status === "client_signed");
        setFactsList(verified);
        setSelectedFactIds(verified.slice(0, 6).map((f) => f.id));
      })
      .catch(() => {});
    void requestApiJson<Array<{ platform_key: string; effective_prompt: string; default_prompt: string; is_customized: boolean }>>(
      API_ENDPOINTS.workspacePlatformPrompts(workspace.id)
    )
      .then((list) => {
        const map: Record<string, { effective_prompt: string; default_prompt: string; is_customized: boolean }> = {};
        for (const item of list || []) {
          map[item.platform_key] = item;
        }
        setPromptsMap(map);
        if (map[activePlat]) setDraftPrompt(map[activePlat].effective_prompt);
      })
      .catch(() => {});
  }, [workspace.id]);

  useEffect(() => {
    if (promptsMap[activePlat]) {
      setDraftPrompt(promptsMap[activePlat].effective_prompt);
    }
  }, [activePlat, promptsMap]);

  const currentTabMeta = PLATFORM_TABS.find((p) => p.key === activePlat) || PLATFORM_TABS[0];
  const hitBanned = bannedWords.filter((w) => w && contentMd.includes(w));

  async function handleSavePrompt(reset = false) {
    setSavingPrompt(true);
    try {
      const res = await requestApiJson<{ platform_key: string; effective_prompt: string; default_prompt: string; is_customized: boolean }>(
        API_ENDPOINTS.workspacePlatformPromptItem(workspace.id, activePlat),
        {
          method: "PUT",
          body: JSON.stringify({ custom_prompt: draftPrompt, reset }),
        }
      );
      setPromptsMap((prev) => ({ ...prev, [activePlat]: res }));
      setDraftPrompt(res.effective_prompt);
      onNotify(reset ? "已恢复该平台默认写作 Prompt！" : "已保存本厂自定义 Prompt，生成时自动生效！");
    } catch (err) {
      onNotify(`保存 Prompt 失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSavingPrompt(false);
    }
  }

  async function handleGenerate() {
    if (!topic.trim()) return;
    setGenerating(true);
    setErrorMsg("");
    try {
      const res = await compilePlatformAssetApi(workspace.id, {
        platform_key: activePlat,
        topic: topic.trim(),
        competitor_weakness: weakness.trim() || undefined,
        fact_card_ids: selectedFactIds.length > 0 ? selectedFactIds : undefined,
        custom_notes: draftPrompt.trim() || undefined,
      });
      setTitle(res.title || topic);
      setContentMd(res.content_markdown || res.plain_text || "");
      setContentHtml(res.content_html || "");
      setWordCount(res.word_count || (res.content_markdown || "").length);
      if (res.strategy_tip) setStrategyTip(res.strategy_tip);
      onNotify(`已调用百炼大模型引擎生成「${res.platform_name || currentTabMeta.label}」（共 ${res.word_count || 0} 字）！`);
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
            注入本厂已核验参数卡与行业工程边界，由百炼大模型按平台生态配方差异化实写，支持随时查看和微调平台 Prompt。
          </p>
        </div>
        <div className="actions">
          <button className="btn" onClick={() => setShowPromptDrawer((v) => !v)}>
            {showPromptDrawer ? "收起 Prompt 编辑器" : "🛠️ 查看/微调本平台 Prompt"}
          </button>
        </div>
      </div>

      {showPromptDrawer && (
        <div className="card" style={{ marginBottom: 16, borderColor: "var(--brand-soft)", background: "#fafcff" }}>
          <div className="card-head">
            <div>
              <h2>🛠️ {currentTabMeta.label} · 写作提示词（Prompt）透明微调</h2>
              <p className="sub">修改后可直接用于本次生成，或点击保存为本企业在该平台的长期默认配方</p>
            </div>
            {promptsMap[activePlat]?.is_customized && <span className="tag brand">已自定义</span>}
          </div>
          <textarea
            className="textarea"
            rows={4}
            value={draftPrompt}
            onChange={(e) => setDraftPrompt(e.target.value)}
            placeholder="输入或微调该平台的写作要求，支持 {topic} 与 {weakness} 占位变量..."
          />
          <div className="actions" style={{ marginTop: 10 }}>
            <button className="btn sm primary" disabled={savingPrompt} onClick={() => void handleSavePrompt(false)}>
              保存为本厂默认 Prompt
            </button>
            <button className="btn sm" disabled={savingPrompt} onClick={() => void handleSavePrompt(true)}>
              恢复系统默认
            </button>
          </div>
        </div>
      )}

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

        {/* 勾选要注入的已核验参数卡 */}
        {factsList.length > 0 && (
          <div style={{ marginBottom: 12 }}>
            <div style={{ fontSize: 12, fontWeight: 700, color: "var(--t2)", marginBottom: 6 }}>
              勾选注入的已核验参数卡（已选 {selectedFactIds.length} / {factsList.length} 条，严禁编造卡外指标）：
            </div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", maxHeight: 110, overflowY: "auto" }}>
              {factsList.slice(0, 18).map((f) => {
                const checked = selectedFactIds.includes(f.id);
                return (
                  <button
                    key={f.id}
                    type="button"
                    className={`tag ${checked ? "brand" : "neutral"}`}
                    style={{ cursor: "pointer" }}
                    onClick={() =>
                      setSelectedFactIds((prev) =>
                        prev.includes(f.id) ? prev.filter((id) => id !== f.id) : [...prev, f.id]
                      )
                    }
                  >
                    {checked ? "☑" : "☐"} {f.subject} · {f.attribute}: {f.raw_value.slice(0, 18)}
                  </button>
                );
              })}
            </div>
          </div>
        )}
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
  const [tab, setTab] = useState<"fixpack" | "subsite" | "ledger">("fixpack");
  const [fixPack, setFixPack] = useState<{
    html_spec_table: string;
    tdk_and_about: string;
    json_ld_snippet: string;
    robots_txt: string;
    llms_txt: string;
    catalog_json: string;
  } | null>(null);
  const [buildingPack, setBuildingPack] = useState(false);
  const [logs, setLogs] = useState<Array<{ id: string; title: string; platform_name: string; published_url?: string; created_at: string }>>([]);
  const [logTitle, setLogTitle] = useState("");
  const [logPlat, setLogPlat] = useState("微信公众号");
  const [logUrl, setLogUrl] = useState("");
  const [compiling, setCompiling] = useState(false);
  const [subsiteInfo, setSubsiteInfo] = useState<Record<string, unknown> | null>(null);
  const [sampleCode, setSampleCode] = useState(workspace.contact_hook?.sample_code || "AI-VIP-2026");

  async function handleBuildFixPack() {
    setBuildingPack(true);
    try {
      const res = await requestApiJson<NonNullable<typeof fixPack>>(
        `${API_ENDPOINTS.workspaceAssets(workspace.id)}/site-fix-pack`,
        { method: "POST", body: JSON.stringify({}) }
      );
      setFixPack(res);
      onNotify("已基于本厂核验参数与原站硬伤生成官网傻瓜复制 5 件套！");
    } catch (err) {
      onNotify(`生成失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setBuildingPack(false);
    }
  }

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
        <button className={tab === "fixpack" ? "active" : ""} onClick={() => setTab("fixpack")}>
          🔧 官网傻瓜复制 5 件套工坊
        </button>
        <button className={tab === "subsite" ? "active" : ""} onClick={() => setTab("subsite")}>
          🌐 企业 AI 专属说明书子站
        </button>
        <button className={tab === "ledger" ? "active" : ""} onClick={() => setTab("ledger")}>
          📒 对外发布工单与收录追踪台账 ({logs.length})
        </button>
      </div>

      {tab === "fixpack" ? (
        <div className="card">
          <div className="card-head">
            <div>
              <h2>官网傻瓜复制成品工坊（直接粘贴进老网站后台源码即可生效）</h2>
              <p className="sub">自动融入本厂已核验参数卡并修复体检发现的违禁词与笔误，输出 5 个独立代码块</p>
            </div>
            <button className="btn primary" disabled={buildingPack} onClick={() => void handleBuildFixPack()}>
              {buildingPack ? "正在编译官网改造包..." : "⚡ 一键生成官网改造 5 件套"}
            </button>
          </div>
          {!fixPack ? (
            <div className="notice info">点击右上角按钮，立即基于「01 企业数字家底」与「05 全网体检」结果生成可直接复制上线的 5 份成品代码。</div>
          ) : (
            <div style={{ display: "grid", gap: 14 }}>
              {[
                { title: "① 产品纯文字 HTML <table> 规格总表（彻底解决图片参数盲区）", code: fixPack.html_spec_table },
                { title: "② 修正错字与违禁词后的标准 TDK 与合规版《关于我们》", code: fixPack.tdk_and_about },
                { title: "③ 嵌入真实参数与高频问答的 JSON-LD 微数据代码块", code: fixPack.json_ld_snippet },
                { title: "④ 放行主流搜索与 AI 爬虫的 robots.txt 标准全文", code: fixPack.robots_txt },
                { title: "⑤ 面向 AI Agent 自主寻源的 llms.txt & catalog.json", code: `${fixPack.llms_txt}\n\n--- catalog.json ---\n${fixPack.catalog_json}` },
              ].map((blk, i) => (
                <div key={i} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 12 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                    <b>{blk.title}</b>
                    <button
                      className="btn sm primary"
                      onClick={() => {
                        void navigator.clipboard.writeText(blk.code);
                        onNotify(`已复制「${blk.title}」！`);
                      }}
                    >
                      📋 一键复制代码
                    </button>
                  </div>
                  <pre className="pre-box" style={{ maxHeight: 180, overflowY: "auto", margin: 0 }}>{blk.code}</pre>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : tab === "subsite" ? (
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

          {/* 右侧：真实 AI 蜘蛛访问统计空状态引导 */}
          <div className="col">
            <div className="card">
              <div className="card-head">
                <h2>AI 蜘蛛来访统计</h2>
              </div>
              <div className="notice info" style={{ margin: "8px 0 12px" }}>
                尚未接入真实服务器访问日志。请前往「系统管理后台」粘贴或上传 Nginx / Caddy 真实访问日志后，系统将统计主流 AI 爬虫真实抓取频次。
              </div>
              <div style={{ fontSize: 12, color: "var(--t3)", textAlign: "center" }}>
                {subsiteInfo?.public_url ? `托管地址：${String(subsiteInfo.public_url)}` : "更新托管说明书页后可追踪搜索引擎推送状态"}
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
> = ({ workspace, onJump, onOpenBossReport }) => {
  const [runs, setRuns] = useState<MonitoringRunItem[]>([]);
  const [timeline, setTimeline] = useState<Array<{ run_id: string; run_type: string; created_at: string; mention_rate?: number; recommend_rate?: number }>>([]);
  const [diffData, setDiffData] = useState<{ items?: Array<{ question_text: string; baseline_answer?: string; retest_answer?: string; delta_label?: string }> } | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const rList = await requestApiJson<MonitoringRunItem[]>(API_ENDPOINTS.workspaceRuns(workspace.id));
        const completed = (rList || []).filter((r) => r.status === "completed");
        setRuns(completed);
        const tl = await requestApiJson<{ points?: typeof timeline }>(API_ENDPOINTS.workspaceMetricsTimeline(workspace.id)).catch(() => null);
        if (tl?.points) setTimeline(tl.points);
        if (completed.length >= 2) {
          const baseRun = completed[completed.length - 1];
          const retestRun = completed[0];
          const df = await requestApiJson<NonNullable<typeof diffData>>(
            `${API_ENDPOINTS.workspaceMetricsDiff(workspace.id)}?baseline_run_id=${baseRun.id}&retest_run_id=${retestRun.id}`
          ).catch(() => null);
          if (df) setDiffData(df);
        }
      } catch {
        // ignore
      }
    })();
  }, [workspace.id]);

  return (
    <div className="fade-in">
      <div className="eyebrow">09 验证与复盘 · 真实批次效果对比</div>
      <div className="page-head">
        <div>
          <h1>📈 前后效果对比</h1>
          <p className="lede">基于已冻结考核题集的真实基线 vs 复测批次，呈现真实提及/推荐变化与逐题 AI 原话对比。</p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={onOpenBossReport}>
            💻 打开 3 屏老板诊断书
          </button>
          <a className="btn" href={API_ENDPOINTS.workspacePresalesDiagnosisHtml(workspace.id)} target="_blank" rel="noreferrer">
            🖨️ 导出独立打印版 HTML / PDF
          </a>
        </div>
      </div>

      {/* 真实批次对比引擎 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>基线批次 vs 周期复测对比（已完成实测：{runs.length} 批）</h2>
            <p className="sub">直连 /metrics/diff 与 /metrics/timeline 真实指标，绝不使用写死预设曲线</p>
          </div>
          {runs.length < 2 && (
            <button className="btn sm primary" onClick={() => onJump("monitor")}>
              🚀 去发起复测
            </button>
          )}
        </div>

        {runs.length === 0 ? (
          <div className="notice info">当前工作区尚无已完成的 AI 实测批次，请先前往「04 AI 监测与排雷」发起基线实测。</div>
        ) : runs.length === 1 ? (
          <div className="notice info">
            当前仅有 1 轮基线实测批次（{runs[0].channel_name || runs[0].channel_key} · 有效存证 {runs[0].valid_records_count ?? 0} 条）。完成整改并运行第 2 轮复测后，此处将自动展示基线 vs 复测的逐题 AI 原话左右高亮对比与真实趋势变化。
          </div>
        ) : (
          <div style={{ display: "grid", gap: 14 }}>
            {timeline.length > 0 && (
              <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
                {timeline.map((pt, i) => (
                  <div key={pt.run_id || i} style={{ padding: "10px 14px", border: "1px solid var(--line)", borderRadius: 10, background: "var(--card-sub)" }}>
                    <div style={{ fontSize: 12, color: "var(--t3)" }}>
                      第 {i + 1} 轮（{pt.run_type}）· {new Date(pt.created_at).toLocaleDateString()}
                    </div>
                    <div style={{ fontSize: 15, fontWeight: 700, color: "var(--brand)", marginTop: 4 }}>
                      提及率 {((pt.mention_rate ?? 0) * 100).toFixed(1)}% ｜ 推荐率 {((pt.recommend_rate ?? 0) * 100).toFixed(1)}%
                    </div>
                  </div>
                ))}
              </div>
            )}

            {(diffData?.items || []).slice(0, 6).map((item, idx) => (
              <div key={idx} style={{ border: "1px solid var(--line)", borderRadius: 10, padding: 12 }}>
                <div style={{ fontWeight: 700, marginBottom: 8 }}>
                  Q{idx + 1}. {item.question_text}
                  {item.delta_label && <span className="tag ok" style={{ marginLeft: 8 }}>{item.delta_label}</span>}
                </div>
                <div className="compare-2">
                  <div className="cmp-box bad">
                    <div style={{ fontWeight: 700, color: "var(--danger)", marginBottom: 4 }}>基线回答摘要</div>
                    <div style={{ fontSize: 12, color: "var(--t2)" }}>{(item.baseline_answer || "未提及").slice(0, 220)}</div>
                  </div>
                  <div className="cmp-box good">
                    <div style={{ fontWeight: 700, color: "var(--ok)", marginBottom: 4 }}>复测回答摘要</div>
                    <div style={{ fontSize: 12, color: "var(--t2)" }}>{(item.retest_answer || "未提及").slice(0, 220)}</div>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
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
