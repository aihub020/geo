import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { ACTION_TYPE_LABELS, PUBLISH_PLATFORM_LABELS, formatDisplayLabel } from "../config/displayLabels";
import { requestApiJson } from "../services/apiClient";

export interface StageStatus {
  status: "pending" | "waiting" | "due" | "done" | "alert";
  label: string;
}

export interface ActionLogRow {
  id: string;
  status?: "pending" | "published";
  action_type: string;
  action_type_label?: string;
  published_url: string;
  platform: string;
  asset_title?: string | null;
  index_submitted?: boolean;
  citation_hit?: { is_hit?: boolean; post_publish_hit_count?: number };
  indexing_stages?: {
    days_since_publish: number;
    day3_web_index: StageStatus;
    day14_ai_visible: StageStatus;
    day30_citation_drop_check: StageStatus;
  };
  created_at: string;
}

export interface HitSummary {
  total_actions: number;
  hit_actions: number;
  action_url_hit_rate: number;
  total_post_publish_citation_hits: number;
}

interface PublishChannelItem {
  id?: string;
  channel_type: "wordpress" | "webhook";
  name: string;
  endpoint_url: string;
  auth_username: string;
  auth_token: string;
  auth_token_masked?: string;
  has_token?: boolean;
  default_status?: string;
}

interface PublishLedgerPanelProps {
  workspaceId: string;
  logs: ActionLogRow[];
  hitSummary: HitSummary | null;
  onReload: () => Promise<void>;
  onNotify: (msg: string) => void;
}

function stageBadgeClass(st?: string): string {
  if (st === "done") return "ok";
  if (st === "alert") return "danger";
  if (st === "due") return "warn";
  return "neutral";
}

export const PublishLedgerPanel: React.FC<PublishLedgerPanelProps> = ({
  workspaceId,
  logs,
  hitSummary,
  onReload,
  onNotify,
}) => {
  const [logPlat, setLogPlat] = useState("wechat_mp");
  const [logUrl, setLogUrl] = useState("");
  const [syncingCitations, setSyncingCitations] = useState(false);
  const [editingLogId, setEditingLogId] = useState<string | null>(null);
  const [editingUrl, setEditingUrl] = useState("");
  const [showChannelCfg, setShowChannelCfg] = useState(false);
  const [channel, setChannel] = useState<PublishChannelItem>({
    channel_type: "wordpress",
    name: "企业官网 WordPress",
    endpoint_url: "",
    auth_username: "",
    auth_token: "",
    default_status: "publish",
  });
  const [savingChannel, setSavingChannel] = useState(false);
  const [directPublishingId, setDirectPublishingId] = useState<string | null>(null);

  useEffect(() => {
    void requestApiJson<{ channels?: PublishChannelItem[] }>(API_ENDPOINTS.workspacePublishChannels(workspaceId))
      .then((res) => {
        const first = res?.channels?.[0];
        if (first) {
          setChannel({
            id: first.id,
            channel_type: first.channel_type || "wordpress",
            name: first.name || "企业官网 WordPress",
            endpoint_url: first.endpoint_url || "",
            auth_username: first.auth_username || "",
            auth_token: first.auth_token_masked || "",
            has_token: first.has_token,
            default_status: first.default_status || "publish",
          });
        }
      })
      .catch(() => {});
  }, [workspaceId]);

  async function handleSaveChannel(e: React.FormEvent) {
    e.preventDefault();
    setSavingChannel(true);
    try {
      await requestApiJson(API_ENDPOINTS.workspacePublishChannels(workspaceId), {
        method: "PUT",
        body: JSON.stringify({ channels: [channel] }),
      });
      setShowChannelCfg(false);
      onNotify("✅ 已保存官网/资讯站直发接口配置！");
    } catch (err) {
      onNotify(`保存通道失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSavingChannel(false);
    }
  }

  async function handleDirectPublish(logId: string, dryRun = false) {
    setDirectPublishingId(logId);
    try {
      const res = await requestApiJson<{ published_url?: string }>(
        API_ENDPOINTS.workspaceActionLogDirectPublish(workspaceId, logId),
        { method: "POST", body: JSON.stringify({ channel_id: channel.id, dry_run: dryRun }) }
      );
      await onReload();
      onNotify(`🚀 已直发上线并自动回填台账网址：${res.published_url || ""}`);
    } catch (err) {
      onNotify(`官网直发失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setDirectPublishingId(null);
    }
  }

  async function handleCreateActionLog(e: React.FormEvent) {
    e.preventDefault();
    try {
      await requestApiJson(API_ENDPOINTS.workspaceActionLogs(workspaceId), {
        method: "POST",
        body: JSON.stringify({
          action_type: "l2_article_publish",
          platform: logPlat,
          published_url: logUrl.trim(),
        }),
      });
      setLogUrl("");
      await onReload();
      onNotify(logUrl.trim() ? "已登记上线 URL 至收录追踪台账！" : "已创建待发布工单！");
    } catch (err) {
      onNotify(`登记失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleSaveEditedUrl(logId: string) {
    const trimmed = editingUrl.trim();
    if (!trimmed) return;
    try {
      await requestApiJson(API_ENDPOINTS.workspaceActionLogDetail(workspaceId, logId), {
        method: "PATCH",
        body: JSON.stringify({ published_url: trimmed }),
      });
      setEditingLogId(null);
      setEditingUrl("");
      await onReload();
      onNotify("已回填上线 URL 并启动 3/14/30 天收录追踪！");
    } catch (err) {
      onNotify(`更新 URL 失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleSyncCitations() {
    setSyncingCitations(true);
    try {
      const res = await requestApiJson<{ scanned_citations: number; matched_citations: number }>(
        API_ENDPOINTS.workspaceActionLogsSyncCitations(workspaceId),
        { method: "POST", body: JSON.stringify({}) }
      );
      await onReload();
      onNotify(`已完成引用核验：共扫描 ${res.scanned_citations} 条 AI 引用，命中本台账链接 ${res.matched_citations} 次！`);
    } catch (err) {
      onNotify(`核验 AI 引用失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSyncingCitations(false);
    }
  }

  const pendingLogs = logs.filter((l) => l.status === "pending" || !l.published_url);
  const publishedLogs = logs.filter((l) => l.published_url);

  return (
    <div className="col">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>📒 双轨内容分发与 3/14/30 天收录追踪</h2>
            <p className="sub">
              {hitSummary
                ? `待发布 ${pendingLogs.length} 条 · 已上线 ${hitSummary.total_actions} 条 · AI 正式引用命中 ${hitSummary.hit_actions} 条（命中率 ${Math.round(hitSummary.action_url_hit_rate * 100)}%）`
                : "支持轨道 A（WordPress/Webhook 官网直发）与轨道 B（浏览器插件一键填表发布）"}
            </p>
          </div>
          <div className="actions" style={{ gap: 8 }}>
            <button className="btn" onClick={() => setShowChannelCfg((v) => !v)}>
              ⚙️ {showChannelCfg ? "收起直发配置" : "轨道 A 官网直发配置"}
            </button>
            <button className="btn primary" disabled={syncingCitations} onClick={() => void handleSyncCitations()}>
              {syncingCitations ? "正在扫描 AI 引用..." : "🔍 一键核验 AI 引用命中"}
            </button>
          </div>
        </div>

        {showChannelCfg && (
          <form onSubmit={(e) => void handleSaveChannel(e)} style={{ padding: 12, background: "var(--bg-soft, #f8fafc)", borderRadius: 8, marginBottom: 12 }}>
            <div className="grid2" style={{ gap: 10 }}>
              <div className="field">
                <label>通道类型</label>
                <select
                  className="select"
                  value={channel.channel_type}
                  onChange={(e) => setChannel({ ...channel, channel_type: e.target.value as "wordpress" | "webhook" })}
                >
                  <option value="wordpress">WordPress REST API</option>
                  <option value="webhook">通用 HTTP Webhook / 资讯站接口</option>
                </select>
              </div>
              <div className="field">
                <label>通道名称</label>
                <input className="input" value={channel.name} onChange={(e) => setChannel({ ...channel, name: e.target.value })} />
              </div>
              <div className="field">
                <label>接口地址 (Endpoint URL)</label>
                <input
                  className="input"
                  placeholder="https://example.com/wp-json/wp/v2/posts"
                  value={channel.endpoint_url}
                  onChange={(e) => setChannel({ ...channel, endpoint_url: e.target.value })}
                  required
                />
              </div>
              <div className="field">
                <label>{channel.channel_type === "wordpress" ? "WordPress 用户名（选填）" : "备用字段（选填）"}</label>
                <input
                  className="input"
                  value={channel.auth_username}
                  onChange={(e) => setChannel({ ...channel, auth_username: e.target.value })}
                />
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, marginTop: 8, alignItems: "center" }}>
              <input
                className="input"
                type="password"
                style={{ flex: 1 }}
                placeholder={channel.has_token ? "已配置密钥（留空则保持不变）" : "应用密码或 Bearer Token"}
                value={channel.auth_token}
                onChange={(e) => setChannel({ ...channel, auth_token: e.target.value })}
              />
              <button className="btn primary" type="submit" disabled={savingChannel}>
                {savingChannel ? "保存中..." : "保存直发通道"}
              </button>
            </div>
          </form>
        )}

        <form onSubmit={(e) => void handleCreateActionLog(e)} style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <select className="select" style={{ width: 170 }} value={logPlat} onChange={(e) => setLogPlat(e.target.value)}>
            <option value="wechat_mp">微信公众号</option>
            <option value="zhihu">知乎</option>
            <option value="toutiao">今日头条</option>
            <option value="baijiahao">百家号</option>
            <option value="1688">阿里巴巴 1688</option>
            <option value="official_site">企业官网/资讯站</option>
          </select>
          <input
            className="input"
            style={{ flex: 1, minWidth: 240 }}
            placeholder="填写已发布网址 https://...（留空则创建待发布工单）"
            value={logUrl}
            onChange={(e) => setLogUrl(e.target.value)}
          />
          <button className="btn primary" type="submit">
            {logUrl.trim() ? "+ 登记上线 URL" : "+ 新建待发布工单"}
          </button>
        </form>
      </div>

      {pendingLogs.length > 0 && (
        <div className="card">
          <h3 style={{ marginTop: 0 }}>📋 待发布任务清单 ({pendingLogs.length})</h3>
          <p className="sub" style={{ marginBottom: 10 }}>
            轨道 A 可直接推送到自有官网/资讯站；轨道 B 请在浏览器打开对应平台编辑页后，使用「GEO 插件 → 待发布任务」一键填表并回传网址。
          </p>
          <table className="tbl">
            <thead>
              <tr>
                <th>关联稿件</th>
                <th>目标平台</th>
                <th>分发方式</th>
              </tr>
            </thead>
            <tbody>
              {pendingLogs.map((l) => (
                <tr key={l.id}>
                  <td><b>{l.asset_title || l.action_type_label || formatDisplayLabel(ACTION_TYPE_LABELS, l.action_type)}</b></td>
                  <td><span className="tag brand">{formatDisplayLabel(PUBLISH_PLATFORM_LABELS, l.platform)}</span></td>
                  <td>
                    {editingLogId === l.id ? (
                      <div style={{ display: "flex", gap: 6 }}>
                        <input className="input" style={{ minWidth: 200 }} placeholder="https://..." value={editingUrl} onChange={(e) => setEditingUrl(e.target.value)} />
                        <button className="btn sm primary" onClick={() => void handleSaveEditedUrl(l.id)}>保存</button>
                        <button className="btn sm" onClick={() => setEditingLogId(null)}>取消</button>
                      </div>
                    ) : (
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <button
                          className="btn sm primary"
                          disabled={directPublishingId === l.id}
                          onClick={() => {
                            if (!channel.endpoint_url) {
                              setShowChannelCfg(true);
                              onNotify("请先在上方「轨道 A 官网直发配置」填写真实 WordPress 或 Webhook 接口地址后再直发！");
                              return;
                            }
                            void handleDirectPublish(l.id, false);
                          }}
                        >
                          {directPublishingId === l.id ? "推送中..." : "🚀 一键发布到官网"}
                        </button>
                        <button
                          className="btn sm"
                          onClick={() => {
                            setEditingLogId(l.id);
                            setEditingUrl("");
                          }}
                        >
                          ✏️ 回填上线 URL
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <div className="card">
        <h3 style={{ marginTop: 0 }}>📡 已发布链接与 3 / 14 / 30 天三级收录进度灯 ({publishedLogs.length})</h3>
        <table className="tbl">
          <thead>
            <tr>
              <th>稿件 / 动作</th>
              <th>平台</th>
              <th>上线 URL</th>
              <th>第 3 天网页收录</th>
              <th>第 14 天 AI 可见</th>
              <th>第 30 天正式引用</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {publishedLogs.map((l) => (
              <tr key={l.id}>
                <td><b>{l.asset_title || l.action_type_label || formatDisplayLabel(ACTION_TYPE_LABELS, l.action_type)}</b></td>
                <td><span className="tag brand">{formatDisplayLabel(PUBLISH_PLATFORM_LABELS, l.platform)}</span></td>
                <td style={{ fontSize: 12, maxWidth: 220, wordBreak: "break-all" }}>
                  {editingLogId === l.id ? (
                    <div style={{ display: "flex", gap: 6 }}>
                      <input className="input" value={editingUrl} onChange={(e) => setEditingUrl(e.target.value)} />
                      <button className="btn sm primary" onClick={() => void handleSaveEditedUrl(l.id)}>保存</button>
                      <button className="btn sm" onClick={() => setEditingLogId(null)}>取消</button>
                    </div>
                  ) : (
                    <a href={l.published_url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                      {l.published_url} ↗
                    </a>
                  )}
                </td>
                <td>
                  <span className={`tag ${stageBadgeClass(l.indexing_stages?.day3_web_index.status)}`}>
                    {l.indexing_stages?.day3_web_index.label || "待观察"}
                  </span>
                </td>
                <td>
                  <span className={`tag ${stageBadgeClass(l.indexing_stages?.day14_ai_visible.status)}`}>
                    {l.indexing_stages?.day14_ai_visible.label || "待追踪"}
                  </span>
                </td>
                <td>
                  <span className={`tag ${stageBadgeClass(l.indexing_stages?.day30_citation_drop_check.status)}`}>
                    {l.indexing_stages?.day30_citation_drop_check.label || "待追踪"}
                  </span>
                </td>
                <td>
                  <button
                    className="btn sm"
                    onClick={() => {
                      setEditingLogId(l.id);
                      setEditingUrl(l.published_url || "");
                    }}
                  >
                    ✏️ 修改 URL
                  </button>
                </td>
              </tr>
            ))}
            {publishedLogs.length === 0 && (
              <tr>
                <td colSpan={7} style={{ color: "var(--t3)" }}>
                  暂无已发布链接，可在上方填写网址或从「8. 内容创作」送入待发布工单后发布。
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
};
