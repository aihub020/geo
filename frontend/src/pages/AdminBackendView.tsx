import React from "react";
import { ActionLedgerWorkbench } from "../components/ActionLedgerWorkbench";
import { AuditWorkbench } from "../components/AuditWorkbench";
import { BlueOceanWorkbench } from "../components/BlueOceanWorkbench";
import { CalibrationWorkbench } from "../components/CalibrationWorkbench";
import { DirectoryCompilerPanel } from "../components/DirectoryCompilerPanel";
import { FactsWorkbench, type FactConfigMeta } from "../components/FactsWorkbench";
import { HallucinationWorkbench } from "../components/HallucinationWorkbench";
import { OverviewWorkbench } from "../components/OverviewWorkbench";
import { QuestionBankWorkbench } from "../components/QuestionBankWorkbench";
import { RunWorkbench } from "../components/RunWorkbench";
import { ADMIN_NAV_ITEMS, AdminTabKey } from "../config/navigationConfig";
import type { ThemeTokens } from "../config/themeConfig";
import type { QuestionConfigMeta } from "../services/questionApi";
import type {
  ConflictCheckResult,
  EntityItem,
  IndustryPackDetail,
  WorkspaceItem,
} from "../services/workspaceApi";

interface AdminBackendViewProps {
  activeTab: AdminTabKey;
  onSelectTab: (tab: AdminTabKey) => void;
  onExitAdmin: () => void;
  tokens: ThemeTokens;
  workspaces: WorkspaceItem[];
  activeWorkspace: WorkspaceItem | null;
  industryPacks: IndustryPackDetail[];
  entities: EntityItem[];
  loadingEntities: boolean;
  conflictResult: ConflictCheckResult | null;
  factConfig?: FactConfigMeta;
  questionConfig?: QuestionConfigMeta;
  onSelectWorkspace: (id: string) => void;
  onRefreshWorkspaces: (preferredId?: string) => Promise<void>;
  onRefreshEntities: (workspaceId: string) => Promise<void>;
  onRefreshConflict: (workspaceId: string) => Promise<void>;
}

export const AdminBackendView: React.FC<AdminBackendViewProps> = ({
  activeTab,
  onSelectTab,
  onExitAdmin,
  tokens,
  workspaces,
  activeWorkspace,
  industryPacks,
  entities,
  loadingEntities,
  conflictResult,
  factConfig,
  questionConfig,
  onSelectWorkspace,
  onRefreshWorkspaces,
  onRefreshEntities,
  onRefreshConflict,
}) => {
  const currentTab =
    ADMIN_NAV_ITEMS.find((t) => t.key === activeTab) ?? ADMIN_NAV_ITEMS[0];

  return (
    <div className="geo-app">
      <aside className="geo-sidebar" aria-label="管理员后台导航">
        <div className="sb-brand">
          <p className="sb-title">
            <span className="sb-mark">⚙</span>管理员后台
          </p>
          <p className="sb-sub">数据采编 · 规则配置 · 核心引擎</p>
        </div>

        <div className="sb-proj-box">
          <span className="sb-proj-label">正在配置的客户工作区</span>
          <select
            className="sb-proj-select"
            value={activeWorkspace?.id ?? ""}
            onChange={(e) => {
              if (e.target.value) onSelectWorkspace(e.target.value);
            }}
          >
            {workspaces.length === 0 ? (
              <option value="">暂无工作区（请在右侧新建）</option>
            ) : (
              workspaces.map((ws) => (
                <option key={ws.id} value={ws.id}>
                  {ws.name}
                  {ws.is_exclusive ? "（排他）" : ""}
                </option>
              ))
            )}
          </select>
        </div>

        <nav className="geo-nav">
          <div className="nav-group">
            <div className="nav-label">
              后台配置与操作 <span className="gno">ADMIN</span>
            </div>
            {ADMIN_NAV_ITEMS.map((item) => (
              <button
                key={item.key}
                type="button"
                className={`nav-item ${activeTab === item.key ? "active" : ""}`}
                onClick={() => onSelectTab(item.key)}
              >
                <span className="nav-txt">{item.label}</span>
              </button>
            ))}
          </div>
        </nav>

        <div className="sb-foot">
          <button
            type="button"
            className="geo-btn primary"
            style={{ width: "100%" }}
            onClick={onExitAdmin}
          >
            ← 返回前台展示
          </button>
        </div>
      </aside>

      <div className="main-wrap">
        <header className="geo-topbar">
          <div className="crumb">
            <span>管理员后台</span>
            <span className="sep">/</span>
            <b>{currentTab.label}</b>
          </div>
          <div className="top-right">
            <span className="env-pill">
              <i />
              后台配置模式 · 保存后自动同步前台
            </span>
            <button type="button" className="geo-btn primary sm" onClick={onExitAdmin}>
              ← 返回前台展示
            </button>
          </div>
        </header>

        <main className="geo-main">
          <div className="page-head">
            <div>
              <div className="eyebrow">Admin Backend · 核心引擎配置</div>
              <h1>{currentTab.label}</h1>
              <p className="lede">{currentTab.desc}。所有操作实时写入数据库，返回前台即自动更新图表与指标。</p>
            </div>
          </div>

          {activeTab === "workspaces" && (
            <OverviewWorkbench
              tokens={tokens}
              workspaces={workspaces}
              activeWorkspace={activeWorkspace}
              industryPacks={industryPacks}
              entities={entities}
              conflictResult={conflictResult}
              loadingEntities={loadingEntities}
              onSelectWorkspace={onSelectWorkspace}
              onRefreshWorkspaces={onRefreshWorkspaces}
              onRefreshEntities={onRefreshEntities}
              onRefreshConflict={onRefreshConflict}
            />
          )}

          {activeTab === "blue_ocean" && (
            <BlueOceanWorkbench
              tokens={tokens}
              activeWorkspace={activeWorkspace}
              industryPacks={industryPacks}
            />
          )}

          {activeTab === "questions" && (
            <QuestionBankWorkbench
              tokens={tokens}
              activeWorkspace={activeWorkspace}
              industryPacks={industryPacks}
              questionConfig={questionConfig}
            />
          )}

          {activeTab === "audit_run" && (
            <div className="col-stack">
              <section className="geo-card">
                <div className="card-head">
                  <div>
                    <h2>批量实测与判定控制台</h2>
                    <p className="sub">发起 Mock/Live 采样、查看原始回答并执行自动判定</p>
                  </div>
                </div>
                <RunWorkbench tokens={tokens} activeWorkspace={activeWorkspace} />
              </section>
              <section className="geo-card">
                <div className="card-head">
                  <div>
                    <h2>AI 幻觉与负面风险排雷</h2>
                    <p className="sub">定位误导信源与事实冲突明细</p>
                  </div>
                </div>
                <HallucinationWorkbench tokens={tokens} activeWorkspace={activeWorkspace} />
              </section>
              <section className="geo-card">
                <div className="card-head">
                  <div>
                    <h2>全网 6 维体检与询盘流程诊断</h2>
                    <p className="sub">官网 TDK/JSON-LD/AI 爬虫及 B2B/百科/自媒体诊断</p>
                  </div>
                </div>
                <AuditWorkbench
                  tokens={tokens}
                  activeWorkspace={activeWorkspace}
                  industryPacks={industryPacks}
                />
              </section>
            </div>
          )}

          {activeTab === "facts_assets" && (
            <FactsWorkbench
              tokens={tokens}
              activeWorkspace={activeWorkspace}
              factConfig={factConfig}
            />
          )}

          {activeTab === "directory_site" &&
            (activeWorkspace ? (
              <DirectoryCompilerPanel tokens={tokens} activeWorkspace={activeWorkspace} />
            ) : (
              <div className="geo-card">请先在左侧选择或创建一个客户工作区。</div>
            ))}

          {activeTab === "calibration" && (
            <CalibrationWorkbench tokens={tokens} activeWorkspace={activeWorkspace} />
          )}

          {activeTab === "action_ledger" && (
            <ActionLedgerWorkbench tokens={tokens} activeWorkspace={activeWorkspace} />
          )}
        </main>
      </div>
    </div>
  );
};
