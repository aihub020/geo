import React, { useEffect, useRef, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import {
  type GrabOrderReportResult,
  convertToOfficialWorkbench,
  fetchGrabOrderReport,
  runDiagnosticProbe,
} from "../services/grabOrderApi";
import {
  type MonthlyAssessmentReportResult,
  exportMonthlyAssessmentReport,
} from "../services/reportApi";
import { FullDiagnosisSummary } from "../services/workbenchApi";
import { WorkspaceItem } from "../services/workspaceApi";
import { GrabOrderTruthBlocks } from "../components/GrabOrderTruthBlocks";
import { AiProbeModePicker } from "../components/AiProbeModePicker";
import { type AiProbeOptions, type ProbeMode, fetchAiProbeOptions } from "../services/probeApi";

interface BossReportViewProps {
  workspace: WorkspaceItem;
  diagnosis: FullDiagnosisSummary | null;
  onRefreshWorkspace?: () => Promise<void>;
  onNotify?: (msg: string) => void;
}

/**
 * 《一键诊断报告》页面：四块内容渲染在 GrabOrderTruthBlocks。
 * 本文件负责取数、补跑 AI 实测、打印导出、可选转正式工作台与月度考核战报。
 * 口径：报告只做诊断参考，不默认把用户推入优化流程。
 */
export const BossReportView: React.FC<BossReportViewProps> = ({
  workspace,
  onRefreshWorkspace,
  onNotify,
}) => {
  const [report, setReport] = useState<GrabOrderReportResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [converting, setConverting] = useState(false);
  const [probing, setProbing] = useState(false);
  const [monthlyLoading, setMonthlyLoading] = useState(false);
  const [monthlyError, setMonthlyError] = useState("");
  const [monthlyReport, setMonthlyReport] = useState<MonthlyAssessmentReportResult | null>(null);
  const [expandedQuoteKey, setExpandedQuoteKey] = useState<string | null>(null);
  const [probeMode, setProbeMode] = useState<ProbeMode>("free");
  const [probeConfirmed, setProbeConfirmed] = useState(false);
  const [probeOptions, setProbeOptions] = useState<AiProbeOptions | null>(null);
  const [probeOptionsLoading, setProbeOptionsLoading] = useState(false);
  const [probeOptionsError, setProbeOptionsError] = useState("");
  const monthlyIframeRef = useRef<HTMLIFrameElement | null>(null);

  async function loadReport() {
    if (!workspace.id) return;
    setLoading(true);
    try {
      const res = await fetchGrabOrderReport(workspace.id);
      setReport(res);
    } catch {
      setReport(null);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadReport();
    void loadProbeOptions();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspace.id, workspace.tier]);

  async function loadProbeOptions() {
    setProbeOptionsLoading(true);
    setProbeOptionsError("");
    try {
      const res = await fetchAiProbeOptions(3);
      setProbeOptions(res);
    } catch (e) {
      setProbeOptions(null);
      setProbeOptionsError(e instanceof Error ? e.message : "实测入口状态读取失败");
    } finally {
      setProbeOptionsLoading(false);
    }
  }

  async function handleConvertOfficial() {
    setConverting(true);
    try {
      const res = await convertToOfficialWorkbench(workspace.id);
      if (onRefreshWorkspace) await onRefreshWorkspace();
      onNotify?.(
        `已转为正式工作台，继承 ${res.inherited_products ?? 0} 个主推产品、${res.inherited_competitors ?? 0} 家同行、${res.inherited_keywords ?? 0} 个问法。`
      );
      await loadReport();
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : "转正式工作台失败");
    } finally {
      setConverting(false);
    }
  }

  async function handleProbe() {
    if (probeMode === "paid" && !probeConfirmed) {
      onNotify?.("付费实测需要先勾选确认预估费用，系统不会未经确认就产生费用。");
      return;
    }
    setProbing(true);
    try {
      const res = await runDiagnosticProbe(workspace.id, {
        confirm_live_cost: probeMode === "paid" && probeConfirmed,
        probe_mode: probeMode,
        max_questions: 3,
      });
      onNotify?.(res.message || "AI 实测已完成");
      await loadReport();
    } catch (err) {
      onNotify?.(err instanceof Error ? err.message : "AI 实测发起失败");
    } finally {
      setProbing(false);
    }
  }

  async function handleGenerateMonthlyReport() {
    setMonthlyLoading(true);
    setMonthlyError("");
    try {
      const res = await exportMonthlyAssessmentReport(workspace.id, { export_pdf: false });
      setMonthlyReport(res);
      onNotify?.(`已生成《${res.period_label || "月度"}考核战报》，可打印或导出 HTML。`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "生成月度考核战报失败";
      setMonthlyError(msg);
      onNotify?.(msg);
    } finally {
      setMonthlyLoading(false);
    }
  }

  function handleDownloadMonthlyHtml() {
    if (!monthlyReport) return;
    const blob = new Blob([monthlyReport.html_content], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = monthlyReport.filename || `${workspace.name}-月度考核战报.html`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const inputs = report?.inputs_summary;
  const needProbe = Boolean(report) && !report?.probe?.ran;
  const paidOption = probeOptions?.modes.find((m) => m.mode === "paid");
  const paidBlocked = probeMode === "paid" && (!paidOption?.available || !probeConfirmed);

  return (
    <div className="fade-in">
      <div className="eyebrow">一键 AI 诊断与月报 · 真实 AI 原话与已采集事实，无数据处如实标注</div>
      <div className="page-head">
        <div>
          <h1>🎯 {workspace.name} · 11. 一键 AI 诊断与月报</h1>
          <p className="lede">
            回答四件事：企业现在在 AI 里是什么位置、优势与短板在哪、同行凭什么被 AI 优先推荐、还有哪些真实采购问法没被占住。
            本报告只给诊断判断，供企业决策参考。
          </p>
        </div>
        <div className="actions">
          <button className="btn" disabled={monthlyLoading} onClick={() => void handleGenerateMonthlyReport()}>
            {monthlyLoading ? "正在生成战报..." : "📊 月度考核战报"}
          </button>
          <a
            className="btn"
            href={API_ENDPOINTS.workspaceGrabOrderReportHtml(workspace.id)}
            target="_blank"
            rel="noreferrer"
          >
            🖨️ 导出打印版 HTML
          </a>
        </div>
      </div>

      {inputs && (
        <div className="card" style={{ marginBottom: 16, padding: "12px 18px" }}>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 16, fontSize: 13, color: "var(--t2)" }}>
            <span>
              <b>主推产品：</b>
              {inputs.main_products.length > 0 ? inputs.main_products.join("、") : "待补充"}
            </span>
            <span>
              <b>目标客户：</b>
              {inputs.target_customers || "通用 B2B 工业客户"}
            </span>
            {inputs.excluded_orders && (
              <span>
                <b>不接的单：</b>
                {inputs.excluded_orders}
              </span>
            )}
            <span>
              <b>官网：</b>
              {report?.website_url || "无官网模式"}
            </span>
          </div>
        </div>
      )}

      {needProbe && (
        <div className="card" style={{ marginBottom: 16, padding: "12px 18px" }}>
          <div style={{ marginBottom: 8, fontSize: 13, color: "var(--t2)" }}>
当前报告只有公开信息，没有 AI 回答数据。要判断「AI 会不会推荐你」，必须跑一轮 AI 实测：
            免费入口不调用任何 AI、不花钱，只读官网与公开平台信息，AI 区块会标为未实测；
            付费入口才调用你在通道配置里启用的通道，约 1 分钟，发起前需你勾选确认费用。
          </div>
          <AiProbeModePicker
            options={probeOptions}
            loading={probeOptionsLoading}
            error={probeOptionsError}
            mode={probeMode}
            questionCount={3}
            confirmed={probeConfirmed}
            onModeChange={(next) => {
              setProbeMode(next);
              if (next === "free") setProbeConfirmed(false);
            }}
            onConfirmedChange={setProbeConfirmed}
          />
          <div style={{ marginTop: 10 }}>
<button
              className="btn sm primary"
              disabled={probing || paidBlocked || probeMode === "free"}
              title={probeMode === "free" ? "免费入口不调用 AI，只读已采集的官网与公开平台信息，无需补跑" : ""}
              onClick={() => void handleProbe()}
            >
              {probing ? "正在实测..." : probeMode === "paid" ? "补跑一轮 AI 实测（付费）" : "免费入口不调用 AI"}
            </button>
          </div>
        </div>
      )}

      {monthlyError && (
        <div className="notice warn" style={{ marginBottom: 16 }}>
          ⚠️ 无法生成月度考核战报：{monthlyError}
          。月度战报属于后续跟踪材料，需要已有完成的实测批次（基线 + 复测两轮）才能看出变化，不影响本报告的诊断结论。
        </div>
      )}

      {loading && !report ? (
        <div className="notice info">正在汇总真实 AI 回答、企业事实与市场问法...</div>
      ) : report ? (
        <GrabOrderTruthBlocks
          report={report}
          expandedQuoteKey={expandedQuoteKey}
          onToggleQuote={setExpandedQuoteKey}
          converting={converting}
          onConvertOfficial={() => void handleConvertOfficial()}
        />
      ) : (
        <div className="notice warn">
          暂未取到诊断数据。请先完成一次一键诊断建档，再回到本页查看报告。
        </div>
      )}

      {monthlyReport && (
        <div className="modal-mask" onClick={() => setMonthlyReport(null)}>
          <div className="modal" style={{ maxWidth: 960, width: "92vw" }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>
                📊 《{monthlyReport.period_label || "月度"}考核战报》预览（{monthlyReport.filename}）
              </h3>
              <button className="btn sm" onClick={() => setMonthlyReport(null)}>
                关闭
              </button>
            </div>
            <div className="modal-body">
              <div className="notice ok" style={{ marginBottom: 10 }}>
                已调用正式月度考核接口生成并归档：{monthlyReport.output_path}
              </div>
              <iframe
                ref={monthlyIframeRef}
                title="monthly-assessment-report-preview"
                srcDoc={monthlyReport.html_content}
                style={{ width: "100%", height: 500, border: "1px solid var(--line)", borderRadius: 8 }}
              />
            </div>
            <div className="modal-foot">
              <button className="btn" onClick={handleDownloadMonthlyHtml}>
                下载 HTML 战报
              </button>
              <button className="btn primary" onClick={() => monthlyIframeRef.current?.contentWindow?.print()}>
                🖨️ 打印 / 另存为 PDF
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};