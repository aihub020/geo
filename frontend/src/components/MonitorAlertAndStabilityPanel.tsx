import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";

interface StabilityCluster {
  cluster_id: string;
  primary_question: string;
  stability_status: "stable" | "fluctuating" | "absent" | "untested";
  stability_label: string;
  variant_count: number;
  tested_count: number;
  top_ranked_count: number;
  variants: Array<{
    question_id: string;
    text: string;
    tested: boolean;
    is_top_ranked: boolean;
    rank_position: number | null;
  }>;
}

interface StabilitySummary {
  total_clusters: number;
  stable_count: number;
  fluctuating_count: number;
  absent_count: number;
  untested_count: number;
  clusters: StabilityCluster[];
}

interface AlertWebhookConfig {
  webhook_url: string;
  bot_type: "auto" | "wecom" | "dingtalk" | "feishu";
  patrol_enabled: boolean;
  auto_retest_enabled: boolean;
  patrol_hour: number;
  drop_threshold_pct: number;
  last_patrol_at: string | null;
  last_alert_summary: string;
}

interface MonitorAlertAndStabilityPanelProps {
  workspaceId: string;
  onNotify: (msg: string) => void;
}

export const MonitorAlertAndStabilityPanel: React.FC<MonitorAlertAndStabilityPanelProps> = ({
  workspaceId,
  onNotify,
}) => {
  const [stability, setStability] = useState<StabilitySummary | null>(null);
  const [webhook, setWebhook] = useState<AlertWebhookConfig>({
    webhook_url: "",
    bot_type: "auto",
    patrol_enabled: false,
    auto_retest_enabled: false,
    patrol_hour: 8,
    drop_threshold_pct: 15,
    last_patrol_at: null,
    last_alert_summary: "",
  });
  const [saving, setSaving] = useState(false);
  const [patrolling, setPatrolling] = useState(false);

  async function loadAll() {
    try {
      const [st, wh] = await Promise.all([
        requestApiJson<StabilitySummary>(API_ENDPOINTS.workspaceQuestionsStability(workspaceId)).catch(() => null),
        requestApiJson<AlertWebhookConfig>(API_ENDPOINTS.workspaceAlertWebhook(workspaceId)).catch(() => null),
      ]);
      if (st) setStability(st);
      if (wh) setWebhook(wh);
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadAll();
  }, [workspaceId]);

  async function handleSaveWebhook(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const saved = await requestApiJson<AlertWebhookConfig>(
        API_ENDPOINTS.workspaceAlertWebhook(workspaceId),
        {
          method: "PUT",
          body: JSON.stringify({
            webhook_url: webhook.webhook_url.trim(),
            bot_type: webhook.bot_type,
            patrol_enabled: webhook.patrol_enabled,
            auto_retest_enabled: webhook.auto_retest_enabled,
            patrol_hour: webhook.patrol_hour,
            drop_threshold_pct: webhook.drop_threshold_pct,
          }),
        }
      );
      setWebhook(saved);
      onNotify("已保存群机器人预警与定时巡检配置！");
    } catch (err) {
      onNotify(`保存预警配置失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSaving(false);
    }
  }

  async function handleRunPatrolNow() {
    setPatrolling(true);
    try {
      const res = await requestApiJson<{
        alert_count: number;
        alerts: Array<{ type: string; message: string }>;
        webhook_push?: { sent: boolean; reason?: string };
      }>(API_ENDPOINTS.workspaceAlertWebhookPatrol(workspaceId), { method: "POST" });
      await loadAll();
      if (res.alert_count === 0) {
        onNotify("巡检完成：未发现排名明显掉线、外链失效或错参风险！");
      } else {
        const pushNote = res.webhook_push?.sent
          ? "已推送至群机器人！"
          : `（${res.webhook_push?.reason || "未配置 Webhook 跳过推送"}）`;
        onNotify(`巡检检出 ${res.alert_count} 条异常预警 ${pushNote}`);
      }
    } catch (err) {
      onNotify(`立即巡检失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setPatrolling(false);
    }
  }

  const badgeCls = (s: StabilityCluster["stability_status"]) =>
    s === "stable" ? "ok" : s === "fluctuating" ? "warn" : s === "absent" ? "danger" : "neutral";

  return (
    <div style={{ display: "grid", gap: 20, marginBottom: 20 }}>
      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-head">
          <div>
            <h2>🎯 同题换问法稳定度监测（同题 3 问）</h2>
            <p className="sub">3 次换问法进入前排 ≥ 2 次标为「稳定上榜」，仅 1 次标为「排名波动待巩固」</p>
          </div>
          <div style={{ display: "flex", gap: 6 }}>
            <span className="tag ok">稳定上榜 {stability?.stable_count ?? 0}</span>
            <span className="tag warn">波动待巩固 {stability?.fluctuating_count ?? 0}</span>
            <span className="tag danger">暂未上榜 {stability?.absent_count ?? 0}</span>
          </div>
        </div>
        {!stability || stability.clusters.length === 0 ? (
          <div className="notice info" style={{ margin: 0 }}>
            尚未生成同题 3 问组合。请前往「3. 客户常问词库」点击任意核心问题右侧的「🔁 生成同题 3 问」，再跑一轮实测即可自动统计稳定度。
          </div>
        ) : (
          <table className="tbl">
            <thead>
              <tr>
                <th>核心监测母题（同题 3 问）</th>
                <th>前排命中</th>
                <th>稳定度判定</th>
                <th>同义换问明细</th>
              </tr>
            </thead>
            <tbody>
              {stability.clusters.map((c) => (
                <tr key={c.cluster_id}>
                  <td><b>{c.primary_question}</b></td>
                  <td><b>{c.top_ranked_count} / {c.tested_count || c.variant_count}</b></td>
                  <td><span className={`tag ${badgeCls(c.stability_status)}`}>{c.stability_label}</span></td>
                  <td style={{ fontSize: 12, color: "var(--t2)" }}>
                    {c.variants.map((v, i) => (
                      <div key={v.question_id}>
                        {i + 1}. {v.text.slice(0, 44)}{v.text.length > 44 ? "..." : ""}{" "}
                        {v.tested ? (v.is_top_ranked ? "✅前排" : "❌未进前排") : "⏳待测"}
                      </div>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card" style={{ marginBottom: 0 }}>
        <div className="card-head">
          <div>
            <h2>🔔 定时自动巡检与群机器人主动预警（企业微信 / 钉钉 / 飞书）</h2>
            <p className="sub">排名明显掉线、高权重参考网页失踪或 AI 说错参数时，自动推送大白话预警到工作群</p>
          </div>
          <button className="btn sm primary" disabled={patrolling} onClick={() => void handleRunPatrolNow()}>
            {patrolling ? "正在巡检..." : "⚡ 立即巡检并触发预警"}
          </button>
        </div>
        <form onSubmit={(e) => void handleSaveWebhook(e)} style={{ display: "grid", gap: 10 }}>
          <div className="grid3">
            <div className="field" style={{ marginBottom: 0, gridColumn: "span 2" }}>
              <label>群机器人 Webhook 地址（自动识别企业微信 / 钉钉 / 飞书）</label>
              <input
                className="input"
                placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=... 或钉钉/飞书机器人地址"
                value={webhook.webhook_url}
                onChange={(e) => setWebhook({ ...webhook, webhook_url: e.target.value })}
              />
            </div>
            <div className="field" style={{ marginBottom: 0 }}>
              <label>掉线触发阈值（提及率降幅 %）</label>
              <input
                className="input"
                type="number"
                min={1}
                max={90}
                value={webhook.drop_threshold_pct}
                onChange={(e) => setWebhook({ ...webhook, drop_threshold_pct: Number(e.target.value) || 15 })}
              />
            </div>
          </div>
          <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap", justifyContent: "space-between" }}>
            <div style={{ display: "flex", gap: 16, alignItems: "center", flexWrap: "wrap", fontSize: 13 }}>
              <label style={{ display: "flex", alignItems: "center", gap: 6, cursor: "pointer" }}>
                <input
                  type="checkbox"
                  checked={webhook.patrol_enabled}
                  onChange={(e) => setWebhook({ ...webhook, patrol_enabled: e.target.checked })}
                />
                开启每日定时自动巡检（早 {webhook.patrol_hour}:00）
              </label>
              {webhook.last_patrol_at && (
                <span style={{ color: "var(--t3)", fontSize: 12 }}>
                  上次巡检：{new Date(webhook.last_patrol_at).toLocaleString()} · {webhook.last_alert_summary}
                </span>
              )}
            </div>
            <button className="btn sm" type="submit" disabled={saving}>
              {saving ? "保存中..." : "💾 保存预警配置"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
