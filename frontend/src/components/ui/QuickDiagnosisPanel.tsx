import React, { useState } from "react";
import { message } from "antd";
import {
  AuditRecordItem,
  exportAuditChecklist,
  runAudit,
} from "../../services/auditApi";
import { exportVisibilityReport } from "../../services/reportApi";
import {
  IndustryPackDetail,
  WorkspaceItem,
  createWorkspace,
} from "../../services/workspaceApi";

interface QuickDiagnosisPanelProps {
  visible: boolean;
  workspaces: WorkspaceItem[];
  activeWorkspace: WorkspaceItem | null;
  industryPacks: IndustryPackDetail[];
  hasCompletedRuns: boolean;
  onClose: () => void;
  onCompleted: (workspaceId: string) => void;
  onOpenCostConfirm: () => void;
}

export const QuickDiagnosisPanel: React.FC<QuickDiagnosisPanelProps> = ({
  visible,
  workspaces,
  activeWorkspace,
  industryPacks,
  hasCompletedRuns,
  onClose,
  onCompleted,
  onOpenCostConfirm,
}) => {
  const [companyName, setCompanyName] = useState<string>(
    activeWorkspace?.name ?? ""
  );
  const [websiteUrl, setWebsiteUrl] = useState<string>(
    activeWorkspace?.contact_hook?.website ?? ""
  );
  const [industryPack, setIndustryPack] = useState<string>(
    activeWorkspace?.industry_pack ?? industryPacks[0]?.pack_id ?? "diatomite"
  );
  const [coreProduct, setCoreProduct] = useState<string>("");
  const [running, setRunning] = useState<boolean>(false);
  const [result, setResult] = useState<{
    workspaceName: string;
    audit: AuditRecordItem | null;
    reportFilename: string | null;
    reportPath: string | null;
    summaryNote: string;
  } | null>(null);

  if (!visible) return null;

  const handleRun = async () => {
    const trimmedName = companyName.trim();
    if (!trimmedName) {
      message.warning("请先输入企业名称");
      return;
    }
    setRunning(true);
    setResult(null);
    try {
      // 1. 匹配已有工作区或自动建档
      let targetWs =
        workspaces.find((w) => w.name === trimmedName) ??
        (activeWorkspace?.name === trimmedName ? activeWorkspace : null);

      if (!targetWs) {
        targetWs = await createWorkspace({
          name: trimmedName,
          industry_pack: industryPack,
          tier: "audit",
          is_exclusive: false,
          exclusive_scope: {
            products: coreProduct.trim() ? [coreProduct.trim()] : [],
            regions: [],
          },
          contact_hook: {
            website: websiteUrl.trim() || undefined,
          },
        });
      }

      // 2. 执行官网 AI 可读性体检
      let auditRecord: AuditRecordItem | null = null;
      try {
        auditRecord = await runAudit(targetWs.id, {
          dimension: "website",
          target_url: websiteUrl.trim() || undefined,
        });
      } catch {
        auditRecord = null;
      }

      // 3. 导出《AI 可见度体检报告》或《网络营销体检清单》
      let reportFilename: string | null = null;
      let reportPath: string | null = null;
      let summaryNote = "已完成企业建档与官网体检。";

      if (hasCompletedRuns && targetWs.id === activeWorkspace?.id) {
        const rep = await exportVisibilityReport(targetWs.id, {
          report_tier: "fast",
          export_pdf: true,
        });
        reportFilename = rep.filename;
        reportPath = rep.output_path;
        summaryNote = `已基于真实 AI 采样数据生成《AI 可见度体检报告》（${rep.filename}）。`;
      } else {
        const chk = await exportAuditChecklist(targetWs.id, "html");
        reportFilename = chk.filename;
        reportPath = chk.output_path;
        summaryNote = `已生成《网络营销体检与诊断清单》（${chk.filename}）；如需补充 AI 回答实测，可点击下方「发起采样」。`;
      }

      setResult({
        workspaceName: targetWs.name,
        audit: auditRecord,
        reportFilename,
        reportPath,
        summaryNote,
      });
      message.success("一键企业诊断已完成并导出报告！");
      onCompleted(targetWs.id);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "一键诊断执行失败");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="engine-drawer">
      <div className="engine-drawer-head">
        <div>
          <h2>⚡ 一键企业诊断 · 输入企业信息自动出体检报告</h2>
          <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--t2)" }}>
            自动串联：工作区匹配/建档 → 官网 AI 可读性 6 维体检 → 一键生成《AI 可见度体检报告》或诊断清单（零隐性 API 扣费）。
          </p>
        </div>
        <button type="button" className="geo-btn sm" onClick={onClose}>
          收起
        </button>
      </div>

      <div className="confirm-grid">
        <div>
          <label style={{ fontSize: 12, color: "var(--t3)", display: "block", marginBottom: 4 }}>
            企业 / 品牌名称 *
          </label>
          <input
            className="sb-proj-select"
            style={{ fontWeight: 500, cursor: "text" }}
            placeholder="例如：森大硅藻土"
            value={companyName}
            onChange={(e) => setCompanyName(e.target.value)}
          />
        </div>
        <div>
          <label style={{ fontSize: 12, color: "var(--t3)", display: "block", marginBottom: 4 }}>
            企业官网 URL（选填，用于 AI 爬虫与 TDK 体检）
          </label>
          <input
            className="sb-proj-select"
            style={{ fontWeight: 500, cursor: "text" }}
            placeholder="https://example.com"
            value={websiteUrl}
            onChange={(e) => setWebsiteUrl(e.target.value)}
          />
        </div>
        <div>
          <label style={{ fontSize: 12, color: "var(--t3)", display: "block", marginBottom: 4 }}>
            行业词典包 / 核心产品
          </label>
          <div style={{ display: "flex", gap: 6 }}>
            <select
              className="sb-proj-select"
              value={industryPack}
              onChange={(e) => setIndustryPack(e.target.value)}
            >
              {industryPacks.map((p) => (
                <option key={p.pack_id} value={p.pack_id}>
                  {p.name}
                </option>
              ))}
            </select>
            <input
              className="sb-proj-select"
              style={{ fontWeight: 500, cursor: "text" }}
              placeholder="核心产品（选填）"
              value={coreProduct}
              onChange={(e) => setCoreProduct(e.target.value)}
            />
          </div>
        </div>
      </div>

      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <button
          type="button"
          className="geo-btn primary"
          disabled={running}
          onClick={() => void handleRun()}
        >
          {running ? "正在体检与生成报告..." : "⚡ 开始一键诊断并出报告"}
        </button>
        <button
          type="button"
          className="geo-btn"
          onClick={() => {
            onClose();
            onOpenCostConfirm();
          }}
        >
          顺带发起 AI 问答采样（含费用核对）
        </button>
      </div>

      {result && (
        <div
          className="notice-box ok"
          style={{ marginTop: 14, marginBottom: 0, flexDirection: "column", gap: 6 }}
        >
          <strong>诊断完成：{result.workspaceName}</strong>
          <span>{result.summaryNote}</span>
          {result.audit && (
            <span>
              官网体检得分：<b>{result.audit.score ?? "—"} 分</b>，检出待优化项{" "}
              <b>{result.audit.issues_json.length} 处</b>。
            </span>
          )}
          {result.reportPath && (
            <span>
              报告归档路径：<code>{result.reportPath}</code>
            </span>
          )}
        </div>
      )}
    </div>
  );
};
