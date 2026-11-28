import React, { useCallback, useEffect, useState } from "react";
import { Alert, Button, Card, Empty, Input, InputNumber, Space, Switch, Table, Tag, message } from "antd";
import { OverviewWorkbench } from "../components/OverviewWorkbench";
import {
  ADMIN_NAV_ITEMS,
  CHANNEL_CATALOG,
  type AdminTabKey,
} from "../config/navigationConfig";
import type { ThemeTokens } from "../config/themeConfig";
import {
  compileWorkspaceDirectory,
  fetchWorkspaceDirectory,
  type DirectoryPageStatus,
} from "../services/assetApi";
import {
  fetchAdminOverview,
  updateBannedWords,
  updateWorkspace,
  updateWorkspaceChannels,
  type AdminOverviewData,
  type ConflictCheckResult,
  type EntityItem,
  type IndustryPackDetail,
  type WorkspaceItem,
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
  onSelectWorkspace,
  onRefreshWorkspaces,
  onRefreshEntities,
  onRefreshConflict,
}) => {
  const currentTab = ADMIN_NAV_ITEMS.find((t) => t.key === activeTab) ?? ADMIN_NAV_ITEMS[0];
  const [adminOverview, setAdminOverview] = useState<AdminOverviewData | null>(null);
  const [dirStatus, setDirStatus] = useState<DirectoryPageStatus>("draft");
  const [savingChannels, setSavingChannels] = useState(false);
  const [savingDir, setSavingDir] = useState(false);
  const [newBannedWord, setNewBannedWord] = useState("");
  const [savingBanned, setSavingBanned] = useState(false);
  const [budgetEdit, setBudgetEdit] = useState<number>(300);

  const loadAdminOverview = useCallback(async () => {
    try {
      const data = await fetchAdminOverview();
      setAdminOverview(data);
    } catch {
      // ignore if loading
    }
  }, []);

  useEffect(() => {
    void loadAdminOverview();
  }, [loadAdminOverview]);

  useEffect(() => {
    if (!activeWorkspace) return;
    setBudgetEdit(Number(activeWorkspace.monthly_budget_cny) || 300);
    fetchWorkspaceDirectory(activeWorkspace.id)
      .then((res) => setDirStatus(res.status ?? "draft"))
      .catch(() => setDirStatus("draft"));
  }, [activeWorkspace]);

  const enabledChannels: string[] = Array.isArray(
    activeWorkspace?.whitelabel_config?.enabled_channels
  )
    ? (activeWorkspace.whitelabel_config.enabled_channels as string[])
    : CHANNEL_CATALOG.map((c) => c.id);

  const handleToggleChannel = async (channelId: string, checked: boolean) => {
    if (!activeWorkspace) return;
    const next = checked
      ? Array.from(new Set([...enabledChannels, channelId]))
      : enabledChannels.filter((c) => c !== channelId);
    if (next.length === 0) {
      message.warning("每家企业至少需保留 1 个启用渠道");
      return;
    }
    setSavingChannels(true);
    try {
      await updateWorkspaceChannels(activeWorkspace.id, next);
      await onRefreshWorkspaces(activeWorkspace.id);
      message.success("已更新企业弹性渠道开关，返回 OA 前台即自动隐藏未开启渠道！");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新渠道开关失败");
    } finally {
      setSavingChannels(false);
    }
  };

  const handleSetSubsiteStatus = async (status: DirectoryPageStatus) => {
    if (!activeWorkspace) return;
    setSavingDir(true);
    try {
      const res = await compileWorkspaceDirectory(activeWorkspace.id, { status });
      setDirStatus(res.status ?? status);
      message.success(`已将子站状态更新为：${status}`);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "切换子站状态失败");
    } finally {
      setSavingDir(false);
    }
  };

  const handleSaveBannedWords = async (nextWords: string[]) => {
    setSavingBanned(true);
    try {
      const res = await updateBannedWords(nextWords);
      setAdminOverview((prev) => (prev ? { ...prev, banned_words: res.banned_words } : prev));
      message.success(`全局涉法禁用词库已更新（共 ${res.count} 词），前台合规闸门实时同步！`);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新禁用词库失败");
    } finally {
      setSavingBanned(false);
    }
  };

  const handleSaveBudget = async () => {
    if (!activeWorkspace) return;
    try {
      await updateWorkspace(activeWorkspace.id, { monthly_budget_cny: budgetEdit });
      await onRefreshWorkspaces(activeWorkspace.id);
      message.success("已更新该企业月度费用上限！");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "更新预算失败");
    }
  };

  return (
    <div className="geo-app">
      <aside className="geo-sidebar" aria-label="超管控制后台导航">
        <div className="sb-brand">
          <p className="sb-title">
            <span className="sb-mark">⚙</span>超管控制塔
          </p>
          <p className="sb-sub">低频高权限 · 5 大核心控制模块</p>
        </div>

        <div className="sb-proj-box">
          <span className="sb-proj-label">正在配置的客户企业</span>
          <select
            className="sb-proj-select"
            value={activeWorkspace?.id ?? ""}
            onChange={(e) => {
              if (e.target.value) onSelectWorkspace(e.target.value);
            }}
          >
            {workspaces.length === 0 ? (
              <option value="">暂无企业（请在右侧新建）</option>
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
              超管核心控制模块 <span className="gno">ADMIN</span>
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
          <button type="button" className="geo-btn primary" style={{ width: "100%" }} onClick={onExitAdmin}>
            ← 返回员工 OA 前台
          </button>
        </div>
      </aside>

      <div className="main-wrap">
        <header className="geo-topbar">
          <div className="crumb">
            <span>系统超管控制后台</span>
            <span className="sep">/</span>
            <b>{currentTab.label}</b>
          </div>
          <div className="top-right">
            <span className="env-pill">
              <i />
              低频底层配置 · 保存后实时联动 OA 前台
            </span>
            <button type="button" className="geo-btn primary sm" onClick={onExitAdmin}>
              ← 返回员工 OA 前台
            </button>
          </div>
        </header>

        <main className="geo-main">
          <div className="page-head">
            <div>
              <div className="eyebrow">System Control Tower · 5 大清爽模块</div>
              <h1>{currentTab.label}</h1>
              <p className="lede">{currentTab.desc}。</p>
            </div>
          </div>

          {activeTab === "tenants" && (
            <div className="col-stack">
              <div className="split-2">
                <Card title={`🏢 弹性渠道模块授权（${activeWorkspace?.name ?? "未选企业"}）`} size="small">
                  {!activeWorkspace ? (
                    <Empty description="请先在下方创建或选择企业工作区" />
                  ) : (
                    <Space direction="vertical" style={{ width: "100%" }} size={10}>
                      {CHANNEL_CATALOG.map((ch) => {
                        const isChecked = enabledChannels.includes(ch.id);
                        return (
                          <div
                            key={ch.id}
                            style={{
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              padding: "8px 12px",
                              border: "1px solid var(--line)",
                              borderRadius: 8,
                            }}
                          >
                            <div>
                              <div style={{ fontWeight: 700, fontSize: 13 }}>{ch.name}</div>
                              <div style={{ fontSize: 12, color: "var(--t3)" }}>{ch.desc}</div>
                            </div>
                            <Switch
                              loading={savingChannels}
                              checked={isChecked}
                              onChange={(val) => void handleToggleChannel(ch.id, val)}
                            />
                          </div>
                        );
                      })}
                    </Space>
                  )}
                </Card>

                <Card title="🔌 客户停费控制 · AI 子站状态三档切换" size="small">
                  {!activeWorkspace ? (
                    <Empty description="请先选择企业工作区" />
                  ) : (
                    <Space direction="vertical" style={{ width: "100%" }} size={12}>
                      <Alert
                        type="info"
                        showIcon
                        message={`当前子站状态：${dirStatus}`}
                        description="停费降级将自动剥离产品核心参数表与联系方式；下线将停止对外返回子站档案。"
                      />
                      <Space wrap>
                        <Button
                          type={dirStatus === "online" ? "primary" : "default"}
                          loading={savingDir}
                          onClick={() => void handleSetSubsiteStatus("online")}
                        >
                          🟢 正常在线
                        </Button>
                        <Button
                          type={dirStatus === "degraded" ? "primary" : "default"}
                          loading={savingDir}
                          onClick={() => void handleSetSubsiteStatus("degraded")}
                        >
                          🟡 停费降级（剥离联系方式）
                        </Button>
                        <Button
                          danger
                          type={dirStatus === "offline" ? "primary" : "default"}
                          loading={savingDir}
                          onClick={() => void handleSetSubsiteStatus("offline")}
                        >
                          🔴 下线（410）
                        </Button>
                      </Space>
                    </Space>
                  )}
                </Card>
              </div>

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
            </div>
          )}

          {activeTab === "packs" && (
            <div className="col-stack">
              {industryPacks.map((pk) => (
                <Card key={pk.pack_id} title={`${pk.name} (${pk.pack_id} · v${pk.version})`} size="small">
                  <p style={{ color: "var(--t2)" }}>{pk.description}</p>
                  <div className="split-2">
                    <div className="step-box">
                      <b>产品/工艺种子词：</b>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
                        {pk.seed_keywords.products.map((w) => (
                          <Tag key={w} color="blue">{w}</Tag>
                        ))}
                      </div>
                    </div>
                    <div className="step-box">
                      <b>关键参数与口径规则：</b>
                      <div style={{ marginTop: 8 }}>
                        {pk.units.key_parameters.map((u) => (
                          <div key={u.name} style={{ fontSize: 13, marginBottom: 4 }}>
                            • {u.name}（基准单位：{u.canonical_unit}，容差 ±{Math.round(u.tolerance * 100)}%）
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}

          {activeTab === "drift" && (
            <Card title="📡 各大 AI 平台偏好规则与编译配方（来自 config/platform_preferences.yaml）" size="small">
              <Table
                rowKey="key"
                pagination={false}
                dataSource={Object.entries(
                  (adminOverview?.platform_preferences as Record<string, Record<string, unknown>>) ?? {}
                ).map(([key, val]) => ({ key, ...val }))}
                locale={{ emptyText: "暂未读取到平台偏好配置" }}
                columns={[
                  { title: "平台代号", dataIndex: "key", width: 150, render: (k: string) => <b>{k}</b> },
                  { title: "目标平台名称", dataIndex: "display_name", width: 180 },
                  {
                    title: "偏好内容结构与核心规则",
                    render: (_: unknown, rec: Record<string, unknown>) => (
                      <span style={{ fontSize: 13 }}>{String(rec.style_guidance ?? rec.preferred_structure ?? JSON.stringify(rec))}</span>
                    ),
                  },
                ]}
              />
            </Card>
          )}

          {activeTab === "nodes" && (
            <div className="col-stack">
              <Card title="⚙️ 全网开源抓取引擎与大模型接入通道状态" size="small">
                <Table
                  rowKey="name"
                  pagination={false}
                  dataSource={adminOverview?.crawler_nodes ?? []}
                  columns={[
                    { title: "核心引擎", dataIndex: "name", render: (n: string) => <b>{n}</b> },
                    { title: "承担职责", dataIndex: "role" },
                    { title: "状态", dataIndex: "status", render: (s: string) => <Tag color="green">{s}</Tag> },
                    { title: "开源协议（供未来商业化备查）", dataIndex: "license" },
                  ]}
                />
              </Card>

              <Card title="💰 当前企业月度算力费用预算上限" size="small">
                {activeWorkspace ? (
                  <Space wrap>
                    <span>企业：{activeWorkspace.name}</span>
                    <InputNumber min={50} max={10000} step={50} value={budgetEdit} onChange={(v) => setBudgetEdit(Number(v) || 300)} addonAfter="元 / 月" />
                    <Button type="primary" onClick={() => void handleSaveBudget()}>
                      保存预算上限
                    </Button>
                  </Space>
                ) : (
                  <Empty description="请先选择企业工作区" />
                )}
              </Card>
            </div>
          )}

          {activeTab === "compliance" && (
            <Card title="🚫 全局涉法禁用词库（实时联动前台「分平台内容智造」合规检查）" size="small">
              <Space direction="vertical" style={{ width: "100%" }} size={16}>
                <Space>
                  <Input
                    placeholder="输入新增广告法/涉法禁用词..."
                    value={newBannedWord}
                    onChange={(e) => setNewBannedWord(e.target.value)}
                    style={{ width: 260 }}
                  />
                  <Button
                    type="primary"
                    loading={savingBanned}
                    onClick={() => {
                      const w = newBannedWord.trim();
                      if (!w) return;
                      const curr = adminOverview?.banned_words ?? [];
                      if (!curr.includes(w)) {
                        void handleSaveBannedWords([...curr, w]);
                      }
                      setNewBannedWord("");
                    }}
                  >
                    + 加入禁用词库
                  </Button>
                </Space>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                  {(adminOverview?.banned_words ?? []).map((w) => (
                    <Tag
                      key={w}
                      color="red"
                      closable
                      onClose={(e) => {
                        e.preventDefault();
                        const next = (adminOverview?.banned_words ?? []).filter((item) => item !== w);
                        void handleSaveBannedWords(next);
                      }}
                    >
                      {w}
                    </Tag>
                  ))}
                </div>
              </Space>
            </Card>
          )}
        </main>
      </div>
    </div>
  );
};
