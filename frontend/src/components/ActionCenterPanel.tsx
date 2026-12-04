import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";

export interface ActionCenterCard {
  id: string;
  priority: string;
  question_id: string;
  question_text: string;
  step1_gap: {
    headline: string;
    ai_channel: string;
    competitor_name: string;
    competitor_rank: number | null;
    self_rank: number | null;
    cited_url: string;
    cited_domain: string;
  };
  step2_evidence: {
    evidence_mode?: string;
    competitor_strength: string;
    missing_category: string;
    missing_attribute: string;
    missing_facts?: Array<{ category: string; label: string; competitor_evidence: string; suggested_attribute: string; plain_reason: string }>;
    cited_url?: string;
    verified_fact_count: number;
    cta_label: string;
  };
  step3_counter: {
    target_query?: string;
    topic: string;
    weakness: string;
    cited_url?: string;
    cta_label: string;
    video_cta_label?: string;
  };
}

interface ActionCenterPanelProps {
  workspaceId: string;
  workspaceName: string;
  onJumpMonitor: () => void;
  onJumpContent: (topic: string, weakness: string, mode?: "compose" | "video3col") => void;
  onFactSaved: () => void;
  onNotify: (msg: string) => void;
}

export const ActionCenterPanel: React.FC<ActionCenterPanelProps> = ({
  workspaceId,
  workspaceName,
  onJumpMonitor,
  onJumpContent,
  onFactSaved,
  onNotify,
}) => {
  const [cards, setCards] = useState<ActionCenterCard[]>([]);
  const [hasProbe, setHasProbe] = useState(false);
  const [loading, setLoading] = useState(false);

  // 快捷补填证据弹窗状态
  const [activeCard, setActiveCard] = useState<ActionCenterCard | null>(null);
  const [factSubject, setFactSubject] = useState("");
  const [factAttr, setFactAttr] = useState("");
  const [factValue, setFactValue] = useState("");
  const [factSource, setFactSource] = useState("");
  const [savingFact, setSavingFact] = useState(false);

  async function loadActionCenter() {
    setLoading(true);
    try {
      const res = await requestApiJson<{ has_probe_data: boolean; cards: ActionCenterCard[] }>(
        API_ENDPOINTS.workspaceActionCenter(workspaceId)
      );
      setHasProbe(Boolean(res?.has_probe_data));
      setCards(res?.cards || []);
    } catch {
      setCards([]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadActionCenter();
  }, [workspaceId]);

  function openQuickFactModal(card: ActionCenterCard) {
    setActiveCard(card);
    setFactSubject(workspaceName);
    setFactAttr(card.step2_evidence.missing_attribute);
    setFactValue("");
    setFactSource("");
  }

  async function handleSaveQuickFact(e: React.FormEvent) {
    e.preventDefault();
    if (!activeCard || !factValue.trim()) return;
    setSavingFact(true);
    try {
      await requestApiJson(API_ENDPOINTS.workspaceFacts(workspaceId), {
        method: "POST",
        body: JSON.stringify({
          category: activeCard.step2_evidence.missing_category || "product_spec",
          subject: factSubject.trim() || workspaceName,
          attribute: factAttr.trim() || activeCard.step2_evidence.missing_attribute,
          raw_value: factValue.trim(),
          source_excerpt: factSource.trim() || "首页行动指挥台快捷核验录入",
          status: "verified",
        }),
      });
      onNotify("已立即补填并核验该证据卡！现在可以直接一键生成反超文章。");
      setActiveCard(null);
      await loadActionCenter();
      onFactSaved();
    } catch (err) {
      onNotify(`补填证据失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSavingFact(false);
    }
  }

  return (
    <div className="card" style={{ marginBottom: 20, borderTop: "3px solid var(--danger)" }}>
      <div className="card-head">
        <div>
          <h2>🎯 行动清单指挥台（看差距 → 补证据 → 去反超）</h2>
          <p className="sub">废除按参数条数凑数的待办，直接把 AI 实测中的竞品排名差距转化为三步反超行动卡</p>
        </div>
        <span className={`tag ${cards.length > 0 ? "danger" : "ok"}`}>
          {cards.length > 0 ? `${cards.length} 张待反超行动卡` : "暂无压制差距"}
        </span>
      </div>

      {loading ? (
        <div className="notice info">正在结合最新 AI 实测与引用网页生成三步反超行动卡...</div>
      ) : !hasProbe ? (
        <div className="notice info" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", margin: 0 }}>
          <span>尚未完成 AI 联网实测，暂时无法定位具体哪家同行压制了我方。请先发起一轮 AI 实测，系统将自动生成逐题三步反超行动卡。</span>
          <button className="btn sm primary" onClick={onJumpMonitor}>🚀 立即去发起 AI 实测 →</button>
        </div>
      ) : cards.length === 0 ? (
        <div className="notice ok" style={{ margin: 0 }}>
          当前实测问题中未发现同行明显压制，继续保持定期复测与新空白词拓展！
        </div>
      ) : (
        <div style={{ display: "grid", gap: 12 }}>
          {cards.map((card) => (
            <div
              key={card.id}
              style={{
                border: "1px solid var(--line)",
                borderRadius: 12,
                padding: 14,
                background: "#fff",
              }}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 10 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <span className={`tag ${card.priority === "高优反超" ? "danger" : "warn"}`}>{card.priority}</span>
                  <b style={{ fontSize: 15 }}>{card.question_text}</b>
                </div>
                <span className="tag neutral">{card.step1_gap.ai_channel}</span>
              </div>

              <div className="grid3" style={{ gap: 10 }}>
                <div className="step-box" style={{ background: "#fff7f7", borderColor: "#f6d2d2" }}>
                  <h4 style={{ color: "var(--danger)" }}>① 看差距</h4>
                  <p style={{ fontSize: 12, marginBottom: 6 }}>{card.step1_gap.headline}</p>
                  {card.step1_gap.cited_url ? (
                    <a
                      href={card.step1_gap.cited_url}
                      target="_blank"
                      rel="noreferrer"
                      style={{ fontSize: 12, color: "var(--brand)" }}
                    >
                      查看 AI 引用的具体网页 ({card.step1_gap.cited_domain || "原链接"}) ↗
                    </a>
                  ) : (
                    <span style={{ fontSize: 12, color: "var(--t3)" }}>本条回答未附外部引用链接</span>
                  )}
                </div>

                <div className="step-box" style={{ background: "#fffbf2", borderColor: "#f3e5c8" }}>
                  <h4 style={{ color: "#b26a00" }}>② 补证据</h4>
                  <p style={{ fontSize: 12, marginBottom: 8 }}>
                    {card.step2_evidence.competitor_strength}；我方正缺「<b>{card.step2_evidence.missing_attribute}</b>」。
                  </p>
                  <button className="btn sm" onClick={() => openQuickFactModal(card)}>
                    ✏️ {card.step2_evidence.cta_label}
                  </button>
                </div>

                <div className="step-box" style={{ background: "#f4fbf7", borderColor: "#bce3d3" }}>
                  <h4 style={{ color: "var(--ok)" }}>③ 去反超</h4>
                  <p style={{ fontSize: 12, marginBottom: 8 }}>
                    带入本问题与刚补齐的证据写一篇结构化反超文章，发稿后自动关联下一轮复测看排名变化。
                  </p>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    <button
                      className="btn sm primary"
                      onClick={() => onJumpContent(card.step3_counter.target_query || card.step3_counter.topic, card.step3_counter.weakness, "compose")}
                    >
                      🚀 {card.step3_counter.cta_label}
                    </button>
                    <button
                      className="btn sm"
                      onClick={() => onJumpContent(card.step3_counter.target_query || card.step3_counter.topic, card.step3_counter.weakness, "video3col")}
                    >
                      🎬 {card.step3_counter.video_cta_label || "一键带入拍短视频脚本 →"}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {activeCard && (
        <div className="modal-mask" onClick={() => setActiveCard(null)}>
          <div className="modal" style={{ maxWidth: 560 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>✏️ 立即补填我方核验证据</h3>
              <button className="btn sm" onClick={() => setActiveCard(null)}>关闭</button>
            </div>
            <form className="modal-body" onSubmit={(e) => void handleSaveQuickFact(e)}>
              <div className="notice info" style={{ marginBottom: 12 }}>
                针对问题「<b>{activeCard.question_text}</b>」，请填写真实可核验的数据（严禁虚构）：
              </div>
              <div className="field">
                <label>产品/主体名称</label>
                <input className="input" value={factSubject} onChange={(e) => setFactSubject(e.target.value)} required />
              </div>
              <div className="field">
                <label>证据指标项</label>
                <input className="input" value={factAttr} onChange={(e) => setFactAttr(e.target.value)} required />
              </div>
              <div className="field">
                <label>我方真实数值 / 资质编号 / 量化案例结果 *</label>
                <textarea
                  className="textarea"
                  rows={3}
                  placeholder="例如：通过 ISO 9001:2015 与 SGS 检测，某食品厂产线稳定运行 18 个月损耗降低 22%"
                  value={factValue}
                  onChange={(e) => setFactValue(e.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label>出处说明（检测报告号 / 官网页 / 客户实测单，选填）</label>
                <input className="input" value={factSource} onChange={(e) => setFactSource(e.target.value)} />
              </div>
              <div className="actions" style={{ justifyContent: "flex-end" }}>
                <button className="btn" type="button" onClick={() => setActiveCard(null)}>取消</button>
                <button className="btn primary" type="submit" disabled={savingFact}>
                  {savingFact ? "正在入库..." : "✅ 保存并立即核验入库"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
