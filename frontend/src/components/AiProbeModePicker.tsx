import React from "react";
import { type AiProbeModeOption, type AiProbeOptions, type ProbeMode, formatCny } from "../services/probeApi";

interface AiProbeModePickerProps {
  options: AiProbeOptions | null;
  loading: boolean;
  error: string;
  mode: ProbeMode;
  questionCount: number;
  confirmed: boolean;
  onModeChange: (mode: ProbeMode) => void;
  onConfirmedChange: (confirmed: boolean) => void;
}

/**
 * 免费 / 付费实测入口选择器。
 *
 * 硬约束（你定的规则）：
 * - 免费入口不调用任何 AI 接口，只读已采到的官网与公开平台信息，费用恒为 0；
 * - 付费入口才调用 AI，通道与模型原样取你在通道配置里启用的那条，发起前必须勾选确认；
 * - 通道不可用或 Key 未配置时，直接展示后端给出的具体原因，不假装可用。
 */
export const AiProbeModePicker: React.FC<AiProbeModePickerProps> = ({
  options,
  loading,
  error,
  mode,
  questionCount,
  confirmed,
  onModeChange,
  onConfirmedChange,
}) => {
  if (loading) {
    return <div className="notice info">正在读取百炼实测通道状态与计价...</div>;
  }
  if (error) {
    return (
      <div className="notice danger">
        ⚠️ 读不到实测入口状态：{error}
        。此时不会替你猜通道或价格，请先到「系统自查」确认后端与通道是否就绪。
      </div>
    );
  }
  if (!options) {
    return <div className="notice warn">暂无实测入口信息，本次不会发起任何 AI 实测调用。</div>;
  }

  const paid = options.modes.find((m) => m.mode === "paid");

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {options.modes.map((item) => (
        <ModeRow
          key={item.mode}
          item={item}
          selected={mode === item.mode}
          questionCount={questionCount}
          onSelect={() => {
            onModeChange(item.mode);
            if (item.mode === "free") onConfirmedChange(false);
          }}
        />
      ))}
      {mode === "paid" && paid?.available && (
        <label
          style={{
            display: "flex",
            gap: 8,
            alignItems: "flex-start",
            fontSize: 13,
            color: "var(--t2)",
            padding: "8px 10px",
            border: "1px dashed var(--warn)",
            borderRadius: 8,
          }}
        >
          <input type="checkbox" checked={confirmed} onChange={(e) => onConfirmedChange(e.target.checked)} />
          <span>
            我已确认本次用「{paid.model_id}」跑 {questionCount} 个问题，预估花费
            <b> {formatCny(paid.estimated_cost_cny)} </b>
            （单价 {formatCny(paid.unit_cost_cny)}/题，按实际 Token 结算），并同意发起这次付费调用。
          </span>
        </label>
      )}
      {mode === "paid" && (paid?.candidates?.filter((c) => c.billable).length ?? 0) > 0 && (
        <div style={{ fontSize: 12, color: "var(--t3)" }}>
          你配置里带单价的通道（按顺序取第一条可用）：
          {paid?.candidates
            ?.filter((c) => c.billable)
            .map((c) => `${c.channel_name}（${c.model_id}）`)
            .join("、")}
          。想换哪条，在「系统管理 → 通道配置」里改启停即可，代码不会替你改你的配置。
        </div>
      )}
      <div style={{ fontSize: 12, color: "var(--t3)" }}>{options.note}</div>
    </div>
  );
};

const ModeRow: React.FC<{
  item: AiProbeModeOption;
  selected: boolean;
  questionCount: number;
  onSelect: () => void;
}> = ({ item, selected, questionCount, onSelect }) => {
  const disabled = !item.available;
  return (
    <label
      style={{
        display: "flex",
        gap: 10,
        alignItems: "flex-start",
        padding: "10px 12px",
        border: `1px solid ${selected ? "var(--brand)" : "var(--line)"}`,
        borderRadius: 8,
        cursor: disabled ? "not-allowed" : "pointer",
        opacity: disabled ? 0.6 : 1,
        background: selected ? "var(--card-sub)" : "transparent",
      }}
    >
      <input type="radio" checked={selected} disabled={disabled} onChange={onSelect} style={{ marginTop: 3 }} />
      <div style={{ flex: 1 }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <b style={{ fontSize: 14 }}>{item.label}</b>
          <span className={`tag ${item.available ? "ok" : "danger"}`}>{item.available ? "可用" : "不可用"}</span>
          <span className="tag neutral">
            {item.ai_called === false ? "不发 AI 请求" : item.returns_citations ? "可回传引用页" : "只回正文"}
          </span>
          <span className="tag neutral">
            {item.ai_called === false ? "¥0.00（不调用 AI）" : `${formatCny(item.estimated_cost_cny)}（${questionCount} 题预估）`}
          </span>
        </div>
        <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 4 }}>
          {item.ai_called === false
            ? "不调用任何 AI 接口；只读已经采到的官网与公开平台信息，AI 回答与引用区块会标为未实测"
            : item.channel_name
              ? `通道：${item.channel_name} · 模型：${item.model_id} · 单价 ${formatCny(item.unit_cost_cny)}/题`
              : "通道：无"}
        </div>
        {disabled && item.reason && (
          <div style={{ fontSize: 12, color: "var(--danger)", marginTop: 4 }}>原因：{item.reason}</div>
        )}
      </div>
    </label>
  );
};