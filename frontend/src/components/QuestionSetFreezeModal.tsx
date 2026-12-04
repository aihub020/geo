import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "../services/apiClient";

export interface FreezeCandidateQuestion {
  id: string;
  text: string;
  intent?: string;
  quadrant?: string;
  is_branded?: boolean;
}

interface QuestionSetFreezeModalProps {
  workspaceId: string;
  open: boolean;
  onClose: () => void;
  onFrozen: (createdId?: string) => void;
  onNotify: (msg: string) => void;
}

export const QuestionSetFreezeModal: React.FC<QuestionSetFreezeModalProps> = ({
  workspaceId,
  open,
  onClose,
  onFrozen,
  onNotify,
}) => {
  const [questions, setQuestions] = useState<FreezeCandidateQuestion[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [versionTag, setVersionTag] = useState(() => `V_${new Date().toISOString().slice(0, 10)}`);
  const [quickAddText, setQuickAddText] = useState("");
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  async function loadCandidates() {
    setLoading(true);
    try {
      const list = await requestApiJson<FreezeCandidateQuestion[]>(
        API_ENDPOINTS.workspaceQuestions(workspaceId)
      );
      const nonBranded = (list || []).filter((q) => !q.is_branded);
      setQuestions(nonBranded);
      setSelectedIds(nonBranded.map((q) => q.id));
    } catch (err) {
      onNotify(`加载候选词失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open) {
      void loadCandidates();
    }
  }, [open, workspaceId]);

  if (!open) return null;

  const toggleId = (id: string) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  async function handleQuickAdd() {
    const text = quickAddText.trim();
    if (!text) return;
    try {
      const created = await requestApiJson<FreezeCandidateQuestion>(
        API_ENDPOINTS.workspaceQuestions(workspaceId),
        {
          method: "POST",
          body: JSON.stringify({ text, intent: "supplier", buyer_role: "procurement" }),
        }
      );
      setQuickAddText("");
      setQuestions((prev) => [created, ...prev]);
      setSelectedIds((prev) => [created.id, ...prev]);
      onNotify("已新增并勾选该核心验收问题！");
    } catch (err) {
      onNotify(`新增问题失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleFreeze() {
    if (selectedIds.length === 0) {
      onNotify("请至少勾选 1 道核心验收问题。");
      return;
    }
    setSubmitting(true);
    try {
      const items = selectedIds.map((qid, idx) => ({
        question_id: qid,
        group: idx === 0 && selectedIds.length >= 2 ? "control" : "treatment",
      }));
      const created = await requestApiJson<{ id: string }>(
        API_ENDPOINTS.workspaceQuestionSetFreeze(workspaceId),
        {
          method: "POST",
          body: JSON.stringify({
            version_tag: versionTag.trim() || `V_${new Date().toISOString().slice(0, 10)}`,
            items,
          }),
        }
      );
      onNotify(`已自主锁定 ${selectedIds.length} 道核心监测验收题！`);
      onFrozen(created?.id);
      onClose();
    } catch (err) {
      onNotify(`锁定题集失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal" style={{ maxWidth: 760 }} onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>🔒 自主勾选锁定本期核心监测问题（无黑盒截断）</h3>
          <button className="btn sm" onClick={onClose}>关闭</button>
        </div>
        <div className="modal-body">
          <div style={{ display: "flex", gap: 10, marginBottom: 12, flexWrap: "wrap", alignItems: "center" }}>
            <input
              className="input"
              style={{ maxWidth: 200 }}
              value={versionTag}
              onChange={(e) => setVersionTag(e.target.value)}
              placeholder="版本标签，如 V_2026-12"
            />
            <button className="btn sm" onClick={() => setSelectedIds(questions.map((q) => q.id))}>
              全选 ({questions.length})
            </button>
            <button className="btn sm" onClick={() => setSelectedIds([])}>
              清空
            </button>
            <span style={{ fontSize: 12, color: "var(--t2)" }}>
              已勾选 <b>{selectedIds.length}</b> / {questions.length} 题
            </span>
          </div>

          <div style={{ display: "flex", gap: 8, marginBottom: 12 }}>
            <input
              className="input"
              placeholder="临时补录一道老板最关心的验收问题..."
              value={quickAddText}
              onChange={(e) => setQuickAddText(e.target.value)}
            />
            <button className="btn sm" type="button" onClick={() => void handleQuickAdd()}>
              + 新增并勾选
            </button>
          </div>

          {loading ? (
            <div className="notice info">正在加载候选采购问题...</div>
          ) : questions.length === 0 ? (
            <div className="notice warn">暂无可用非品牌采购问题，请先在上方补录或前往词库挖词。</div>
          ) : (
            <div style={{ maxHeight: "46vh", overflowY: "auto", border: "1px solid var(--line)", borderRadius: 10 }}>
              {questions.map((q) => {
                const checked = selectedIds.includes(q.id);
                return (
                  <label
                    key={q.id}
                    style={{
                      display: "flex",
                      alignItems: "center",
                      gap: 10,
                      padding: "9px 12px",
                      borderBottom: "1px solid var(--line)",
                      cursor: "pointer",
                      background: checked ? "var(--brand-tint)" : "#fff",
                    }}
                  >
                    <input type="checkbox" checked={checked} onChange={() => toggleId(q.id)} />
                    <span style={{ flex: 1, fontSize: 13 }}>{q.text}</span>
                    {q.quadrant && <span className="tag neutral">{q.quadrant}</span>}
                  </label>
                );
              })}
            </div>
          )}

          <div className="actions" style={{ marginTop: 14, justifyContent: "flex-end" }}>
            <button className="btn" onClick={onClose}>取消</button>
            <button
              className="btn primary"
              disabled={submitting || selectedIds.length === 0}
              onClick={() => void handleFreeze()}
            >
              {submitting ? "正在锁定..." : `确认锁定 ${selectedIds.length} 道核心监测题`}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
