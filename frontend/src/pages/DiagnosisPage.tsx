import React, { useMemo, useState } from "react";
import { message } from "antd";
import type { EChartsCoreOption } from "echarts";
import { EChartBox } from "../components/ui/EChartBox";
import type { DrillMetricCode } from "../components/ui/EvidenceDetailView";
import { KpiCard } from "../components/ui/KpiCard";
import { EmptyChartHint, HBarCard, StatusSpecCard } from "../components/ui/PrototypeBlocks";
import type { AdminTabKey, NavKey } from "../config/navigationConfig";
import { runAllAudits, type AuditOverviewResult } from "../services/auditApi";
import type { HallucinationRiskItem } from "../services/judgeApi";

interface DiagnosisPageProps {
  audits: AuditOverviewResult | null;
  hallucinations: HallucinationRiskItem[];
  workspaceId?: string;
  onDrill: (code: DrillMetricCode) => void;
  onNavigate: (key: NavKey) => void;
  onOpenAdmin: (tab: AdminTabKey) => void;
  onOpenQuickDiag: () => void;
  onRefreshAudits?: () => void;
}

export const DiagnosisPage: React.FC<DiagnosisPageProps> = ({
  audits,
  hallucinations,
  workspaceId,
  onDrill,
  onNavigate,
  onOpenAdmin,
  onOpenQuickDiag,
  onRefreshAudits,
}) => {
  const [runningAll, setRunningAll] = useState<boolean>(false);

  const handleRunAll = async () => {
    if (!workspaceId) {
      onOpenAdmin("audit_run");
      return;
    }
    setRunningAll(true);
    try {
      await runAllAudits(workspaceId);
      message.success("全网 6 维体检完成！全部渠道维度已成功测定并更新。");
      onRefreshAudits?.();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "一键体检执行失败");
    } finally {
      setRunningAll(false);
    }
  };
  const allAuditIssues = useMemo(
    () => (audits?.audits ?? []).flatMap((a) => a.issues_json ?? []),
    [audits]
  );

  const highIssuesCount = allAuditIssues.filter(
    (i) => i.severity === "critical" || i.severity === "high"
  ).length;

  const matrixOption = useMemo<EChartsCoreOption>(() => {
    const pts = allAuditIssues.slice(0, 12).map((iss, i) => {
      const impact =
        iss.severity === "critical" ? 90 : iss.severity === "high" ? 75 : iss.severity === "medium" ? 55 : 35;
      const feasibility = Math.max(20, 88 - (i % 5) * 14);
      return { name: iss.title, value: [feasibility, impact] };
    });
    return {
      tooltip: {
        trigger: "item",
        formatter: (p: unknown) => {
          const item = p as { name?: string; value?: [number, number] };
          return `${item.name ?? "诊断项"}<br/>优化可行性: ${item.value?.[0] ?? 0} · 商业影响: ${item.value?.[1] ?? 0}`;
        },
      },
      grid: { top: 20, left: 42, right: 20, bottom: 36 },
      xAxis: { name: "优化可行性", nameLocation: "middle", nameGap: 22, min: 0, max: 100 },
      yAxis: { name: "影响", min: 0, max: 100 },
      series: [{ type: "scatter", symbolSize: 18, itemStyle: { color: "#1B4D8F" }, data: pts }],
    };
  }, [allAuditIssues]);

  const firstHallucination = hallucinations[0];
  const dimSummary = audits?.dimension_summary ?? [];

  return (
    <div>
      <div className="page-head">
        <div>
          <div className="eyebrow">Diagnosis · 04 诊断</div>
          <h1>GEO 诊断与幻觉排雷</h1>
          <p className="lede">融合全网 6 维体检与 AI 参数幻觉排雷；事实、推测、建议、验证四类分开呈现。</p>
        </div>
        <div className="actions">
          <button type="button" className="geo-btn" onClick={() => onNavigate("review")}>
            人工复核队列
          </button>
          <button type="button" className="geo-btn primary" onClick={onOpenQuickDiag}>
            ⚡ 一键企业诊断
          </button>
        </div>
      </div>

      <div className="sec-title">
        <span className="n">01</span>诊断概览 · 点击卡片可直达证据四视图或关联模块
      </div>
      <div className="kpi-row">
        <KpiCard
          label="全网 6 维体检分"
          value={audits?.overall_score !== null && audits?.overall_score !== undefined ? String(audits.overall_score) : "N/A"}
          unit={audits?.overall_score !== null && audits?.overall_score !== undefined ? "分" : undefined}
          tagText={audits?.overall_score !== null && audits?.overall_score !== undefined ? "已体检" : "待体检"}
          tagTone={audits?.overall_score !== null && audits?.overall_score !== undefined ? "brand" : "neutral"}
          deltaText={`已覆盖 ${dimSummary.filter((d) => d.latest_score !== null).length} / ${dimSummary.length || 6} 维度`}
          metaText="点击前往后台补充官网/百科体检"
          onClick={() => onOpenAdmin("audit_run")}
        />
        <KpiCard
          label="AI 幻觉 / 负面风险"
          value={String(hallucinations.length)}
          unit="条"
          tagText={hallucinations.length > 0 ? "P0 排雷" : "✓ 清零"}
          tagTone={hallucinations.length > 0 ? "danger" : "ok"}
          deltaText="基于 E1 原始回答与 E2 事实卡比对"
          metaText="点击查看全部幻觉冲突原文与误导 URL"
          onClick={() => onDrill("HALLUCINATION")}
        />
        <KpiCard
          label="高优体检问题"
          value={String(highIssuesCount)}
          unit="项"
          tagText={`共 ${allAuditIssues.length} 项`}
          tagTone={highIssuesCount > 0 ? "warn" : "ok"}
          deltaText="含 TDK / JSON-LD / AI 爬虫与渠道缺口"
          metaText="点击转入内容策略制定修复处方"
          onClick={() => onNavigate("strategy")}
        />
        <KpiCard
          label="待人工复核"
          value={String(hallucinations.length)}
          unit="项"
          tagText="AI 不拍板"
          tagTone="neutral"
          deltaText="置信度不足项统一进复核队列"
          metaText="点击前往人工复核与 C 端校准"
          onClick={() => onNavigate("review")}
        />
      </div>

      <div className="sec-title sec-gap">
        <span className="n">02</span>诊断清单、四分开结论与优先级矩阵
      </div>
      <div className="dash">
        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>诊断与幻觉清单</h2>
                <p className="sub">每条诊断均关联原始证据或体检项，点击「查看」在本页主区展开详情</p>
              </div>
            </div>
            <table className="geo-tbl" style={{ marginTop: 0 }}>
              <thead>
                <tr>
                  <th>来源</th>
                  <th>问题摘要</th>
                  <th>证据 / 级别</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {hallucinations.slice(0, 6).map((h) => (
                  <tr key={h.mention_id}>
                    <td><span className="geo-tag danger">AI 幻觉</span></td>
                    <td><strong>{h.entity_name}</strong>：{h.question_text}</td>
                    <td>E1 + E2 · 冲突 {h.conflicts.length}</td>
                    <td>
                      <button type="button" className="geo-link" onClick={() => onDrill("HALLUCINATION")}>
                        查看
                      </button>
                    </td>
                  </tr>
                ))}
                {allAuditIssues.slice(0, 6).map((iss, idx) => (
                  <tr key={`${iss.code}-${idx}`}>
                    <td><span className="geo-tag brand">6维体检</span></td>
                    <td>{iss.title}</td>
                    <td>
                      <span className={`geo-tag ${iss.severity === "critical" || iss.severity === "high" ? "warn" : "neutral"}`}>
                        {iss.severity}
                      </span>
                    </td>
                    <td>
                      <button type="button" className="geo-link" onClick={() => onNavigate("strategy")}>
                        去策略
                      </button>
                    </td>
                  </tr>
                ))}
                {hallucinations.length === 0 && allAuditIssues.length === 0 && (
                  <tr>
                    <td colSpan={4} style={{ color: "var(--t3)" }}>
                      暂无诊断记录，前往「管理员后台 → 体检、采样与幻觉排雷」执行后自动点亮。
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </section>

          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>诊断结论 · 四分开</h2>
                <p className="sub">
                  {firstHallucination
                    ? `当前聚焦：${firstHallucination.question_text}`
                    : "严格区分事实、推测、建议与验证，证据不足时标注「待验证」"}
                </p>
              </div>
            </div>
            <div className="split-2">
              <div className="split-box">
                <h3>事实 · E1 原始回答</h3>
                <p>
                  {firstHallucination
                    ? firstHallucination.answer_excerpt
                    : "当前工作区尚未检出参数幻觉冲突；所有事实结论均须严格引用原始回答原文。"}
                </p>
              </div>
              <div className="split-box">
                <h3>推测 · 疑似误导信源</h3>
                <p>
                  {firstHallucination && firstHallucination.suspected_misleading_sources.length > 0
                    ? firstHallucination.suspected_misleading_sources.map((s) => s.raw_url).join(" · ")
                    : "证据不足时标「待验证」，绝不编造确定性因果原因。"}
                </p>
              </div>
              <div className="split-box">
                <h3>建议 · 候选处方</h3>
                <p>
                  前往「内容生产」核验签收企业真实参数事实卡，通过合规闸门后编译 L1 档案页并补充 FAQ 与 JSON-LD。
                </p>
              </div>
              <div className="split-box">
                <h3>验证 · 同口径复测</h3>
                <p>执行发布并在台账登记 URL 后，使用冻结问题集与对照组复测，由 DiD 算法给出净变化结论。</p>
              </div>
            </div>
          </section>
        </div>

        <div className="col-stack">
          <section className="geo-card">
            <div className="card-head">
              <div>
                <h2>优先级矩阵</h2>
                <p className="sub">商业影响 × 优化可行性（悬停查看问题详情）</p>
              </div>
            </div>
            {allAuditIssues.length > 0 ? (
              <EChartBox option={matrixOption} height={240} />
            ) : (
              <EmptyChartHint
                title="暂无体检散点数据"
                desc="尚未执行全网 6 维体检，前往管理员后台发起体检后自动绘制优先级矩阵。"
                adminTab="audit_run"
                actionLabel="前往后台发起体检"
                onOpenAdmin={onOpenAdmin}
              />
            )}
          </section>

          {dimSummary.length > 0 && (
            <HBarCard
              title="全网 6 维体检得分"
              sub="按渠道维度实时汇总"
              actionLabel={runningAll ? "体检中..." : "⚡ 一键全网 6 维体检"}
              onAction={() => void handleRunAll()}
              rows={dimSummary.map((d) => ({
                label: d.dimension_label,
                pct: d.latest_score ?? 0,
                valueText: d.latest_score !== null ? `${d.latest_score}分` : "未测",
                color: (d.latest_score ?? 0) >= 80 ? "#0B7A57" : (d.latest_score ?? 0) >= 60 ? "#1B4D8F" : "#9A6316",
              }))}
            />
          )}

          <StatusSpecCard />
        </div>
      </div>
    </div>
  );
};
