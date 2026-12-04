import React from "react";
import { BudgetSummaryData } from "../services/workbenchApi";
import { WorkspaceItem } from "../services/workspaceApi";

export interface EngineEntry {
  key: string;
  label: string;
  status: string;
}

interface EnginesHealthModalProps {
  open: boolean;
  entries: EngineEntry[];
  currentWorkspace: WorkspaceItem | null;
  budgetSummary: BudgetSummaryData | null;
  onClose: () => void;
  onRefresh: () => void;
}

export const EnginesHealthModal: React.FC<EnginesHealthModalProps> = ({
  open,
  entries,
  currentWorkspace,
  budgetSummary,
  onClose,
  onRefresh,
}) => {
  if (!open) return null;

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>核心引擎与预算实时检测明细</h3>
          <button className="btn sm" onClick={onClose}>
            关闭
          </button>
        </div>
        <div className="modal-body">
          <div style={{ display: "grid", gap: 8 }}>
            {entries.map((item) => (
              <div
                key={item.key}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  padding: "10px 12px",
                  border: "1px solid var(--line)",
                  borderRadius: 10,
                }}
              >
                <span style={{ fontWeight: 600 }}>{item.label}</span>
                <span className={`tag ${item.status === "online" ? "ok" : "danger"}`}>
                  {item.status === "online" ? "🟢 在线" : "🔴 离线"}
                </span>
              </div>
            ))}
          </div>
          {currentWorkspace && (
            <div className="notice info" style={{ marginTop: 12, marginBottom: 0 }}>
              当前企业本月费用实耗 ¥{(budgetSummary?.monthly_spent_cny ?? 0).toFixed(2)} / 月度预算 ¥
              {Math.round(Number(budgetSummary?.monthly_budget_cny ?? currentWorkspace.monthly_budget_cny ?? 0))}
            </div>
          )}
        </div>
        <div className="modal-foot">
          <button className="btn primary" onClick={onRefresh}>
            立即重新检测
          </button>
        </div>
      </div>
    </div>
  );
};
