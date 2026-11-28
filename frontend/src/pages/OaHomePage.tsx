import React, { useEffect, useState } from "react";
import type { NavKey, ViewMode } from "../config/navigationConfig";
import type { OaHomeData } from "../services/reportApi";
import type { WorkspaceItem } from "../services/workspaceApi";

interface OaHomePageProps {
  workspace: WorkspaceItem | null;
  oaHome: OaHomeData | null;
  onNavigate: (key: NavKey) => void;
  onSwitchMode: (mode: ViewMode) => void;
  onOpenQuickDiag: () => void;
}

export const OaHomePage: React.FC<OaHomePageProps> = ({
  workspace,
  oaHome,
  onNavigate,
  onSwitchMode,
  onOpenQuickDiag,
}) => {
  const [checkedIds, setCheckedIds] = useState<Record<string, boolean>>({});

  useEffect(() => {
    const initial: Record<string, boolean> = {};
    for (const td of oaHome?.weekly_todos ?? []) {
      initial[td.id] = td.done;
    }
    setCheckedIds(initial);
  }, [oaHome]);

  if (!workspace) {
    return (
      <section className="geo-card">
        <div className="card-head">
          <div>
            <h2>欢迎使用工业 B2B 全渠道获客与 AI 增长工作台</h2>
            <p className="sub">当前尚未选择服务企业工作区，请点击右上角「一键企业诊断」或前往超管后台新建企业档案。</p>
          </div>
          <button type="button" className="geo-btn primary" onClick={onOpenQuickDiag}>
            ⚡ 立即新建企业并诊断
          </button>
        </div>
      </section>
    );
  }

  const todos = oaHome?.weekly_todos ?? [];
  const doneCount = todos.filter((t) => checkedIds[t.id] ?? t.done).length;
  const totalCount = todos.length || 1;
  const progressPct = Math.round((doneCount / totalCount) * 100);

  const channelHealth = oaHome?.channel_health ?? [];
  const scoredChannels = channelHealth.filter((c) => c.score !== null);
  const avgScore =
    scoredChannels.length > 0
      ? Math.round(scoredChannels.reduce((acc, c) => acc + (c.score ?? 0), 0) / scoredChannels.length)
      : null;

  const compBars = oaHome?.competitor_bars ?? [];
  const maxBarPct = Math.max(...compBars.map((b) => Math.max(b.recommendation_pct, b.mention_pct)), 10);

  const expiringSoon = oaHome?.expiry_alerts?.expiring_soon ?? [];
  const opportunities = oaHome?.recent_opportunities ?? [];

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="eyebrow">00 战略总览 · 每日 OA 协同作战桌</div>
          <h1>{workspace.name} · 本周增单作战总盘</h1>
          <p className="lede">
            已开启 <b>{oaHome?.enabled_channels?.length ?? 9}</b> 项全渠道模块 · 先处理紧急错参排雷与证书预警，再推进内容智造与子站收录。
          </p>
        </div>
        <div className="actions">
          <button type="button" className="geo-btn" onClick={() => onSwitchMode("boss")}>
            📊 查看给老板看的体检沙盘
          </button>
          <button type="button" className="geo-btn primary" onClick={() => onNavigate("audit")}>
            ⚡ 一键全渠道体检
          </button>
        </div>
      </div>

      {/* 1. 本周智能增单待办工单 */}
      <section className="geo-card" style={{ marginBottom: 20, borderTop: "3px solid var(--brand)" }}>
        <div className="card-head">
          <div>
            <h2>📋 本周智能增单待办工单（已完成 {doneCount}/{todos.length}）</h2>
            <p className="sub">系统根据当前企业的真实体检、错参排雷与转化数据自动生成，打勾留痕即可协同推进。</p>
          </div>
          <div style={{ minWidth: 180 }}>
            <div className="track">
              <i style={{ width: `${progressPct}%`, background: "var(--ok)" }} />
            </div>
            <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 4, textAlign: "right" }}>
              本周执行进度 {progressPct}%
            </div>
          </div>
        </div>

        {todos.length === 0 ? (
          <div className="notice-box">正在同步当前企业真实业务状态，请点击下方入口开始工作。</div>
        ) : (
          <div>
            {todos.map((td) => {
              const isDone = checkedIds[td.id] ?? td.done;
              const prioTag =
                td.priority === "紧急" ? "danger" : td.priority === "本周必做" ? "brand" : "ok";
              return (
                <div key={td.id} className={`oa-todo-item ${isDone ? "done" : ""}`}>
                  <input
                    type="checkbox"
                    checked={isDone}
                    onChange={() => setCheckedIds((prev) => ({ ...prev, [td.id]: !isDone }))}
                    style={{ width: 18, height: 18, marginTop: 3, accentColor: "var(--ok)", cursor: "pointer" }}
                  />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", fontWeight: 700 }}>
                      <span className={`geo-tag ${prioTag}`}>{td.priority}</span>
                      <span style={{ textDecoration: isDone ? "line-through" : "none" }}>{td.title}</span>
                      {isDone && <span className="geo-tag ok">已打卡留痕</span>}
                    </div>
                    <div style={{ fontSize: 13, color: "var(--t2)", marginTop: 4 }}>{td.description}</div>
                  </div>
                  <button
                    type="button"
                    className={`geo-btn sm ${isDone ? "" : "primary"}`}
                    onClick={() => onNavigate((td.target_page as NavKey) || "home")}
                  >
                    去处理 →
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <div className="dash">
        <div className="col-stack">
          {/* 2. 已启用全渠道健康度总盘 */}
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>🌐 已启用全渠道健康度总盘（综合 {avgScore !== null ? `${avgScore} 分` : "待体检"}）</h2>
                <p className="sub">仅展示超管后台为本企业开启的渠道模块，未开启渠道自动隐藏。</p>
              </div>
              <button type="button" className="geo-btn sm" onClick={() => onNavigate("audit")}>
                去全渠道体检 →
              </button>
            </div>
            <div
              style={{
                display: "grid",
                gridTemplateColumns: "repeat(auto-fill, minmax(190px, 1fr))",
                gap: 12,
              }}
            >
              {channelHealth.map((ch) => {
                const cls =
                  ch.score === null ? "neutral" : ch.score >= 75 ? "ok" : ch.score >= 55 ? "warn" : "danger";
                return (
                  <div
                    key={ch.channel_id}
                    onClick={() => onNavigate((ch.fix_page as NavKey) || "audit")}
                    style={{
                      border: "1px solid var(--line)",
                      borderRadius: 10,
                      padding: 12,
                      background: "var(--card-sub)",
                      cursor: "pointer",
                    }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontWeight: 700, fontSize: 13 }}>
                      <span>{ch.channel_name}</span>
                      <span className={`geo-tag ${cls}`}>{ch.score !== null ? `${ch.score}分` : "待测"}</span>
                    </div>
                    <div className="track" style={{ margin: "8px 0 6px", height: 7 }}>
                      <i
                        style={{
                          width: `${ch.score ?? 12}%`,
                          background: cls === "neutral" ? "var(--line-strong)" : `var(--${cls})`,
                        }}
                      />
                    </div>
                    <div style={{ fontSize: 12, color: "var(--t3)" }}>
                      {ch.status_label}
                      {ch.issue_count > 0 ? ` · ${ch.issue_count}项待改` : ""}
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          {/* 3. 我方 vs 同行抢单对比 */}
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>⚔️ 我方 vs 核心同行 AI 抢单推荐对比</h2>
                <p className="sub">按同一批采购找厂问题实测，对比各家被 AI 优先点名推荐的占比。</p>
              </div>
              <button type="button" className="geo-btn sm" onClick={() => onNavigate("competitors")}>
                去扒同行底牌 →
              </button>
            </div>
            {compBars.length === 0 ? (
              <div className="notice-box">
                尚未完成 AI 摸底实测。请前往「AI 监测与错参排雷」发起一次实测后自动展示我方与同行抢单比例。
              </div>
            ) : (
              <div>
                {compBars.map((row) => (
                  <div key={row.entity_id} className="bar-row">
                    <div style={{ fontWeight: row.role === "self" ? 700 : 600, color: row.role === "self" ? "var(--brand)" : "var(--t1)" }}>
                      {row.entity_name} {row.role === "self" ? "（我方）" : ""}
                    </div>
                    <div className="track" style={{ height: 12 }}>
                      <i
                        style={{
                          width: `${Math.max(4, Math.round((row.recommendation_pct / maxBarPct) * 100))}%`,
                          background: row.role === "self" ? "var(--brand)" : "#94a3b8",
                        }}
                      />
                    </div>
                    <div className="bar-val">{row.recommendation_pct}%</div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        <div className="col-stack">
          {/* 4. 资质到期预警 */}
          <section className="geo-card" style={{ borderLeft: "4px solid var(--warn)" }}>
            <div className="card-head">
              <div>
                <h2>🛡️ 资质证书到期预警</h2>
                <p className="sub">到期前未续期将自动停止在内容生成中引用</p>
              </div>
              <span className={`geo-tag ${expiringSoon.length > 0 ? "warn" : "ok"}`}>
                {expiringSoon.length > 0 ? `${expiringSoon.length} 项即将到期` : "资质有效"}
              </span>
            </div>
            {expiringSoon.length === 0 ? (
              <p style={{ fontSize: 13, color: "var(--t2)", margin: "0 0 12px" }}>
                当前已核验事实卡（{oaHome?.verified_fact_count ?? 0} 条）均在有效期内。
              </p>
            ) : (
              expiringSoon.slice(0, 3).map((item) => (
                <div key={item.id} style={{ padding: "8px 0", borderBottom: "1px solid var(--line)", fontSize: 13 }}>
                  <b>{item.subject} · {item.attribute}</b>
                  <div style={{ color: "var(--warn)" }}>剩余 {item.days_left} 天（到期：{item.expires_at}）</div>
                </div>
              ))
            )}
            <button type="button" className="geo-btn sm primary" style={{ marginTop: 10 }} onClick={() => onNavigate("brain")}>
              去企业大脑维护资质 →
            </button>
          </section>

          {/* 5. 本周行业新商机快报 */}
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>📡 本周行业新商机快报</h2>
                <p className="sub">全网政策、专利与下游扩产信号匹配</p>
              </div>
              <button type="button" className="geo-btn sm" onClick={() => onNavigate("radar")}>
                全部雷达 →
              </button>
            </div>
            {opportunities.length === 0 ? (
              <p style={{ fontSize: 13, color: "var(--t2)", margin: 0 }}>
                暂未抓取高潜增量机会卡，点击右上角进入「行情与增量雷达」一键拉取全网信号。
              </p>
            ) : (
              opportunities.map((opp) => (
                <div
                  key={opp.id}
                  style={{
                    border: "1px solid var(--line)",
                    borderRadius: 8,
                    padding: 12,
                    marginBottom: 10,
                    background: "var(--card-sub)",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                    <span className="geo-tag brand">匹配度 {opp.total_score}%</span>
                    <span className="geo-tag ok">{opp.time_window || "建议关注"}</span>
                  </div>
                  <div style={{ fontWeight: 700, fontSize: 14 }}>{opp.title}</div>
                </div>
              ))
            )}
          </section>
        </div>
      </div>
    </div>
  );
};
