import React, { useEffect, useState } from "react";
import { message } from "antd";
import type { QuestionSetItem } from "../../services/questionApi";
import {
  ChannelSummaryItem,
  ExecutionMode,
  RunEstimateResult,
  RunType,
  createAndExecuteRun,
  estimateRun,
} from "../../services/runApi";
import { judgeRun } from "../../services/judgeApi";

interface InlineCostConfirmProps {
  visible: boolean;
  workspaceId: string | null;
  workspaceName: string;
  questionSets: QuestionSetItem[];
  channels: ChannelSummaryItem[];
  onClose: () => void;
  onCompleted: () => void;
}

export const InlineCostConfirm: React.FC<InlineCostConfirmProps> = ({
  visible,
  workspaceId,
  workspaceName,
  questionSets,
  channels,
  onClose,
  onCompleted,
}) => {
  const frozenSets = questionSets.filter((qs) => qs.is_frozen);
  const availableSets = frozenSets.length > 0 ? frozenSets : questionSets;
  const activeChannels = channels.filter((c) => c.is_active);

  const [questionSetId, setQuestionSetId] = useState<string>("");
  const [channelKey, setChannelKey] = useState<string>("");
  const [runType, setRunType] = useState<RunType>("retest");
  const [repeats, setRepeats] = useState<number>(3);
  const [executionMode, setExecutionMode] = useState<ExecutionMode>("mock");
  const [confirmLiveCost, setConfirmLiveCost] = useState<boolean>(false);
  const [estimate, setEstimate] = useState<RunEstimateResult | null>(null);
  const [estimating, setEstimating] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);

  useEffect(() => {
    if (!questionSetId && availableSets.length > 0) {
      setQuestionSetId(availableSets[0].id);
    }
  }, [availableSets, questionSetId]);

  useEffect(() => {
    if (!channelKey && activeChannels.length > 0) {
      setChannelKey(activeChannels[0].channel_key);
    }
  }, [activeChannels, channelKey]);

  useEffect(() => {
    if (!visible || !workspaceId || !questionSetId || !channelKey) return;
    let cancelled = false;
    setEstimating(true);
    estimateRun(workspaceId, {
      question_set_id: questionSetId,
      channel_key: channelKey,
      repeats,
    })
      .then((res) => {
        if (!cancelled) setEstimate(res);
      })
      .catch(() => {
        if (!cancelled) setEstimate(null);
      })
      .finally(() => {
        if (!cancelled) setEstimating(false);
      });
    return () => {
      cancelled = true;
    };
  }, [visible, workspaceId, questionSetId, channelKey, repeats]);

  if (!visible) return null;

  const handleConfirm = async () => {
    if (!workspaceId || !questionSetId || !channelKey) {
      message.warning("请先确保工作区已创建并冻结问题集，且存在可用通道。");
      return;
    }
    if (executionMode === "live" && !confirmLiveCost) {
      message.warning("真实在线模式必须先勾选费用确认框。");
      return;
    }
    setSubmitting(true);
    try {
      const run = await createAndExecuteRun(workspaceId, {
        question_set_id: questionSetId,
        channel_key: channelKey,
        run_type: runType,
        repeats,
        execution_mode: executionMode,
        confirm_live_cost: executionMode === "live" ? confirmLiveCost : false,
      });
      await judgeRun(run.id);
      message.success(`批次 ${run.id.slice(0, 8)} 采集与自动判定已完成。`);
      onCompleted();
      onClose();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "发起采样失败");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="confirm-panel">
      <h2>确认重新采样 · 预算与最小可检测变化（MDE）闸门核对</h2>
      <p style={{ margin: "0 0 12px", fontSize: 14, color: "var(--t2)" }}>
        工作区「{workspaceName}」执行前核对：默认使用零费用本地模拟模式（Mock），如需调用真实在线大模型请手动切换并二次确认。
      </p>

      <div className="confirm-grid">
        <div>
          <label style={{ fontSize: 12, color: "var(--t3)", display: "block", marginBottom: 4 }}>
            考核问题集
          </label>
          <select
            className="sb-proj-select"
            value={questionSetId}
            onChange={(e) => setQuestionSetId(e.target.value)}
          >
            {availableSets.length === 0 ? (
              <option value="">暂无问题集（请先前往问题库创建）</option>
            ) : (
              availableSets.map((qs) => (
                <option key={qs.id} value={qs.id}>
                  {qs.version_tag}（{qs.items_snapshot.length} 题{qs.is_frozen ? " · 已冻结" : ""}）
                </option>
              ))
            )}
          </select>
        </div>

        <div>
          <label style={{ fontSize: 12, color: "var(--t3)", display: "block", marginBottom: 4 }}>
            采集通道
          </label>
          <select
            className="sb-proj-select"
            value={channelKey}
            onChange={(e) => setChannelKey(e.target.value)}
          >
            {activeChannels.map((ch) => (
              <option key={ch.channel_key} value={ch.channel_key}>
                {ch.name}（{ch.kind}）
              </option>
            ))}
          </select>
        </div>

        <div>
          <label style={{ fontSize: 12, color: "var(--t3)", display: "block", marginBottom: 4 }}>
            批次类型 / 每题轮次 / 执行模式
          </label>
          <div style={{ display: "flex", gap: 6 }}>
            <select
              className="sb-proj-select"
              value={runType}
              onChange={(e) => setRunType(e.target.value as RunType)}
            >
              <option value="baseline">基线摸底</option>
              <option value="retest">同口径复测</option>
              <option value="explore">探索采样</option>
            </select>
            <select
              className="sb-proj-select"
              value={repeats}
              onChange={(e) => setRepeats(Number(e.target.value))}
              style={{ width: 92 }}
            >
              <option value={1}>1 轮</option>
              <option value={3}>3 轮</option>
              <option value={5}>5 轮</option>
            </select>
            <select
              className="sb-proj-select"
              value={executionMode}
              onChange={(e) => {
                setExecutionMode(e.target.value as ExecutionMode);
                setConfirmLiveCost(false);
              }}
              style={{ width: 112 }}
            >
              <option value="mock">Mock 零费</option>
              <option value="live">Live 真实</option>
            </select>
          </div>
        </div>
      </div>

      {estimate && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(4, minmax(0, 1fr))",
            gap: 12,
            padding: "12px 14px",
            background: "var(--card-sub)",
            border: "1px solid var(--line)",
            borderRadius: 8,
            marginBottom: 14,
            fontSize: 13,
          }}
        >
          <div>
            <span style={{ color: "var(--t3)", display: "block" }}>预计调用次数</span>
            <strong>
              {estimate.total_calls} 次（{estimate.question_count} 题 × {estimate.repeats} 轮）
            </strong>
          </div>
          <div>
            <span style={{ color: "var(--t3)", display: "block" }}>预估费用 / 本月余额</span>
            <strong>
              {executionMode === "mock"
                ? "¥ 0.00（Mock 模式）"
                : `¥ ${estimate.estimated_cost_cny.toFixed(2)} / 余 ¥ ${estimate.remaining_budget_cny.toFixed(2)}`}
            </strong>
          </div>
          <div>
            <span style={{ color: "var(--t3)", display: "block" }}>最小可检测变化（MDE）</span>
            <strong>
              {estimate.mde_snapshot.mde_abs !== null
                ? `±${(estimate.mde_snapshot.mde_abs * 100).toFixed(1)}pp`
                : "样本不足"}
            </strong>
          </div>
          <div>
            <span style={{ color: "var(--t3)", display: "block" }}>样本充分度评估</span>
            <strong>{estimate.mde_snapshot.message}</strong>
          </div>
        </div>
      )}

      <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        {executionMode === "live" ? (
          <label style={{ fontSize: 13, color: "var(--danger)", fontWeight: 600, marginRight: "auto" }}>
            <input
              type="checkbox"
              checked={confirmLiveCost}
              onChange={(e) => setConfirmLiveCost(e.target.checked)}
              style={{ marginRight: 6 }}
            />
            我已确认本次将调用真实在线 API 并承担预估费用
          </label>
        ) : (
          <span style={{ fontSize: 13, color: "var(--t3)", marginRight: "auto" }}>
            {estimating ? "正在向后端请求 MDE 与费用估算..." : "原始回答只增不改，失败请求不计入分母。"}
          </span>
        )}
        <button type="button" className="geo-btn" onClick={onClose} disabled={submitting}>
          暂不采集
        </button>
        <button
          type="button"
          className="geo-btn primary"
          onClick={handleConfirm}
          disabled={submitting || !questionSetId || !channelKey || (executionMode === "live" && !confirmLiveCost)}
        >
          {submitting ? "正在采集与判定..." : "确认执行采样"}
        </button>
      </div>
    </div>
  );
};
