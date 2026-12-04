import React from "react";
import { NavGroupConfig, WorkbenchPageKey } from "../config/navigationConfig";
import { BudgetSummaryData, FullDiagnosisSummary, SystemHealthData } from "../services/workbenchApi";
import { WorkspaceItem } from "../services/workspaceApi";

const NavSvgIcon: React.FC<{ name: WorkbenchPageKey }> = ({ name }) => {
  const props = {
    width: 15,
    height: 15,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 2,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
  };
  switch (name) {
    case "home":
      return (
        <svg {...props}>
          <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
          <polyline points="9 22 9 12 15 12 15 22" />
        </svg>
      );
    case "brain":
      return (
        <svg {...props}>
          <rect x="3" y="3" width="18" height="18" rx="2" />
          <path d="M3 9h18M9 21V9" />
        </svg>
      );
    case "keywords":
      return (
        <svg {...props}>
          <circle cx="11" cy="11" r="8" />
          <line x1="21" y1="21" x2="16.65" y2="16.65" />
        </svg>
      );
    case "radar":
      return (
        <svg {...props}>
          <circle cx="12" cy="12" r="10" />
          <polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76" />
        </svg>
      );
    case "monitor":
      return (
        <svg {...props}>
          <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
        </svg>
      );
    case "audit":
      return (
        <svg {...props}>
          <path d="M22 12h-4l-3 9L9 3l-3 9H2" />
        </svg>
      );
    case "competitors":
      return (
        <svg {...props}>
          <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
          <circle cx="9" cy="7" r="4" />
          <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
          <path d="M16 3.13a4 4 0 0 1 0 7.75" />
        </svg>
      );
    case "content":
      return (
        <svg {...props}>
          <path d="M12 20h9" />
          <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z" />
        </svg>
      );
    case "execution":
      return (
        <svg {...props}>
          <polyline points="16 18 22 12 16 6" />
          <polyline points="8 6 2 12 8 18" />
        </svg>
      );
    case "results":
      return (
        <svg {...props}>
          <polyline points="23 6 13.5 15.5 8.5 10.5 1 18" />
          <polyline points="17 6 23 6 23 12" />
        </svg>
      );
    case "reports":
    default:
      return (
        <svg {...props}>
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
          <polyline points="14 2 14 8 20 8" />
          <line x1="16" y1="13" x2="8" y2="13" />
          <line x1="16" y1="17" x2="8" y2="17" />
        </svg>
      );
  }
};

interface WorkbenchSidebarProps {
  isClientPortal: boolean;
  workspaces: WorkspaceItem[];
  currentWorkspace: WorkspaceItem;
  currentDiagnosis: FullDiagnosisSummary | null;
  visibleNavGroups: NavGroupConfig[];
  activePage: WorkbenchPageKey;
  health: SystemHealthData | null;
  enginesOnlineCount: number;
  budgetSummary: BudgetSummaryData | null;
  onSelectWorkspace: (id: string) => void;
  onSelectPage: (page: WorkbenchPageKey) => void;
  onOpenEnginesModal: () => void;
}

export const WorkbenchSidebar: React.FC<WorkbenchSidebarProps> = ({
  isClientPortal,
  workspaces,
  currentWorkspace,
  currentDiagnosis,
  visibleNavGroups,
  activePage,
  health,
  enginesOnlineCount,
  budgetSummary,
  onSelectWorkspace,
  onSelectPage,
  onOpenEnginesModal,
}) => {
  return (
    <aside className="sidebar">
      <div className="sb-brand">
        <h2 className="sb-title">
          <span className="sb-mark">G</span>
          <span>GEO 获客实战台</span>
        </h2>
        <div className="sb-sub">
          {isClientPortal ? "企业专属 AI 获客工作台" : "诊断发现问题 · 工作台逐条解决"}
        </div>
      </div>

      <div className="ws-switcher">
        <div className="sb-proj">
          <div className="k">
            <span>当前服务企业</span>
            <span className="tag brand">
              {currentWorkspace.tier === "managed" ? "服务中" : "诊断留底"}
            </span>
          </div>
          {isClientPortal ? (
            <div className="v">{currentWorkspace.name}</div>
          ) : (
            <select
              className="select"
              style={{ marginTop: 4, fontWeight: 700, color: "var(--brand)" }}
              value={currentWorkspace.id}
              onChange={(e) => onSelectWorkspace(e.target.value)}
            >
              {workspaces.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.name}
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      <nav className="nav">
        {visibleNavGroups.map((group) => (
          <div key={group.no} className="nav-group">
            <div className="nav-label">
              <span>{group.label}</span>
              <span className="gno">{group.no}</span>
            </div>
            {group.items.map((item) => {
              const isAct = activePage === item.key;
              const badge =
                item.key === "audit"
                  ? currentDiagnosis?.platform_probe?.blank_count || 0
                  : item.key === "competitors"
                  ? currentDiagnosis?.competitors?.length || 0
                  : 0;
              return (
                <button
                  key={item.key}
                  className={`nav-item ${isAct ? "active" : ""}`}
                  onClick={() => onSelectPage(item.key)}
                >
                  <span className="ic-box">
                    <NavSvgIcon name={item.icon} />
                  </span>
                  <span className="nav-txt">{item.label}</span>
                  {badge > 0 && (
                    <span className={`count ${item.key === "audit" ? "warn" : ""}`}>{badge}</span>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="sb-foot">
        <button
          type="button"
          className="status-card"
          style={{ width: "100%", textAlign: "left", cursor: "pointer" }}
          onClick={onOpenEnginesModal}
          title="点击查看各核心引擎实时检测明细"
        >
          <div className="row">
            <span className={`pulse ${enginesOnlineCount >= 4 ? "" : "warn"}`} />
            <span>
              {enginesOnlineCount >= 4 ? "🟢" : "🟠"} 核心引擎 {enginesOnlineCount}/6 在线
            </span>
            <span style={{ marginLeft: "auto", fontSize: 11, color: "var(--brand)" }}>明细 ›</span>
          </div>
          <div>
            AI 联网通道 {health?.engines_health?.llm_gateway?.status === "online" ? "🟢" : "🔴"} ｜ 公开搜索{" "}
            {health?.engines_health?.searxng?.status === "online" ? "🟢" : "🔴"}
          </div>
          <div>
            网页深爬 {health?.engines_health?.crawl4ai?.status === "online" ? "🟢" : "🔴"} ｜ 画册识图{" "}
            {health?.engines_health?.document_parser?.status === "online" ? "🟢" : "🔴"}
          </div>
          <div
            style={{
              marginTop: 6,
              paddingTop: 6,
              borderTop: "1px dashed #e6ebf2",
              color: "var(--t2)",
              fontWeight: 600,
            }}
          >
            本月费用实耗 ¥{(budgetSummary?.monthly_spent_cny ?? 0).toFixed(2)} / 预算 ¥
            {Math.round(Number(budgetSummary?.monthly_budget_cny ?? currentWorkspace.monthly_budget_cny ?? 0))}
          </div>
        </button>
      </div>
    </aside>
  );
};
