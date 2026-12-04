import React, { useEffect, useState } from "react";
import { CompetitorThreeTierPanel } from "../components/CompetitorThreeTierPanel";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";
import {
  CompetitorMatrixData,
  CompetitorPageDissection,
  addCompetitorWatch,
  deleteCompetitorWatch,
  dissectCompetitorPageApi,
  fetchCompetitorMatrix,
  fetchCompetitorWatches,
  syncCompetitorWatchesApi,
} from "../services/workbenchApi";
import type { SharedPageProps } from "./types";

export const CompetitorsPage: React.FC<SharedPageProps & { initialUrl?: string }> = ({
  workspace,
  initialUrl,
  onJump,
  onNotify,
}) => {
  const [matrix, setMatrix] = useState<CompetitorMatrixData | null>(null);
  const [questionOptions, setQuestionOptions] = useState<Array<{ id: string; text: string; is_branded?: boolean; has_answer_record?: boolean }>>([]);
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

  const [targetUrl, setTargetUrl] = useState(initialUrl || "");
  const [dissecting, setDissecting] = useState(false);
  const [dissection, setDissection] = useState<CompetitorPageDissection | null>(null);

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
        requestApiJson<Array<{ id: string; text: string; is_branded?: boolean; has_answer_record?: boolean }>>(
          API_ENDPOINTS.workspaceQuestions(workspace.id)
        ).catch(() => []),
      ]);
      setMatrix(m);
      setWatches(w || []);
      const nonBranded = (qs || []).filter((q) => !q.is_branded);
      setQuestionOptions(nonBranded);
      if (nonBranded.length > 0 && !nonBranded.some((q) => q.id === selectedQuestionId)) {
        const withAnswer = nonBranded.find((q) => q.has_answer_record);
        setSelectedQuestionId((withAnswer || nonBranded[0]).id);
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
      <div className="eyebrow">竞争对手分析 · 同题对标 + 客观实力对比 + 上榜原因拆解</div>
      <div className="page-head">
        <div>
          <h1>⚔️ 7. 竞争对手分析</h1>
          <p className="lede">
            对比同一采购问题下谁在霸榜、看清各同行 AI 推荐与搜索命中客观实力，并分析对手上榜原因与短板，生成针对性超越文章。
          </p>
        </div>
        <div className="actions">
          <button className="btn primary" onClick={() => onJump("monitor")}>
            🛡️ 去发起 AI 实测点亮竞品排名 →
          </button>
        </div>
      </div>

      <CompetitorThreeTierPanel
        workspaceId={workspace.id}
        onJumpContent={(topic, weakness) => onJump("content", { topic, weakness })}
        onJumpBrain={() => onJump("brain")}
        onNotify={onNotify}
      />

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
                {q.has_answer_record ? "● " : "○ "}{q.text}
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
            <b>该问题尚未采集到 AI 实测回答。</b>下拉框中「●」标记的是已有实测数据的问题，可切换查看；或点击下方按钮前往「04 AI 监测与排雷」发起真实联网实测。
            <div style={{ marginTop: 10 }}>
              <button className="btn sm primary" onClick={() => onJump("monitor")}>
                🚀 前往 04 页发起 AI 联网实测
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="card-head">
          <div>
            <h2>《同行客观实力对比》（AI 实测自动采集）</h2>
            <p className="sub">以下数据全部来自系统自动采集，无需手动填写：谁被 AI 推荐得多、谁搜索命中高、谁覆盖平台广，一眼看清谁在抢单</p>
          </div>
        </div>
        {matrix && matrix.rows.length > 0 ? (
          <div style={{ overflowX: "auto" }}>
            <table className="tbl">
              <thead>
                <tr>
                  <th>企业名称 & 官网</th>
                  <th>AI 被推荐次数</th>
                  <th>搜索前排命中</th>
                  <th>覆盖平台数</th>
                  <th>抢单威胁度</th>
                </tr>
              </thead>
              <tbody>
                {matrix.rows.map((r) => {
                  const aiRec = r.objective_metrics.ai_recommended_count || 0;
                  const searchHit = r.objective_metrics.search_top_hits || 0;
                  const covered = r.objective_metrics.covered_platforms || 0;
                  const threat =
                    r.role === "self"
                      ? null
                      : aiRec >= 3 || searchHit >= 5
                      ? { label: "高", cls: "danger" }
                      : aiRec >= 1 || searchHit >= 1
                      ? { label: "中", cls: "warn" }
                      : { label: "低", cls: "neutral" };
                  return (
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
                      <td style={{ textAlign: "center" }}>
                        <b style={{ fontSize: 16, color: aiRec > 0 ? "var(--brand)" : "var(--t3)" }}>{aiRec}</b>
                        {r.role === "self" && aiRec === 0 && (
                          <div style={{ fontSize: 11, color: "var(--danger)" }}>尚未被 AI 推荐</div>
                        )}
                      </td>
                      <td style={{ textAlign: "center" }}>
                        <b style={{ fontSize: 16, color: searchHit > 0 ? "var(--brand)" : "var(--t3)" }}>{searchHit}</b>
                      </td>
                      <td style={{ textAlign: "center" }}>
                        <b style={{ fontSize: 16 }}>{covered}</b>
                      </td>
                      <td style={{ textAlign: "center" }}>
                        {threat ? (
                          <span className={`tag ${threat.cls}`}>{threat.label}威胁</span>
                        ) : (
                          <span className="tag brand">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="notice info">暂未发现同行数据。</div>
        )}
      </div>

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
            {dissecting ? "正在分析原因..." : "🔍 分析对手上榜原因"}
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
                    topic: `${dissection.title || "同行热门主题"}（超越版）`,
                    weakness: dissection.blind_spots.join("；"),
                  })
                }
              >
                🚀 生成针对性超越文章 →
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
          <button className="btn primary" type="submit">+ 加入监控</button>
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
                  <td><b>{String(w.entity_name || "")}</b></td>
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
    </div>
  );
};
