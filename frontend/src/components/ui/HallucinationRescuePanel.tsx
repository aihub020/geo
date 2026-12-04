import React, { useState } from "react";
import { API_ENDPOINTS, REQUEST_CONFIG } from "../../config/apiConfig";
import { MENTION_STANCE_LABELS, formatDisplayLabel } from "../../config/displayLabels";
import { requestApiJson } from "../../services/apiClient";
import { HallucinationRiskItem } from "./EvidenceDetailView";

interface HallucinationRescuePanelProps {
  workspaceId: string;
  workspaceName: string;
  defaultWebsite?: string;
  hallucinations: HallucinationRiskItem[];
  onDrillDown: () => void;
  onJumpContent: (topic: string, weakness?: string) => void;
  onNotify: (msg: string) => void;
}

export const HallucinationRescuePanel: React.FC<HallucinationRescuePanelProps> = ({
  workspaceId,
  workspaceName: _workspaceName,
  defaultWebsite,
  hallucinations,
  onDrillDown,
  onJumpContent,
  onNotify,
}) => {
  const [counterDraftId, setCounterDraftId] = useState<string | null>(null);
  const [cleanupLoadingKey, setCleanupLoadingKey] = useState<string | null>(null);
  const [counterDraftModal, setCounterDraftModal] = useState<{ title: string; content: string; nextStep?: string } | null>(null);

  async function handleGenerateCleanupDoc(
    h: HallucinationRiskItem,
    cleanupKind: "own_page" | "third_party_yellowpage" | "dead_or_homonym"
  ) {
    const key = `${h.mention_id}:${cleanupKind}`;
    setCleanupLoadingKey(key);
    try {
      const firstConflict = h.conflicts?.[0];
      const firstSource = h.suspected_misleading_sources?.[0];
      const res = await requestApiJson<{ title: string; content: string; next_step: string }>(
        API_ENDPOINTS.workspaceHallucinationsCleanupDoc(workspaceId),
        {
          method: "POST",
          body: JSON.stringify({
            cleanup_kind: cleanupKind,
            wrong_claim: firstConflict?.actual || h.answer_excerpt || h.question_text,
            correct_claim: firstConflict?.expected || "",
            misleading_url: firstSource?.raw_url || defaultWebsite || "",
            platform_name: firstSource?.domain || "",
          }),
        }
      );
      setCounterDraftModal({
        title: res.title,
        content: res.content,
        nextStep: res.next_step,
      });
      onNotify(`已生成「${res.title}」，可直接复制发送或发布！`);
    } catch (err) {
      onNotify(`生成清理文书失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCleanupLoadingKey(null);
    }
  }

  async function handleGenerateCounterAttack(h: HallucinationRiskItem) {
    setCounterDraftId(h.mention_id);
    try {
      const targetUrl =
        h.suspected_misleading_sources?.[0]?.raw_url ||
        defaultWebsite ||
        "https://example.com";
      const res = await requestApiJson<{
        asset: { id: string; title: string; content: string };
      }>(
        API_ENDPOINTS.workspaceAssetsGenerateCounterAttack(workspaceId),
        {
          method: "POST",
          body: JSON.stringify({
            competitor_url: targetUrl,
            question_text: h.question_text,
          }),
        },
        REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
      );
      setCounterDraftModal({
        title: res.asset?.title || "急救纠偏澄清稿",
        content: res.asset?.content || "",
      });
      onNotify("已生成并落库「急救纠偏澄清稿」，可直接预览或前往内容车间精修！");
    } catch (err) {
      onNotify(`生成急救纠偏稿失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCounterDraftId(null);
    }
  }

  return (
    <>
      <div className="card">
        <div className="card-head">
          <div>
            <h2>高危错参误导 / 负面幻觉排雷区</h2>
            <p className="sub">左绿为我方核验真实口径，右红为 AI 错误原话与疑似误导网页</p>
          </div>
          <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
            <button className="btn sm" onClick={onDrillDown}>
              下钻排雷明细
            </button>
            <span className="tag danger">{hallucinations.length} 条待排雷</span>
          </div>
        </div>
        {hallucinations.length === 0 ? (
          <div className="notice ok">当前未检出高危错参或负面幻觉记录！</div>
        ) : (
          hallucinations.map((h) => {
            const firstConflict = h.conflicts?.[0];
            const firstSource = h.suspected_misleading_sources?.[0];
            return (
              <div key={h.mention_id} style={{ marginBottom: 14 }}>
                <div className="compare-2">
                  <div className="cmp-box good">
                    <div style={{ fontWeight: 700, color: "var(--ok)", marginBottom: 6 }}>
                      ✅ 我方真实资料标准口径（{h.entity_name}）
                    </div>
                    <span className="hl-good">
                      {firstConflict?.expected || `问题「${h.question_text}」请以企业核验事实卡为准`}
                    </span>
                  </div>
                  <div className="cmp-box bad">
                    <div style={{ fontWeight: 700, color: "var(--danger)", marginBottom: 6 }}>
                      ❌ AI 说错的信息 / 负面提醒（{formatDisplayLabel(MENTION_STANCE_LABELS, h.stance)}）
                    </div>
                    <span className="hl-bad">
                      {firstConflict?.actual || h.answer_excerpt || "检出口径冲突"}
                    </span>
                    {firstSource && (
                      <div style={{ fontSize: 12, marginTop: 6 }}>
                        疑似误导信源：
                        <a href={firstSource.raw_url} target="_blank" rel="noreferrer" style={{ color: "var(--brand)" }}>
                          {firstSource.raw_url} ↗
                        </a>
                      </div>
                    )}
                  </div>
                </div>
                <div style={{ marginTop: 8, display: "flex", justifyContent: "flex-end", gap: 6, flexWrap: "wrap" }}>
                  <button
                    className="btn sm"
                    disabled={cleanupLoadingKey === `${h.mention_id}:own_page`}
                    onClick={() => void handleGenerateCleanupDoc(h, "own_page")}
                  >
                    🛠️ ① 自家旧页改页待办
                  </button>
                  <button
                    className="btn sm"
                    disabled={cleanupLoadingKey === `${h.mention_id}:third_party_yellowpage`}
                    onClick={() => void handleGenerateCleanupDoc(h, "third_party_yellowpage")}
                  >
                    📩 ② 黄页实名更正申诉函
                  </button>
                  <button
                    className="btn sm"
                    disabled={cleanupLoadingKey === `${h.mention_id}:dead_or_homonym`}
                    onClick={() => void handleGenerateCleanupDoc(h, "dead_or_homonym")}
                  >
                    📢 ③ 死链/同名主体澄清声明
                  </button>
                  <button
                    className="btn sm primary"
                    disabled={counterDraftId === h.mention_id}
                    onClick={() => void handleGenerateCounterAttack(h)}
                  >
                    {counterDraftId === h.mention_id ? "正在生成急救稿..." : "⚡ 生成急救纠偏稿"}
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      {counterDraftModal && (
        <div className="modal-mask" onClick={() => setCounterDraftModal(null)}>
          <div className="modal" style={{ maxWidth: 780 }} onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>🚑 急救纠偏澄清稿已生成并入库</h3>
              <button className="btn sm" onClick={() => setCounterDraftModal(null)}>关闭</button>
            </div>
            <div className="modal-body">
              <div style={{ fontWeight: 700, marginBottom: 8 }}>{counterDraftModal.title}</div>
              <pre className="pre-box" style={{ maxHeight: "55vh", overflowY: "auto", whiteSpace: "pre-wrap" }}>
                {counterDraftModal.content}
              </pre>
              <div className="actions" style={{ marginTop: 12, justifyContent: "flex-end" }}>
                <button
                  className="btn sm"
                  onClick={() => {
                    void navigator.clipboard.writeText(counterDraftModal.content);
                    onNotify("已复制急救纠偏稿全文！");
                  }}
                >
                  📋 复制全文
                </button>
                <button
                  className="btn sm primary"
                  onClick={() => {
                    const t = counterDraftModal.title;
                    setCounterDraftModal(null);
                    onJumpContent(t);
                  }}
                >
                  去内容车间继续精修 →
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
