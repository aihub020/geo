import React, { useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { WorkspaceItem } from "../services/workspaceApi";
import { FullDiagnosisSummary } from "../services/workbenchApi";

interface BossReportViewProps {
  workspace: WorkspaceItem;
  diagnosis: FullDiagnosisSummary | null;
  onJumpToPage: (page: "home" | "brain" | "audit" | "competitors" | "content" | "results") => void;
}

export const BossReportView: React.FC<BossReportViewProps> = ({
  workspace,
  diagnosis,
  onJumpToPage,
}) => {
  const [viewTab, setViewTab] = useState<"desktop" | "phone">("desktop");
  const platforms = diagnosis?.platform_probe?.platforms || [];
  const coveredCount = diagnosis?.platform_probe?.covered_count ?? 0;
  const totalProbed = diagnosis?.platform_probe?.total_probed ?? 0;
  const blankPlatforms = platforms.filter((p) => !p.detected && p.category !== "ai");
  const competitors = diagnosis?.competitors || [];
  const blueOcean = diagnosis?.blue_ocean_cards || [];

  const healthScore =
    totalProbed > 0 ? Math.min(96, Math.round((coveredCount / Math.max(totalProbed, 1)) * 100 + 20)) : 52;

  return (
    <div className="fade-in">
      <div className="eyebrow">客户老板专属汇报视角 · 30 秒看懂丢单原因与落地方案</div>
      <div className="page-head">
        <div>
          <h1>📊 {workspace.name} · 全网 AI 获客深度诊断书</h1>
          <p className="lede">
            本报告所有数据均来自免费公开网页深爬与全网平台真实收录探测，点击任意模块可直接切回实操台逐条解决。
          </p>
        </div>
        <div className="actions">
          <div className="mode-switcher">
            <button
              className={`mode-btn ${viewTab === "desktop" ? "active" : ""}`}
              onClick={() => setViewTab("desktop")}
            >
              💻 桌面 3 屏夺单沙盘
            </button>
            <button
              className={`mode-btn ${viewTab === "phone" ? "active" : ""}`}
              onClick={() => setViewTab("phone")}
            >
              📱 微信 1 页破冰简报
            </button>
          </div>
          <a
            className="btn primary"
            href={API_ENDPOINTS.workspacePresalesDiagnosisHtml(workspace.id)}
            target="_blank"
            rel="noreferrer"
          >
            🖨️ 导出独立打印版 PDF / HTML
          </a>
        </div>
      </div>

      {viewTab === "desktop" ? (
        <div className="col">
          {/* 第 1 屏：总览与核心丢单诊断 */}
          <div className="card">
            <div className="card-head">
              <div>
                <h2>第一屏：全网获客健康总览（为什么客户问 AI 时订单流向了同行？）</h2>
                <p className="sub">点击下方任意卡片，立即跳转对应实操台着手整改</p>
              </div>
              <span className="tag brand">全网覆盖健康分：{healthScore} 分</span>
            </div>
            <div className="grid4">
              <div className="kpi" style={{ cursor: "pointer" }} onClick={() => onJumpToPage("brain")}>
                <div className="kpi-label">官网深爬已提取资料</div>
                <div className="kpi-val">{diagnosis?.stats?.facts_created ?? 0}</div>
                <div className="kpi-sub">深爬 {diagnosis?.stats?.crawled_pages ?? 0} 个核心内页 → 点击核改</div>
              </div>
              <div className="kpi ok" style={{ cursor: "pointer" }} onClick={() => onJumpToPage("audit")}>
                <div className="kpi-label">全网已覆盖阵地</div>
                <div className="kpi-val">
                  {coveredCount}
                  <small>/ {totalProbed}</small>
                </div>
                <div className="kpi-sub">空白待补位 {blankPlatforms.length} 个 → 去阵地体检</div>
              </div>
              <div className="kpi danger" style={{ cursor: "pointer" }} onClick={() => onJumpToPage("competitors")}>
                <div className="kpi-label">已识别真实抢单同行</div>
                <div className="kpi-val">{competitors.length}</div>
                <div className="kpi-sub">已拆解对手网页盲区 → 去扒皮反超</div>
              </div>
              <div className="kpi warn" style={{ cursor: "pointer" }} onClick={() => onJumpToPage("content")}>
                <div className="kpi-label">高意向蓝海切入方向</div>
                <div className="kpi-val">{blueOcean.length}</div>
                <div className="kpi-sub">避开低价红海 → 去批量生成专业稿</div>
              </div>
            </div>
          </div>

          {/* 第 2 屏：全网高权阵地空白清单 + 真实同行对比 */}
          <div className="grid2">
            <div className="card">
              <div className="card-head">
                <div>
                  <h2>第二屏：急需补位的免费高权空白阵地</h2>
                  <p className="sub">采购商与主流 AI 高频抓取但贵司当前为空白的平台</p>
                </div>
                <button className="btn sm ghost" onClick={() => onJumpToPage("audit")}>
                  查看全部体检 →
                </button>
              </div>
              {blankPlatforms.slice(0, 6).map((p) => (
                <div key={p.key} className="todo-item">
                  <div className="todo-body">
                    <div className="todo-title">
                      <span>{p.name}</span>
                      <span className="tag warn">{p.cost_tag || "空白待布局"}</span>
                    </div>
                    <div className="todo-desc">{p.diag_card.prescription}</div>
                  </div>
                  <button className="btn sm" onClick={() => onJumpToPage("content")}>
                    去写稿 →
                  </button>
                </div>
              ))}
              {blankPlatforms.length === 0 && (
                <div className="notice ok">核心公开平台已基本覆盖，建议持续输出参数对比与案例内容巩固排名！</div>
              )}
            </div>

            <div className="card">
              <div className="card-head">
                <div>
                  <h2>真实抢单同行与反超突破口</h2>
                  <p className="sub">从全网真实搜索与同品类前排自动挖掘的竞争对手</p>
                </div>
                <button className="btn sm ghost" onClick={() => onJumpToPage("competitors")}>
                  进入同行拆解台 →
                </button>
              </div>
              {competitors.length === 0 ? (
                <div className="notice info">
                  暂未检出高度垄断同行，说明贵司主营细分词仍处于蓝海空白窗口，先发声即可抢占 AI 首推位！
                </div>
              ) : (
                competitors.slice(0, 5).map((c) => (
                  <div key={c.name} className="todo-item">
                    <div className="todo-body">
                      <div className="todo-title">
                        <span>{c.name}</span>
                        <span className="tag danger">高频检出 {c.appear_count} 次</span>
                      </div>
                      <div className="todo-desc">
                        {c.page_dissection?.blind_spots?.[0] || "可一键扒皮对手官网与高排名文章，针对性写出更全的参数对比稿反超。"}
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* 第 3 屏：30 天高毛利蓝海突围路线图 */}
          <div className="card">
            <div className="card-head">
              <div>
                <h2>第三屏：高毛利蓝海突围与 30 天落地执行路线</h2>
                <p className="sub">基于真实市场信号、同行空白度与贵司已提取资质参数动态生成</p>
              </div>
              <button className="btn primary" onClick={() => onJumpToPage("content")}>
                🚀 立即进入内容生产车间落地
              </button>
            </div>
            <div className="grid3">
              {blueOcean.map((b, idx) => (
                <div key={idx} className="step-box">
                  <h4>
                    机会 #{idx + 1} · {b.margin_level}
                  </h4>
                  <p style={{ fontWeight: 700, color: "var(--t1)", marginBottom: 6 }}>{b.niche}</p>
                  <p>{b.why_fit}</p>
                  <p style={{ marginTop: 8, color: "var(--brand)" }}>
                    <b>第一步：</b>
                    {b.first_step}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>
      ) : (
        /* 手机微信 1 页竖屏破冰简报 */
        <div className="phone-frame">
          <div className="phone-notch">
            <span>09:41</span>
            <span>微信破冰简报 · 30秒速览</span>
            <span>5G 100%</span>
          </div>
          <div className="wx-head">
            <span>← {workspace.name} · AI 获客快报</span>
            <span>···</span>
          </div>
          <div className="phone-body">
            <div
              style={{
                background: "linear-gradient(135deg,#1B4D8F,#3B72D9)",
                color: "#fff",
                borderRadius: 12,
                padding: 16,
                marginBottom: 12,
              }}
            >
              <div style={{ fontSize: 12, opacity: 0.9 }}>全网 AI 获客快速体检</div>
              <div style={{ fontSize: 20, fontWeight: 700, marginTop: 4 }}>{workspace.name}</div>
              <div style={{ display: "flex", gap: 14, marginTop: 12, fontSize: 13 }}>
                <div>
                  <div style={{ opacity: 0.85, fontSize: 11 }}>健康总分</div>
                  <div style={{ fontSize: 22, fontWeight: 800 }}>{healthScore}</div>
                </div>
                <div>
                  <div style={{ opacity: 0.85, fontSize: 11 }}>空白高权平台</div>
                  <div style={{ fontSize: 22, fontWeight: 800 }}>{blankPlatforms.length} 个</div>
                </div>
                <div>
                  <div style={{ opacity: 0.85, fontSize: 11 }}>识别抢单同行</div>
                  <div style={{ fontSize: 22, fontWeight: 800 }}>{competitors.length} 家</div>
                </div>
              </div>
            </div>

            <div className="card" style={{ padding: 14, marginBottom: 10 }}>
              <div style={{ fontWeight: 700, marginBottom: 6 }}>🚨 最耽误拿单的 3 处缺口</div>
              {blankPlatforms.slice(0, 3).map((p) => (
                <div key={p.key} style={{ fontSize: 13, marginBottom: 6, color: "var(--t2)" }}>
                  • <b>{p.name}</b>：暂未检出官方内容，建议优先补齐纯文字参数与案例。
                </div>
              ))}
            </div>

            <div className="card" style={{ padding: 14 }}>
              <div style={{ fontWeight: 700, marginBottom: 6 }}>💡 推荐立刻启动的蓝海切入点</div>
              {blueOcean.slice(0, 2).map((b, i) => (
                <div key={i} style={{ fontSize: 13, marginBottom: 8, color: "var(--t2)" }}>
                  <b>{b.niche}</b>
                  <div style={{ fontSize: 12, color: "var(--brand)", marginTop: 2 }}>{b.first_step}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
