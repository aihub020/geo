import React, { useEffect, useRef, useState } from "react";
import { MonitorAlertAndStabilityPanel } from "../components/MonitorAlertAndStabilityPanel";
import { PlatformPerformanceTable } from "../components/PlatformPerformanceTable";
import { QuestionSetFreezeModal } from "../components/QuestionSetFreezeModal";
import { CalibrationBoardPanel } from "../components/ui/CalibrationBoardPanel";
import {
  DrillMetricCode,
  EvidenceDetailView,
  HallucinationRiskItem,
} from "../components/ui/EvidenceDetailView";
import { HallucinationRescuePanel } from "../components/ui/HallucinationRescuePanel";
import { SourceBadge } from "../components/ui/SourceBadge";
import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import { MetricsOverviewResult, fetchMetricsOverview } from "../services/reportApi";
import {
  AsyncRunTaskStatus,
  ChannelSummaryItem,
  DiscoveredCompetitorItem,
  MonitoringRunItem,
  PlatformPerformanceRow,
  RunDetailResult,
  RunEstimateResult,
  confirmDiscoveredCompetitors,
  estimateRun,
  fetchChannels,
  fetchDiscoveredCompetitors,
  fetchPlatformPerformance,
  fetchRunDetail,
  fetchRunTaskStatus,
} from "../services/runApi";
import { CitationMapData } from "../services/workbenchApi";
import type { SharedPageProps } from "./types";

export const MonitorPage: React.FC<SharedPageProps> = ({ workspace, diagnosis, onJump, onNotify }) => {
  const [hallucinations, setHallucinations] = useState<HallucinationRiskItem[]>([]);
  const [runs, setRuns] = useState<MonitoringRunItem[]>([]);
  const [channels, setChannels] = useState<ChannelSummaryItem[]>([]);
  const [platforms, setPlatforms] = useState<PlatformPerformanceRow[]>([]);
  const [discoveredCompetitors, setDiscoveredCompetitors] = useState<DiscoveredCompetitorItem[]>([]);
  const [confirmingName, setConfirmingName] = useState<string | null>(null);
  const [questionSets, setQuestionSets] = useState<Array<{ id: string; version_tag: string; is_frozen: boolean }>>([]);
  const [selectedSetId, setSelectedSetId] = useState("");
  const [selectedChannelKeys, setSelectedChannelKeys] = useState<string[]>(["dashscope_qwen_search"]);
  const [repeats, setRepeats] = useState(1);
  const [estimate, setEstimate] = useState<RunEstimateResult | null>(null);
  const [runningLive, setRunningLive] = useState(false);
  const [activeTask, setActiveTask] = useState<AsyncRunTaskStatus | null>(null);
  const [freezeOpen, setFreezeOpen] = useState(false);
  const [liveCitationMap, setLiveCitationMap] = useState<CitationMapData | null>(null);
  const [detailRun, setDetailRun] = useState<RunDetailResult | null>(null);
  const [overview, setOverview] = useState<MetricsOverviewResult | null>(null);
  const [drillMetric, setDrillMetric] = useState<DrillMetricCode | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [showPluginGuide, setShowPluginGuide] = useState(false);
  const pollTimerRef = useRef<number | null>(null);

  function stopPolling() {
    if (pollTimerRef.current !== null) {
      window.clearInterval(pollTimerRef.current);
      pollTimerRef.current = null;
    }
  }

  async function loadMonitorData() {
    try {
      const [hList, rList, chList, qsList, cmap, ov, platRes, discList] = await Promise.all([
        requestApiJson<HallucinationRiskItem[]>(API_ENDPOINTS.workspaceHallucinations(workspace.id)),
        requestApiJson<MonitoringRunItem[]>(API_ENDPOINTS.workspaceRuns(workspace.id)),
        fetchChannels().catch(() => [] as ChannelSummaryItem[]),
        requestApiJson<Array<{ id: string; version_tag: string; is_frozen: boolean }>>(
          API_ENDPOINTS.workspaceQuestionSets(workspace.id)
        ).catch(() => []),
        requestApiJson<CitationMapData>(API_ENDPOINTS.workspaceCitationMap(workspace.id)).catch(() => null),
        fetchMetricsOverview(workspace.id).catch(() => null),
        fetchPlatformPerformance(workspace.id).catch(() => null),
        fetchDiscoveredCompetitors(workspace.id).catch(() => [] as DiscoveredCompetitorItem[]),
      ]);
      setHallucinations(hList || []);
      setRuns(rList || []);
      const activeChs = (chList || []).filter((c) => c.is_active && c.kind === "api_proxy");
      setChannels(activeChs);
      if (activeChs.length > 0) {
        setSelectedChannelKeys((prev) => {
          const valid = prev.filter((k) => activeChs.some((c) => c.channel_key === k));
          return valid.length > 0 ? valid : [activeChs[0].channel_key];
        });
      }
      const frozenSets = (qsList || []).filter((q) => q.is_frozen);
      const formalSets = frozenSets.filter((q) => !q.version_tag.startsWith("plugin-"));
      const displaySets = formalSets.length > 0 ? formalSets : frozenSets;
      setQuestionSets(displaySets);
      if (displaySets.length > 0 && !displaySets.some((q) => q.id === selectedSetId)) {
        setSelectedSetId(displaySets[0].id);
      }
      if (cmap) setLiveCitationMap(cmap);
      if (ov) setOverview(ov);
      if (platRes) setPlatforms(platRes.platforms || []);
      setDiscoveredCompetitors(discList || []);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    stopPolling();
    setActiveTask(null);
    setRunningLive(false);
    void loadMonitorData();
    setDrillMetric(null);
    return () => stopPolling();
  }, [workspace.id]);

  const primaryChannelKey = selectedChannelKeys[0] || "";

  useEffect(() => {
    if (!selectedSetId || !primaryChannelKey) {
      setEstimate(null);
      return;
    }
    void estimateRun(workspace.id, {
      question_set_id: selectedSetId,
      channel_key: primaryChannelKey,
      repeats,
    })
      .then((res) => setEstimate(res))
      .catch(() => setEstimate(null));
  }, [workspace.id, selectedSetId, primaryChannelKey, repeats]);

  const toggleChannelKey = (ck: string) => {
    setSelectedChannelKeys((prev) =>
      prev.includes(ck) ? (prev.length > 1 ? prev.filter((x) => x !== ck) : prev) : [...prev, ck]
    );
  };

  async function handleExecuteLiveRun() {
    if (!selectedSetId || selectedChannelKeys.length === 0) return;
    const estCost = (estimate?.estimated_cost_cny ?? 0) * selectedChannelKeys.length;
    if (
      !window.confirm(
        `即将对 ${selectedChannelKeys.length} 个 API 联网通道发起真实批量实测（后台逐题落库防超时），预估总费用约 ¥${estCost.toFixed(4)}，确认执行？`
      )
    ) {
      return;
    }
    stopPolling();
    setRunningLive(true);
    try {
      const task = await requestApiJson<AsyncRunTaskStatus>(
        API_ENDPOINTS.workspaceAutoLiveRun(workspace.id),
        {
          method: "POST",
          body: JSON.stringify({
            question_set_id: selectedSetId,
            channel_key: selectedChannelKeys[0],
            channel_keys: selectedChannelKeys,
            run_type: runs.length === 0 ? "baseline" : "retest",
            repeats,
            confirm_live_cost: true,
            async_mode: true,
          }),
        },
        REQUEST_CONFIG.DEFAULT_TIMEOUT_MS
      );
      setActiveTask(task);
      onNotify("后台异步批量实测已启动，系统正在逐题落库并实时回报进度...");

      pollTimerRef.current = window.setInterval(async () => {
        try {
          const latest = await fetchRunTaskStatus(workspace.id, task.task_id);
          setActiveTask(latest);
          if (latest.status !== "running") {
            stopPolling();
            setRunningLive(false);
            if (latest.status === "completed") {
              onNotify(
                `已完成 ${latest.completed_channels} 个 AI 通道联网批量实测与内容级引文归因！` +
                  (latest.failed_channels ? `（失败 ${latest.failed_channels} 个通道）` : "")
              );
            } else {
              const firstErr = latest.errors?.[0]?.error || "请检查通道密钥或网络状态";
              onNotify(`批量实测失败：${firstErr}`);
            }
            await loadMonitorData();
          }
        } catch {
          stopPolling();
          setRunningLive(false);
        }
      }, 2000);
    } catch (err) {
      setRunningLive(false);
      onNotify(`联网采样发起失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleConfirmCompetitor(name: string) {
    setConfirmingName(name);
    try {
      const res = await confirmDiscoveredCompetitors(workspace.id, [name]);
      onNotify(
        res.created_count > 0
          ? `已将「${name}」确认加入竞品库，后续实测与引文归因将自动追踪！`
          : `「${name}」已在追踪实体库中。`
      );
      await loadMonitorData();
    } catch (err) {
      onNotify(`入库失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setConfirmingName(null);
    }
  }

  async function handleOpenEvidenceDrill(runId: string | undefined, metric: DrillMetricCode) {
    setLoadingDetail(true);
    try {
      if (runId) {
        const d = await fetchRunDetail(workspace.id, runId);
        setDetailRun(d);
      } else if (runs[0]?.id) {
        const d = await fetchRunDetail(workspace.id, runs[0].id);
        setDetailRun(d);
      } else {
        setDetailRun(null);
      }
      setDrillMetric(metric);
    } catch (err) {
      onNotify(`读取实测证据失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoadingDetail(false);
    }
  }

  if (drillMetric) {
    return (
      <EvidenceDetailView
        metricCode={drillMetric}
        backLabel="AI 监测与排雷"
        onBack={() => setDrillMetric(null)}
        overview={overview}
        runDetail={detailRun}
        hallucinations={hallucinations}
      />
    );
  }

  const citationMap = liveCitationMap || diagnosis?.citation_map;

  return (
    <div className="fade-in">
      <div className="eyebrow">AI 排名与纠错监测 · API联网批量实测 + 内容级引文归因 + 插件C端真机校准</div>
      <div className="page-head">
        <div>
          <h1>🛡️ 5. AI 排名与纠错监测</h1>
          <p className="lede">
            区分「API联网实测」与「插件C端真机校准」双轨采集，支持后台异步逐题落库、网页正文级引文归因与真实指标动态聚合。
          </p>
        </div>
        <div className="actions">
          <button className="btn" onClick={() => void handleOpenEvidenceDrill(runs[0]?.id, "BRAND_MENTION_RATE")}>
            🔍 查看 AI 回答原文与参考网页
          </button>
          <button className="btn" onClick={() => setShowPluginGuide(true)}>
            🧩 插件C端真机校准指引
          </button>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>🚀 API 联网批量实测（后台异步逐题落库 · 发起前先看费用预估）</h2>
            <p className="sub">选一套锁定的采购考卷 + 勾选 API 联网通道 → 点一键实测；每测完 1 题实时落库，自动抓取引用网页正文归因</p>
          </div>
          <SourceBadge kind={runs.length > 0 ? "real_crawl" : "not_detected"} capturedAt={runs[0]?.created_at} />
        </div>

        {questionSets.length === 0 ? (
          <div className="notice warn" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <span>当前尚未锁定采购考卷，请先勾选一批客户常问采购问题锁定成考卷，再发起 AI 批量实测。</span>
            <button className="btn sm primary" onClick={() => setFreezeOpen(true)}>
              🔒 自主勾选锁定监测问题
            </button>
          </div>
        ) : (
          <div style={{ display: "grid", gap: 12 }}>
            <div className="grid3">
              <div className="field" style={{ marginBottom: 0 }}>
                <label>
                  选择已锁定的采购考卷（
                  <button type="button" className="btn sm" style={{ padding: "1px 6px" }} onClick={() => setFreezeOpen(true)}>
                    + 新建考卷
                  </button>
                  ）
                </label>
                <select className="select" value={selectedSetId} onChange={(e) => setSelectedSetId(e.target.value)}>
                  {questionSets.map((qs) => (
                    <option key={qs.id} value={qs.id}>
                      {qs.version_tag.startsWith("plugin-")
                        ? `插件单题临时快照（${qs.version_tag}）`
                        : `${qs.version_tag}（正式锁定考卷）`}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label>勾选 API 联网实测通道（已选 {selectedChannelKeys.length} 个）</label>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", padding: "6px 8px", border: "1px solid var(--line)", borderRadius: 8, background: "#fff" }}>
                  {channels.map((ch) => (
                    <label key={ch.channel_key} style={{ display: "flex", alignItems: "center", gap: 4, fontSize: 12, cursor: "pointer" }}>
                      <input
                        type="checkbox"
                        checked={selectedChannelKeys.includes(ch.channel_key)}
                        onChange={() => toggleChannelKey(ch.channel_key)}
                      />
                      {ch.name} {ch.has_api_key ? "🟢" : "🔴"}
                    </label>
                  ))}
                </div>
              </div>
              <div className="field" style={{ marginBottom: 0 }}>
                <label>每道题重复问几次</label>
                <select className="select" value={repeats} onChange={(e) => setRepeats(Number(e.target.value))}>
                  <option value={1}>1 次（快速摸底）</option>
                  <option value={2}>2 次（稳健采样）</option>
                  <option value={3}>3 次（高精度复测）</option>
                </select>
              </div>
            </div>

            {activeTask && activeTask.status === "running" && (
              <div className="notice info" style={{ display: "grid", gap: 6 }}>
                <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                  <span>
                    ⏳ 正在后台执行（{activeTask.phase === "judging" ? "内容级引文归因与判定中" : `实时采样 ${activeTask.completed_calls}/${activeTask.total_calls} 题`}）
                    {activeTask.current_question ? ` · 当前题：${activeTask.current_question}` : ""}
                  </span>
                  <b>{activeTask.progress_pct}%</b>
                </div>
                <div className="track" style={{ height: 8 }}>
                  <i style={{ width: `${Math.max(4, activeTask.progress_pct)}%`, background: "var(--brand)" }} />
                </div>
              </div>
            )}

            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", padding: "10px 14px", background: "var(--card-sub)", borderRadius: 10, border: "1px solid var(--line)" }}>
              <div style={{ fontSize: 13, color: "var(--t2)" }}>
                {estimate ? (
                  <>
                    多通道预估调用：<b>{estimate.total_calls * selectedChannelKeys.length} 次</b> ｜ 预计总费用：<b>¥{(estimate.estimated_cost_cny * selectedChannelKeys.length).toFixed(4)}</b> ｜ 本月剩余预算：
                    <b>¥{estimate.remaining_budget_cny.toFixed(2)}</b>
                    {estimate.would_exceed_budget && <span className="tag danger" style={{ marginLeft: 8 }}>超月度预算上限</span>}
                  </>
                ) : (
                  "正在计算预估调用次数与费用..."
                )}
              </div>
              <button
                className="btn primary"
                disabled={runningLive || !estimate || estimate.would_exceed_budget || selectedChannelKeys.length === 0}
                onClick={() => void handleExecuteLiveRun()}
              >
                {runningLive ? "后台逐题实测中..." : `⚡ 一键批量实测（${selectedChannelKeys.length} 个通道）`}
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>主流 AI 平台推荐表现总表（已入库实测批次：{runs.length} 批）</h2>
            <p className="sub">全部指标按真实有效样本动态聚合计算（含 Wilson 95% 置信区间与高频引用域名 Top3），未测平台如实标注未测</p>
          </div>
        </div>
        <PlatformPerformanceTable
          platforms={platforms}
          runs={runs}
          discoveredCompetitors={discoveredCompetitors}
          confirmingName={confirmingName}
          loadingDetail={loadingDetail}
          onInspectRun={(rid) => void handleOpenEvidenceDrill(rid, "BRAND_MENTION_RATE")}
          onOpenPluginGuide={() => setShowPluginGuide(true)}
          onConfirmCompetitor={(name) => void handleConfirmCompetitor(name)}
        />
      </div>

      <MonitorAlertAndStabilityPanel workspaceId={workspace.id} onNotify={onNotify} />
      <CalibrationBoardPanel workspaceId={workspace.id} questionSets={questionSets} onNotify={onNotify} />

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>🔍 AI 最爱参考的网站排行</h2>
            <p className="sub">
              累计分析 {citationMap?.total_cited_urls ?? 0} 条 AI 引用链接 · 覆盖 {citationMap?.unique_domains ?? 0} 个独立域名
            </p>
          </div>
        </div>
        {citationMap && citationMap.top_domains.length > 0 ? (
          <div className="dash">
            <table className="tbl">
              <thead>
                <tr><th>网站域名</th><th>信源归类</th><th>引用占比</th><th>热帖直达 / 扒皮</th></tr>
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
                          <a href={d.sample_urls[0].url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>打开原帖 ↗</a>
                          <button className="btn sm" onClick={() => onJump("competitors", { topic: d.sample_urls[0].url })}>去扒皮反超</button>
                        </div>
                      ) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div>
              <h3 style={{ fontSize: 14, margin: "0 0 10px" }}>AI 信源渠道结构占比</h3>
              {citationMap.category_breakdown.map((cb) => (
                <div key={cb.category} className="bar-row">
                  <span>{cb.category}</span>
                  <div className="track"><i style={{ width: `${Math.max(8, cb.share_pct)}%`, background: "var(--brand)" }} /></div>
                  <span>{cb.share_pct}%</span>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="notice info">
            {citationMap?.empty_reason || "尚未采集 AI 联网回答，请点击上方「一键批量实测」获取真实引用榜单。"}
          </div>
        )}
      </div>

      <HallucinationRescuePanel
        workspaceId={workspace.id}
        workspaceName={workspace.name}
        defaultWebsite={workspace.contact_hook?.website}
        hallucinations={hallucinations}
        onDrillDown={() => void handleOpenEvidenceDrill(runs[0]?.id, "HALLUCINATION")}
        onJumpContent={(topic, weakness) => onJump("content", { topic, weakness })}
        onNotify={onNotify}
      />

      <QuestionSetFreezeModal
        workspaceId={workspace.id}
        open={freezeOpen}
        onClose={() => setFreezeOpen(false)}
        onFrozen={(createdId) => { void loadMonitorData(); if (createdId) setSelectedSetId(createdId); }}
        onNotify={onNotify}
      />

      {showPluginGuide && (
        <div className="modal-mask" onClick={() => setShowPluginGuide(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>🧩 浏览器真机采集助手使用指引（0 API 费用）</h3>
              <button className="btn sm" onClick={() => setShowPluginGuide(false)}>关闭</button>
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
