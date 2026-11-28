import React, { useState } from "react";
import { Button, Empty, Tag, message } from "antd";
import { CHANNEL_CATALOG, type ViewMode } from "../config/navigationConfig";
import type { AuditOverviewResult } from "../services/auditApi";
import type { HallucinationRiskItem } from "../services/judgeApi";
import type { QuestionItem } from "../services/questionApi";
import {
  exportVisibilityReport,
  exportWechatIcebreaker,
  type MetricsOverviewResult,
  type OaHomeData,
} from "../services/reportApi";
import type { RunDetailResult } from "../services/runApi";
import type { WorkspaceItem } from "../services/workspaceApi";

interface BossReportPageProps {
  workspace: WorkspaceItem | null;
  oaHome: OaHomeData | null;
  overview: MetricsOverviewResult | null;
  runDetail: RunDetailResult | null;
  audits: AuditOverviewResult | null;
  hallucinations: HallucinationRiskItem[];
  questions: QuestionItem[];
  onSwitchMode: (mode: ViewMode) => void;
}

export const BossReportPage: React.FC<BossReportPageProps> = ({
  workspace,
  oaHome,
  overview,
  runDetail,
  audits,
  hallucinations,
  questions,
  onSwitchMode,
}) => {
  const [format, setFormat] = useState<"desktop" | "mobile">("desktop");
  const [exporting, setExporting] = useState(false);

  if (!workspace) {
    return (
      <section className="geo-card">
        <Empty description="请先选择一家服务企业工作区" />
      </section>
    );
  }

  const enabledIds = oaHome?.enabled_channels ?? CHANNEL_CATALOG.map((c) => c.id);
  const enabledNames = new Set(
    CHANNEL_CATALOG.filter((c) => enabledIds.includes(c.id)).map((c) => c.name)
  );
  const compBars = oaHome?.competitor_bars ?? [];
  const selfBar = compBars.find((b) => b.role === "self");
  const topComp = compBars
    .filter((b) => b.role === "competitor")
    .sort((a, b) => b.recommendation_pct - a.recommendation_pct)[0];

  const sampleAnswers = (runDetail?.answer_records ?? []).slice(0, 2);
  const auditDimensions = (audits?.dimension_summary ?? []).filter((d) => {
    const matched = CHANNEL_CATALOG.find((c) => c.auditDimension === d.dimension);
    return !matched || enabledIds.includes(matched.id);
  });

  const blueOceanQs = questions.filter((q) => q.quadrant === "blue_ocean").slice(0, 4);
  const stealQs = questions.filter((q) => q.quadrant === "competitor_steal").slice(0, 4);

  const handleExportDeep = async () => {
    setExporting(true);
    try {
      const res = await exportVisibilityReport(workspace.id, {
        report_tier: "deep",
        export_pdf: true,
      });
      const blob = new Blob([res.html_content], { type: "text/html;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = res.filename.replace(/\.pdf$/i, ".html");
      a.click();
      URL.revokeObjectURL(url);
      message.success("已生成并下载深度体检报告！");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出深度报告失败");
    } finally {
      setExporting(false);
    }
  };

  const handleExportWechat = async () => {
    setExporting(true);
    try {
      const res = await exportWechatIcebreaker(workspace.id);
      const blob = new Blob([res.html_content], { type: "text/html;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${workspace.name}-微信1页破冰简报.html`;
      a.click();
      URL.revokeObjectURL(url);
      message.success("已生成并下载《微信 1 页竖屏破冰简报》！");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出微信破冰简报失败");
    } finally {
      setExporting(false);
    }
  };

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="eyebrow">老板决策汇报沙盘 · 零黑话直观呈现</div>
          <h1>{workspace.name} · 全渠道与 AI 抢单深度体检报告</h1>
          <p className="lede">
            当前已按本企业启用的 {enabledNames.size} 项渠道生成实时汇报视图，支持切换桌面 3 屏沙盘与手机微信 1 页简报。
          </p>
        </div>
        <div className="actions">
          <div className="mode-switcher">
            <button
              type="button"
              className={`mode-btn ${format === "desktop" ? "active" : ""}`}
              onClick={() => setFormat("desktop")}
            >
              💻 3 屏深度体检沙盘
            </button>
            <button
              type="button"
              className={`mode-btn ${format === "mobile" ? "active" : ""}`}
              onClick={() => setFormat("mobile")}
            >
              📱 微信 1 页竖屏破冰简报
            </button>
          </div>
          <Button
            type="primary"
            loading={exporting}
            onClick={() => void (format === "desktop" ? handleExportDeep() : handleExportWechat())}
          >
            ⬇️ 导出当前版本报告
          </Button>
          <button type="button" className="geo-btn" onClick={() => onSwitchMode("oa")}>
            ← 返回 OA 前台
          </button>
        </div>
      </div>

      {format === "desktop" ? (
        <div className="col-stack">
          {/* 第 1 屏：抢单实况还原 */}
          <section className="geo-card" style={{ borderTop: "4px solid var(--danger)" }}>
            <div className="card-head">
              <div>
                <Tag color="red">第 1 屏 · 抢单实况还原</Tag>
                <h2 style={{ marginTop: 8 }}>真实买家向 AI 提问找源头厂家时，谁在抢走贵司的订单？</h2>
              </div>
            </div>
            <div
              style={{
                background: "var(--danger-soft)",
                border: "1px solid #f2c8c4",
                borderRadius: 12,
                padding: "16px 20px",
                marginBottom: 16,
                fontSize: 18,
                fontWeight: 700,
                color: "var(--danger)",
              }}
            >
              {overview?.self_metrics?.sample_count
                ? `实测 ${overview.self_metrics.question_count} 个真实采购问题：同行「${
                    topComp?.entity_name ?? "主要竞品"
                  }」优先推荐占比达 ${topComp?.recommendation_pct ?? 0}%，贵司仅 ${
                    selfBar?.recommendation_pct ?? 0
                  }%！`
                : "尚未完成实测批次，请先前往 OA 前台「AI 监测与错参排雷」发起摸底采样。"}
            </div>
            {sampleAnswers.length > 0 && (
              <div className="split-2">
                {sampleAnswers.map((ans) => (
                  <div
                    key={ans.id}
                    style={{
                      border: "1px solid var(--line)",
                      borderRadius: 10,
                      padding: 14,
                      background: "var(--card-sub)",
                    }}
                  >
                    <div style={{ fontWeight: 700, color: "var(--brand)", marginBottom: 6 }}>
                      💬 买家真问：{ans.question_text}
                    </div>
                    <div style={{ fontSize: 13, color: "var(--t2)", lineHeight: 1.65 }}>
                      {ans.answer_text.slice(0, 220)}
                      {ans.answer_text.length > 220 ? "..." : ""}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* 第 2 屏：全渠道隐身漏洞与 AI 错参警报 */}
          <section className="geo-card" style={{ borderTop: "4px solid var(--warn)" }}>
            <div className="card-head">
              <div>
                <Tag color="orange">第 2 屏 · 全渠道隐身漏洞与 AI 错参警报</Tag>
                <h2 style={{ marginTop: 8 }}>官网/B2B/自媒体到底卡在哪里？AI 有没有把贵司资质参数说错？</h2>
              </div>
            </div>
            {hallucinations.length > 0 ? (
              <div style={{ marginBottom: 16 }}>
                {hallucinations.slice(0, 2).map((h) => (
                  <div
                    key={h.answer_record_id}
                    style={{
                      border: "1px solid #f2c8c4",
                      background: "#fef8f8",
                      borderRadius: 10,
                      padding: 14,
                      marginBottom: 10,
                    }}
                  >
                    <div style={{ fontWeight: 700, color: "var(--danger)", marginBottom: 4 }}>
                      🚨 错参警报：{h.question_text}
                    </div>
                    <div style={{ fontSize: 13, color: "var(--t2)" }}>{h.answer_excerpt}</div>
                    <div style={{ fontSize: 12, color: "var(--danger)", marginTop: 4 }}>
                      祸首参考链接：{h.suspected_misleading_sources?.[0]?.raw_url || "待进一步追溯"}
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="notice-box" style={{ background: "var(--ok-soft)", borderColor: "#bce3d3" }}>
                当前未发现高危参数报错风险，建议持续扩大题库复核。
              </div>
            )}
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 12 }}>
              {auditDimensions.map((d) => (
                <div key={d.dimension} className="step-box">
                  <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700 }}>
                    <span>{d.dimension_label}</span>
                    <Tag color={d.latest_score != null && d.latest_score >= 70 ? "green" : "red"}>
                      {d.latest_score != null ? `${Math.round(d.latest_score)}分` : "未体检"}
                    </Tag>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 4 }}>
                    待整改硬伤：{d.issue_count} 项
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* 第 3 屏：高潜增量方向与 30 天定点反超清单 */}
          <section className="geo-card" style={{ borderTop: "4px solid var(--ok)" }}>
            <div className="card-head">
              <div>
                <Tag color="green">第 3 屏 · 高潜增量方向与 30 天定点反超清单</Tag>
                <h2 style={{ marginTop: 8 }}>接下来 30 天最容易抢下订单的发力方向</h2>
              </div>
            </div>
            <div className="split-2">
              <div className="step-box" style={{ background: "#f6fcf9", borderColor: "#bce3d3" }}>
                <h3 style={{ margin: "0 0 8px", fontSize: 15 }}>🟢 优先抢下的空白好词</h3>
                {blueOceanQs.length === 0 ? (
                  <div style={{ fontSize: 13, color: "var(--t3)" }}>请前往「AI 商机词库」完成四象限分类</div>
                ) : (
                  blueOceanQs.map((q) => (
                    <div key={q.id} style={{ fontSize: 13, marginBottom: 6 }}>
                      • {q.text}
                    </div>
                  ))
                )}
              </div>
              <div className="step-box" style={{ background: "#fff8f6", borderColor: "#f2c8c4" }}>
                <h3 style={{ margin: "0 0 8px", fontSize: 15 }}>🔴 必须虎口夺食的核心词</h3>
                {stealQs.length === 0 ? (
                  <div style={{ fontSize: 13, color: "var(--t3)" }}>暂无同行霸榜词记录</div>
                ) : (
                  stealQs.map((q) => (
                    <div key={q.id} style={{ fontSize: 13, marginBottom: 6 }}>
                      • {q.text}
                    </div>
                  ))
                )}
              </div>
            </div>
          </section>
        </div>
      ) : (
        <div className="phone-frame">
          <div className="phone-notch">
            <span>09:41</span>
            <span>5G</span>
          </div>
          <div className="wx-head">
            <span>← {workspace.name} · 破冰体检简报</span>
            <span>⋯</span>
          </div>
          <div className="phone-body">
            <div
              style={{
                background: "linear-gradient(135deg, #b43427, #d94a38)",
                color: "#fff",
                borderRadius: 12,
                padding: 16,
                marginBottom: 12,
              }}
            >
              <div style={{ fontSize: 12, opacity: 0.9, marginBottom: 4 }}>AI 找厂实况抢单预警</div>
              <div style={{ fontSize: 17, fontWeight: 700, lineHeight: 1.45 }}>
                同行「{topComp?.entity_name ?? "竞品"}」推荐占比 {topComp?.recommendation_pct ?? 0}%，贵司当前{" "}
                {selfBar?.recommendation_pct ?? 0}%！
              </div>
            </div>

            <div style={{ background: "#fff", borderRadius: 10, padding: 12, marginBottom: 10, border: "1px solid var(--line)" }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: "var(--danger)", marginBottom: 4 }}>
                🚨 错参排雷与渠道硬伤汇总
              </div>
              <div style={{ fontSize: 13, color: "var(--t2)" }}>
                发现 {hallucinations.length} 处 AI 报错/风险；已启用 {auditDimensions.length} 个渠道存在{" "}
                {auditDimensions.reduce((s, d) => s + d.issue_count, 0)} 项待补漏洞。
              </div>
            </div>

            <div style={{ background: "#fff", borderRadius: 10, padding: 12, border: "1px solid #bce3d3" }}>
              <div style={{ fontSize: 12, fontWeight: 700, color: "var(--ok)", marginBottom: 6 }}>
                🎯 最快可抢的空白商机词
              </div>
              {blueOceanQs.slice(0, 2).map((q) => (
                <div key={q.id} style={{ fontSize: 12, marginBottom: 4 }}>
                  🟢 {q.text}
                </div>
              ))}
              <button
                type="button"
                className="geo-btn sm primary"
                style={{ width: "100%", marginTop: 10 }}
                onClick={() => setFormat("desktop")}
              >
                展开查看完整 3 屏电脑版 →
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
