import React, { useEffect, useState } from "react";
import { SelfCheckPanel } from "../components/SelfCheckPanel";
import { AdminWorkspacesHall } from "../components/AdminWorkspacesHall";
import { AdminEntitiesTab } from "../components/AdminEntitiesTab";
import { AdminAiRulesTab } from "../components/AdminAiRulesTab";
import { AdminEnginesTab, AdminPlatformsTab } from "../components/AdminPlatformEngines";
import { WorkspaceItem } from "../services/workspaceApi";
import {
  PlatformCatalogData,
  SystemHealthData,
  fetchAdminOverview,
  fetchIndustryPacksApi,
  fetchPlatformsCatalog,
  saveBannedWordsApi,
} from "../services/workbenchApi";

interface SystemAdminPageProps {
  workspaces: WorkspaceItem[];
  currentWorkspaceId: string;
  health: SystemHealthData | null;
  onRefreshWorkspaces: () => Promise<void>;
  onRefreshHealth: () => Promise<void>;
  onEnterWorkbench: (workspaceId: string) => void;
  onOpenBossReport: (workspaceId: string) => void;
  onOpenCreateModal: () => void;
  onNotify: (msg: string) => void;
}

type AdminMenuKey = "hall" | "entities" | "platforms" | "engines" | "selfcheck" | "recipes";

export const SystemAdminPage: React.FC<SystemAdminPageProps> = ({
  workspaces,
  currentWorkspaceId,
  health,
  onRefreshWorkspaces,
  onRefreshHealth,
  onEnterWorkbench,
  onOpenBossReport,
  onOpenCreateModal,
  onNotify,
}) => {
  const [menu, setMenu] = useState<AdminMenuKey>("hall");
  const [catalog, setCatalog] = useState<PlatformCatalogData>({ categories: [], platforms: [] });
  const [packs, setPacks] = useState<Array<Record<string, unknown>>>([]);
  const [bannedWords, setBannedWords] = useState<string[]>([]);
  const [newBannedWord, setNewBannedWord] = useState("");
  const [channels, setChannels] = useState<Array<{
    id: string;
    name: string;
    kind?: string;
    provider?: string;
    model_id?: string;
    is_active?: boolean;
    estimated_unit_cost_cny?: number;
  }>>([]);
  const [budgetDefault, setBudgetDefault] = useState<number>(300);
  const [allowPaidAi, setAllowPaidAi] = useState(false);

  useEffect(() => {
    void (async () => {
      try {
        const [catData, overview, packList] = await Promise.all([
          fetchPlatformsCatalog(),
          fetchAdminOverview(),
          fetchIndustryPacksApi(),
        ]);
        setCatalog(catData);
        setBannedWords(overview.banned_words || []);
        setChannels((overview.channels || []) as typeof channels);
        setBudgetDefault(overview.monthly_budget_default_cny || 300);
        setAllowPaidAi(Boolean((overview as { allow_paid_ai?: boolean }).allow_paid_ai));
        setPacks(packList || []);
      } catch {
        // ignore
      }
    })();
  }, []);

  async function handleSaveBanned(next: string[]) {
    try {
      const res = await saveBannedWordsApi(next);
      setBannedWords(res.banned_words);
      onNotify(`违禁词库已实时保存（共 ${res.count} 词）！`);
    } catch (err) {
      onNotify(`保存失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="fade-in">
      <div className="admin-banner">
        <div>
          <h2 style={{ margin: 0, fontSize: 22 }}>⚙️ 系统管理总后台</h2>
          <div style={{ fontSize: 13, opacity: 0.9, marginTop: 4 }}>
            全量在线可编辑：客户档案与排他、AI 算法规则与评分权重、行业知识包、模型通道真付费总开关、平台字典与违禁词库
          </div>
        </div>
        <div className="actions">
          <button className="btn" style={{ color: "#14202F" }} onClick={onOpenCreateModal}>
            ⚡ 新建一键 AI 诊断
          </button>
          <button className="btn" style={{ color: "#14202F" }} onClick={() => void onRefreshHealth()}>
            🔄 刷新引擎检测
          </button>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "230px minmax(0, 1fr)", gap: 20, alignItems: "start" }}>
        <div className="nav-group" style={{ position: "sticky", top: 82 }}>
          <div className="nav-label">后台控制塔菜单</div>
          {[
            { k: "hall" as AdminMenuKey, ic: "🗂️", l: `客户档案大厅 (${workspaces.length})` },
            { k: "entities" as AdminMenuKey, ic: "🏢", l: "主体、别名与排他管理" },
            { k: "recipes" as AdminMenuKey, ic: "🧠", l: "AI 算法规则与违禁词" },
            { k: "platforms" as AdminMenuKey, ic: "🌐", l: "平台字典与行业模板库" },
            { k: "engines" as AdminMenuKey, ic: "🔌", l: "模型通道与真付费开关" },
            { k: "selfcheck" as AdminMenuKey, ic: "🩺", l: "系统自查与运行日志" },
          ].map((item) => (
            <button
              key={item.k}
              className={`nav-item ${menu === item.k ? "active" : ""}`}
              onClick={() => setMenu(item.k)}
            >
              <span className="ic-box">{item.ic}</span>
              <span className="nav-txt">{item.l}</span>
            </button>
          ))}
        </div>

        <div className="col">
          {menu === "hall" && (
            <AdminWorkspacesHall
              workspaces={workspaces}
              onRefreshWorkspaces={onRefreshWorkspaces}
              onEnterWorkbench={onEnterWorkbench}
              onOpenBossReport={onOpenBossReport}
              onNotify={onNotify}
            />
          )}

          {menu === "entities" && (
            <AdminEntitiesTab
              workspaces={workspaces}
              currentWorkspaceId={currentWorkspaceId}
              onNotify={onNotify}
            />
          )}

          {menu === "platforms" && (
            <AdminPlatformsTab catalog={catalog} packs={packs} onUpdateCatalog={setCatalog} onNotify={onNotify} />
          )}

          {menu === "engines" && (
            <AdminEnginesTab
              health={health}
              channels={channels}
              budgetDefault={budgetDefault}
              allowPaidAi={allowPaidAi}
              onUpdatePaidAi={(val, budget) => {
                setAllowPaidAi(val);
                setBudgetDefault(budget);
              }}
              onUpdateChannels={setChannels}
              onRefreshHealth={onRefreshHealth}
              onNotify={onNotify}
            />
          )}

          {menu === "selfcheck" && <SelfCheckPanel />}

          {menu === "recipes" && (
            <div className="col">
              <AdminAiRulesTab onNotify={onNotify} />
              <div className="card">
                <div className="card-head">
                  <div>
                    <h2>🚫 全局广告法绝对化禁用词库（共 {bannedWords.length} 词）</h2>
                    <p className="sub">增删后立即联动内容创作违禁词检查</p>
                  </div>
                </div>
                <div style={{ display: "flex", gap: 8, marginBottom: 14 }}>
                  <input className="input" style={{ maxWidth: 320 }} placeholder="输入新违禁词，如：全网第一" value={newBannedWord} onChange={(e) => setNewBannedWord(e.target.value)} />
                  <button
                    className="btn primary"
                    onClick={() => {
                      const w = newBannedWord.trim();
                      if (!w) return;
                      setNewBannedWord("");
                      void handleSaveBanned([...bannedWords, w]);
                    }}
                  >
                    + 添加违禁词
                  </button>
                </div>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  {bannedWords.map((w) => (
                    <span key={w} className="tag danger" style={{ gap: 6 }}>
                      {w}
                      <button style={{ color: "inherit", fontWeight: 800 }} onClick={() => void handleSaveBanned(bannedWords.filter((x) => x !== w))}>×</button>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
