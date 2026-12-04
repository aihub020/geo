import React, { useEffect, useMemo, useState } from "react";
import { ActionCenterPanel } from "../components/ActionCenterPanel";
import {
  DataTransparencyBanner,
  DataTransparencyMap,
  HonestWarningItem,
} from "../components/DataTransparencyBanner";
import { EChartBox } from "../components/ui/EChartBox";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import { deepCrawlWorkspaceApi } from "../services/workbenchApi";
import { buildHomeCompetitorBarOption } from "../utils/chartOptions";
import type { SharedPageProps } from "./types";

interface OaHomeChannelHealth {
  channel_id: string;
  channel_name: string;
  score: number | null;
  status_label: string;
  issue_count: number;
  fix_page: string;
}

interface OaHomePayload {
  workspace_id: string;
  workspace_name: string;
  industry_pack: string;
  enabled_channels: string[];
  directory_status: string;
  channel_health: OaHomeChannelHealth[];
  competitor_bars: Array<{
    entity_id: string;
    entity_name: string;
    role: string;
    recommendation_pct: number;
    mention_pct: number;
  }>;
  hallucination_count: number;
  verified_fact_count: number;
  question_count: number;
  data_transparency?: {
    ai_metrics?: { source_type?: string; label?: string; captured_at?: string | null };
    full_diagnosis?: { source_type?: string; label?: string; captured_at?: string | null };
    detail?: DataTransparencyMap;
  };
  warnings?: HonestWarningItem[];
}

export const HomeOverviewPage: React.FC<SharedPageProps> = ({
  workspace,
  diagnosis,
  onRefreshWorkspace,
  onJump,
  onNotify,
}) => {
  const [crawling, setCrawling] = useState(false);
  const [oaHome, setOaHome] = useState<OaHomePayload | null>(null);
  const [allowPaidAi, setAllowPaidAi] = useState<boolean>(false);
  const [togglingAi, setTogglingAi] = useState<boolean>(false);

  useEffect(() => {
    void requestApiJson<{ allow_paid_ai?: boolean }>(API_ENDPOINTS.HEALTH)
      .then((h) => setAllowPaidAi(Boolean(h?.allow_paid_ai)))
      .catch(() => {});
  }, []);

  async function handleTogglePaidAi() {
    setTogglingAi(true);
    try {
      const next = !allowPaidAi;
      await requestApiJson(API_ENDPOINTS.SYSTEM_PAID_AI, {
        method: "PUT",
        body: JSON.stringify({ allow_paid_ai: next }),
      });
      setAllowPaidAi(next);
      onNotify(
        next
          ? "已开启「AI API 精准采集与实测」开关：后续采集与实测将调用已配置的大模型 API 提升准确度。"
          : "已关闭「AI API 精准采集与实测」开关：系统将仅使用零费用本地规则与免费公开检索。"
      );
    } catch (err) {
      onNotify(`切换 AI API 开关失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setTogglingAi(false);
    }
  }

  useEffect(() => {
    if (!workspace.id) return;
    let cancelled = false;
    void requestApiJson<OaHomePayload>(API_ENDPOINTS.workspaceOaHome(workspace.id))
      .then((res) => {
        if (!cancelled) setOaHome(res);
      })
      .catch(() => {
        if (!cancelled) setOaHome(null);
      });
    return () => {
      cancelled = true;
    };
  }, [workspace.id]);

  const platforms = diagnosis?.platform_probe?.platforms || [];
  // 首页优先展示 5 大对话式 AI 平台 + 已覆盖平台，避免 AI 未实测状态被截断隐藏
  const orderedPlatforms = useMemo(() => {
    const aiOnes = platforms.filter((p) => p.category === "ai");
    const detectedOthers = platforms.filter((p) => p.category !== "ai" && p.detected);
    const restOthers = platforms.filter((p) => p.category !== "ai" && !p.detected);
    return [...aiOnes, ...detectedOthers, ...restOthers];
  }, [platforms]);
  const coveredPlatforms = platforms.filter((p) => p.detected);
  const blankPlatforms = platforms.filter((p) => !p.detected && p.category !== "ai");
  const diagRaw = diagnosis as (typeof diagnosis & {
    data_transparency?: DataTransparencyMap;
    warnings?: HonestWarningItem[];
  }) | null;
  const activeTransparency: DataTransparencyMap | null =
    diagRaw?.data_transparency || oaHome?.data_transparency?.detail || null;
  const activeWarnings: HonestWarningItem[] =
    diagRaw?.warnings || oaHome?.warnings || [];
  const competitors = diagnosis?.competitors || [];
  const blueOcean = diagnosis?.blue_ocean_cards || [];
  const intro =
    diagnosis?.site_crawl?.company_intro ||
    "暂未提取干净企业简介，点击右上角「一键刷新全网深度采集」或前往资料库编辑。";
  const products = diagnosis?.core_products || workspace.exclusive_scope?.products || [];
  const certs = diagnosis?.site_crawl?.certifications || [];
  const website = workspace.contact_hook?.website || diagnosis?.website_url || "";
  const coveredCount = diagnosis?.platform_probe?.covered_count ?? 0;
  const totalProbed = diagnosis?.platform_probe?.total_probed ?? 0;

  // 严格读取后端 /oa-home 正式渠道健康度计算口径，禁止前端私自拼装公式
  const channelHealth = oaHome?.channel_health ?? [];
  const scoredChannels = channelHealth.filter(
    (c): c is OaHomeChannelHealth & { score: number } => typeof c.score === "number"
  );
  const officialHealthScore =
    scoredChannels.length > 0
      ? Math.round(scoredChannels.reduce((acc, c) => acc + c.score, 0) / scoredChannels.length)
      : null;
  const riskLabel =
    officialHealthScore === null
      ? "🟡 尚未完成体检"
      : officialHealthScore >= 75
        ? "🟢 风险可控"
        : officialHealthScore >= 55
          ? "🟡 存在隐性丢单"
          : "🔴 高危丢单风险";
  const verifiedFactCount = oaHome?.verified_fact_count ?? 0;

  const competitorBars = oaHome?.competitor_bars ?? [];
  const competitorBarOption = useMemo(
    () => buildHomeCompetitorBarOption(competitorBars),
    [competitorBars]
  );

  async function handleDeepCrawl() {
    setCrawling(true);
    try {
      const res = await deepCrawlWorkspaceApi(workspace.id);
      await onRefreshWorkspace();
      const freshHome = await requestApiJson<OaHomePayload>(
        API_ENDPOINTS.workspaceOaHome(workspace.id)
      ).catch(() => null);
      if (freshHome) setOaHome(freshHome);
      const resWarnings =
        ((res as unknown as { warnings?: HonestWarningItem[] }).warnings || []);
      const warnSuffix =
        resWarnings.length > 0
          ? ` ⚠️ 另有 ${resWarnings.length} 项待注意：${resWarnings[0].title}`
          : "";
      onNotify(
        `全网深度采集完成（深爬官网 ${res.stats.crawled_pages} 页，公开平台覆盖 ${res.stats.platforms_covered}/${res.stats.platforms_probed}）。提示：深度采集不调用 AI 大模型，如需点亮首页 AI 排名与竞品图表，请前往「AI 排名与纠错监测」发起一次 AI 实测。${warnSuffix}`
      );
    } catch (err) {
      onNotify(`深度采集失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCrawling(false);
    }
  }

  return (
    <div className="fade-in">
      <div className="eyebrow">数据总览与待办 · 一屏看透企业现状与优先处理事项</div>
      <div className="page-head">
        <div>
          <h1>🎯 {workspace.name} · 1. 数据总览与待办</h1>
          <p className="lede">
            所有指标、各平台健康度与本周待办事项均来自系统真实采集与计算，缺失项与历史数据均如实标注。
          </p>
        </div>
        <div className="actions" style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          <button
            className={`btn ${allowPaidAi ? "ok" : ""}`}
            disabled={togglingAi}
            onClick={() => void handleTogglePaidAi()}
            title="开启后，官网提取清洗与 AI 实测将调用已配置的大模型 API（如阿里云百炼）保证真实准确"
          >
            {allowPaidAi ? "🟢 AI API 增强：已开启" : "⚪ AI API 增强：已关闭（点击开启）"}
          </button>
          <button className="btn primary" disabled={crawling} onClick={() => void handleDeepCrawl()}>
            {crawling ? "正在全网深度采集..." : "🔄 一键刷新全网深度采集"}
          </button>
        </div>
      </div>

      {competitorBars.length === 0 && (
        <div className="notice info" style={{ marginBottom: 16, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <span>💡 <b>为什么部分看板还是空的？</b>「全网深度采集」只抓官网和公开网页，不调用 AI 大模型；请先锁定采购考卷并跑 1 次 AI 联网实测，即可点亮行动中心、AI 提及率柱状图与同行对比。</span>
          <button className="btn sm primary" onClick={() => onJump("monitor")}>🛡️ 去发起 AI 联网实测 →</button>
        </div>
      )}

      {/* 全站数据透明标签 + 诚实警示条 */}
      <DataTransparencyBanner
        transparency={activeTransparency}
        warnings={activeWarnings}
        onJump={onJump}
      />

      {/* ① 企业全景五维名片卡 */}
      <div className="card" style={{ marginBottom: 20, borderTop: "3px solid var(--brand)" }}>
        <div className="card-head" style={{ marginBottom: 12 }}>
          <div>
            <h2 style={{ fontSize: 20 }}>{workspace.name} · 业务概览与待办</h2>
            <p className="sub" style={{ marginTop: 6, color: "var(--t2)" }}>{intro}</p>
          </div>
          <button className="btn sm" onClick={() => onJump("brain")}>编辑公司与产品资料 →</button>
        </div>

        {/* 数字指标看板：直读 /oa-home 正式指标 */}
        <div
          className="metric-strip"
          style={{ display: "flex", flexWrap: "wrap", border: "1px solid var(--line)", borderRadius: 12, overflow: "hidden", marginBottom: 16, background: "#fff" }}
        >
          <button className="metric-cell" onClick={() => onJump("audit")} style={{ flex: "1 1 0", minWidth: 150, padding: "16px 18px", border: "none", background: "transparent", cursor: "pointer", borderRight: "1px solid var(--line)" }}>
            <div style={{ fontSize: 12, color: "var(--t3)", marginBottom: 6 }}>全网健康分（后端正式口径）</div>
            <div style={{ display: "flex", alignItems: "baseline", gap: 8 }}>
              <span style={{ fontSize: 30, fontWeight: 800, color: officialHealthScore === null ? "var(--t3)" : officialHealthScore >= 75 ? "var(--ok)" : officialHealthScore >= 55 ? "var(--warn)" : "var(--danger)" }}>
                {officialHealthScore !== null ? officialHealthScore : "待体检"}
              </span>
              <span className={`tag ${officialHealthScore !== null && officialHealthScore >= 75 ? "ok" : officialHealthScore !== null && officialHealthScore >= 55 ? "warn" : "danger"}`}>{riskLabel}</span>
            </div>
          </button>
          <button className="metric-cell" onClick={() => onJump("brain")} style={{ flex: "1 1 0", minWidth: 150, padding: "16px 18px", border: "none", background: "transparent", cursor: "pointer", borderRight: "1px solid var(--line)" }}>
            <div style={{ fontSize: 12, color: "var(--t3)", marginBottom: 6 }}>已核验参数卡</div>
            <div style={{ fontSize: 30, fontWeight: 800, color: "var(--brand)" }}>{verifiedFactCount}<span style={{ fontSize: 14, fontWeight: 600, color: "var(--t2)" }}> 条</span></div>
          </button>
          <button className="metric-cell" onClick={() => onJump("audit")} style={{ flex: "1 1 0", minWidth: 150, padding: "16px 18px", border: "none", background: "transparent", cursor: "pointer", borderRight: "1px solid var(--line)" }}>
            <div style={{ fontSize: 12, color: "var(--t3)", marginBottom: 6 }}>渠道覆盖</div>
            <div style={{ fontSize: 30, fontWeight: 800, color: "var(--brand)" }}>{coveredCount}<span style={{ fontSize: 16, fontWeight: 600, color: "var(--t3)" }}> / {totalProbed} 平台</span></div>
          </button>
          <button className="metric-cell" onClick={() => onJump("competitors")} style={{ flex: "1 1 0", minWidth: 150, padding: "16px 18px", border: "none", background: "transparent", cursor: "pointer", borderRight: "1px solid var(--line)" }}>
            <div style={{ fontSize: 12, color: "var(--t3)", marginBottom: 6 }}>识别同行</div>
            <div style={{ fontSize: 30, fontWeight: 800, color: "var(--brand)" }}>{competitors.length}<span style={{ fontSize: 14, fontWeight: 600, color: "var(--t2)" }}> 家</span></div>
          </button>
          <button className="metric-cell" onClick={() => website && window.open(website.startsWith("http") ? website : `http://${website}`, "_blank")} style={{ flex: "1 1 0", minWidth: 170, padding: "16px 18px", border: "none", background: "transparent", cursor: website ? "pointer" : "default" }}>
            <div style={{ fontSize: 12, color: "var(--t3)", marginBottom: 6 }}>官网</div>
            <div style={{ fontSize: 18, fontWeight: 700, color: "var(--brand)", wordBreak: "break-all" }}>{website || "未填官网"} {website && <span style={{ fontSize: 13 }}>↗</span>}</div>
          </button>
        </div>

        <div className="grid4" style={{ gap: 12 }}>
          <div className="step-box" style={{ cursor: "pointer" }} onClick={() => onJump("brain")}>
            <h4>① 主营产品系列</h4>
            <p>{products.slice(0, 4).join("、") || "点击前往资料库补充主营产品"}</p>
          </div>
          <div className="step-box" style={{ cursor: "pointer" }} onClick={() => onJump("brain")}>
            <h4>② 核验资质与专利</h4>
            <p>{certs.length > 0 ? certs.join("、") : "暂未在官网检出明确资质词，建议在资料库补录"}</p>
          </div>
          <div className="step-box" style={{ cursor: "pointer" }} onClick={() => onJump("audit")}>
            <h4>③ 已检出官方阵地</h4>
            <p>全网检出 {coveredCount}/{totalProbed} 个平台 · 错参风险 {oaHome?.hallucination_count ?? 0} 条</p>
          </div>
          <div className="step-box" style={{ cursor: "pointer" }} onClick={() => onJump("monitor")}>
            <h4>④ 引用信源与考核题库</h4>
            <p>
              追踪引用域名 <b>{diagnosis?.citation_map?.unique_domains ?? 0}</b> 个 · 考核问题{" "}
              <b>{oaHome?.question_count ?? 0}</b> 题
            </p>
          </div>
        </div>
      </div>

      {/* ② 行动清单指挥台（看差距 → 补证据 → 去反超） */}
      <ActionCenterPanel
        workspaceId={workspace.id}
        workspaceName={workspace.name}
        onJumpMonitor={() => onJump("monitor")}
        onJumpContent={(topic, weakness, mode) => onJump("content", { topic, weakness, mode })}
        onFactSaved={() => void onRefreshWorkspace()}
        onNotify={onNotify}
      />

      {/* ③ 各 AI 平台提及率与同行对比柱状图 */}
      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>各 AI 平台提及率与同行对比柱状图</h2>
            <p className="sub">直观对比我方与同行业主要竞争对手在 AI 回答中的提及率与推荐率表现</p>
          </div>
          <button className="btn sm ghost" onClick={() => onJump("results")}>
            查看优化前后趋势 →
          </button>
        </div>
        {competitorBars.length > 0 ? (
          <EChartBox option={competitorBarOption} height={240} />
        ) : (
          <div className="notice info" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <span>
              当前尚无已完成的 AI 实测对比数据。请先前往「5. AI 排名与纠错监测」发起一轮 AI 实测，完成后将自动生成我方与同行的提及率、推荐率对比柱状图。
            </span>
            <button className="btn sm primary" onClick={() => onJump("monitor")}>
              去发起 AI 实测 →
            </button>
          </div>
        )}
      </div>

      <div className="dash">
        {/* 左侧：后端渠道健康卡 + 阵地网格 */}
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>全网核心阵地健康度网格</h2>
                <p className="sub">
                  {diagnosis?.platform_probe?.search_available === false
                    ? "本轮公开检索未启动，各平台未被实际探测，覆盖/空白数量不计入统计"
                    : `已覆盖 ${coveredPlatforms.length} 个 · 空白待布局 ${blankPlatforms.length} 个`}
                </p>
              </div>
              <button className="btn sm ghost" onClick={() => onJump("audit")}>
                查看四步闭环体检 →
              </button>
            </div>
            {diagnosis?.platform_probe?.search_available === false && (
              <div className="notice warn">
                检索服务未就绪，所以这里的分平台状态只是「未探测」，不是「空白阵地」：
                {diagnosis.platform_probe.search_error || "未配置可用的搜索服务（可启动本地搜索服务或用浏览器助手补抓）"}
              </div>
            )}
            <div className="grid3" style={{ gap: 12 }}>
              {orderedPlatforms.slice(0, 12).map((p) => {
                // 只在后端真的给了分数时才画分数；没探测就没有分数，不编造
                const sc = typeof p.score === "number" ? p.score : null;
                return (
                  <div
                    key={p.key}
                    className="step-box"
                    style={{
                      cursor: "pointer",
                      borderColor: p.detected ? "#BCE3D3" : sc === null ? "var(--line)" : p.category === "ai" ? "var(--line)" : "#F3E5C8",
                      background: p.detected ? "#F6FCF9" : "#fff",
                    }}
                    onClick={() => onJump("audit", { focusPlatform: p.key })}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong style={{ fontSize: 13 }}>{p.name}</strong>
                      <span className={`tag ${sc !== null ? (p.detected ? "ok" : "warn") : "neutral"}`}>
                        {sc !== null
                          ? `${Math.round(sc)}分`
                          : p.category === "ai" ? "待实测" : p.detected ? "已检出" : "未探测"}
                      </span>
                    </div>
                    {sc !== null ? (
                      <div className="track" style={{ height: 6, margin: "8px 0 6px" }}>
                        <i style={{ width: `${Math.max(8, Math.min(100, sc))}%`, background: p.detected ? "var(--ok)" : "var(--warn)" }} />
                      </div>
                    ) : (
                      <div style={{ fontSize: 12, color: "var(--t3)", margin: "8px 0 6px" }}>— 本轮没有给出分数</div>
                    )}
                    <div style={{ fontSize: 12, color: "var(--t3)" }}>
                      {p.detected ? `已检出 ${p.hit_count} 条公开收录` : p.status_label}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* 右侧：同行曝光对比 + 蓝海快报 */}
        <div className="col">
          <div className="card">
            <div className="card-head">
              <div>
                <h2>我方 vs 真实抢单同行对比</h2>
                <p className="sub">优先展示 AI 实测推荐率，无实测时展示公开收录检出</p>
              </div>
              <button className="btn sm ghost" onClick={() => onJump("competitors")}>去拆解 →</button>
            </div>
            {(oaHome?.competitor_bars?.length ?? 0) > 0 ? (
              oaHome!.competitor_bars.slice(0, 6).map((bar) => (
                <div key={bar.entity_id} className="bar-row" style={{ cursor: "pointer" }} onClick={() => onJump("competitors")}>
                  <span title={bar.entity_name}>{bar.entity_name.slice(0, 8)}</span>
                  <div className="track">
                    <i
                      style={{
                        width: `${Math.max(8, Math.min(100, bar.mention_pct))}%`,
                        background: bar.role === "self" ? "var(--brand)" : "var(--c-comp)",
                      }}
                    />
                  </div>
                  <span style={{ color: bar.role === "self" ? "var(--brand)" : "var(--t3)" }}>
                    提及 {bar.mention_pct}%
                  </span>
                </div>
              ))
            ) : competitors.length === 0 ? (
              <div className="notice info">暂未识别到同行对比数据，点击右上角「一键刷新全网深度采集」即可抓取。</div>
            ) : (
              competitors.slice(0, 5).map((c) => (
                <div key={c.name} className="bar-row" style={{ cursor: "pointer" }} onClick={() => onJump("competitors")}>
                  <span title={c.name}>{c.name.slice(0, 8)}</span>
                  <div className="track">
                    <i style={{ width: `${Math.min(100, Math.max(22, c.appear_count * 25))}%`, background: "var(--c-comp)" }} />
                  </div>
                  <span style={{ color: "var(--t3)" }}>检出 {c.appear_count} 次</span>
                </div>
              ))
            )}
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <h2>本周高潜市场空白机会快报</h2>
                <p className="sub">综合参考同行竞争度、搜索命中与企业资质匹配度排序，非市场规模统计</p>
              </div>
              <button className="btn sm ghost" onClick={() => onJump("radar")}>全部空白机会 →</button>
            </div>
            {blueOcean.length === 0 ? (
              <div className="notice info">
                本轮诊断未取到公开检索信号，暂无候选方向；可在「4. 市场空白机会」先拉取行业信号，或改用付费实测通道补充数据。
              </div>
            ) : (
              blueOcean.slice(0, 3).map((b, i) => (
                <div key={i} className="step-box" style={{ marginBottom: 10, cursor: "pointer" }} onClick={() => onJump("radar")}>
                  <h4>{b.product} ｜ {b.direction}（匹配推荐 {b.opportunity_score} 分）</h4>
                  <p>{b.evidence_note}</p>
                  <p>{b.why_fit}</p>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
