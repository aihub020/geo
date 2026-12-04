import React, { useState } from "react";
import type { AssetListSummaryItem } from "../services/contentStudioApi";

interface Props {
  open: boolean;
  assets: AssetListSummaryItem[];
  activeAssetId: string | null;
  loading: boolean;
  onClose: () => void;
  onRefresh: () => void;
  onSelectAsset: (assetId: string) => void;
}

const STATUS_TABS = [
  { key: "all", label: "全部" },
  { key: "draft", label: "草稿箱" },
  { key: "compliance_failed", label: "待审核" },
  { key: "ready", label: "待发布" },
  { key: "published", label: "已发布" },
] as const;

const STATUS_LABEL: Record<string, { text: string; cls: string }> = {
  draft: { text: "草稿箱", cls: "neutral" },
  compliance_failed: { text: "待审核/拦截", cls: "danger" },
  ready: { text: "待发布", cls: "ok" },
  published: { text: "已发布", cls: "brand" },
  archived: { text: "已归档", cls: "neutral" },
};

export const AssetDraftDrawer: React.FC<Props> = ({
  open,
  assets,
  activeAssetId,
  loading,
  onClose,
  onRefresh,
  onSelectAsset,
}) => {
  const [filterStatus, setFilterStatus] = useState<string>("all");

  if (!open) return null;

  const filtered =
    filterStatus === "all" ? assets : assets.filter((a) => a.status === filterStatus);

  return (
    <div
      className="card"
      style={{
        marginBottom: 16,
        borderColor: "var(--brand)",
        background: "#fbfdff",
      }}
    >
      <div className="card-head">
        <div>
          <h2>📂 历史稿件与草稿箱（共 {assets.length} 篇 · 持久化不丢失）</h2>
          <p className="sub">随时点击历史稿件恢复正文、结构化代码与质检状态继续编辑</p>
        </div>
        <div className="actions" style={{ gap: 8 }}>
          <button className="btn sm" disabled={loading} onClick={onRefresh}>
            {loading ? "刷新中..." : "🔄 刷新列表"}
          </button>
          <button className="btn sm" onClick={onClose}>
            收起草稿箱
          </button>
        </div>
      </div>

      <div className="tabs" style={{ marginBottom: 10 }}>
        {STATUS_TABS.map((t) => {
          const cnt =
            t.key === "all" ? assets.length : assets.filter((a) => a.status === t.key).length;
          return (
            <button
              key={t.key}
              className={filterStatus === t.key ? "active" : ""}
              onClick={() => setFilterStatus(t.key)}
            >
              {t.label} ({cnt})
            </button>
          );
        })}
      </div>

      {filtered.length === 0 ? (
        <div className="notice info" style={{ margin: 0 }}>
          该状态下暂无历史稿件。点击下方生成按钮后会自动落库保存。
        </div>
      ) : (
        <div style={{ display: "grid", gap: 8, maxHeight: 260, overflowY: "auto" }}>
          {filtered.map((item) => {
            const st = STATUS_LABEL[item.status] || { text: item.status, cls: "neutral" };
            const isSelected = activeAssetId === item.id;
            const rep = (item.compliance_report || {}) as Record<string, unknown>;
            const roleTag = rep.account_role === "observer" ? "观察号" : "官方号";
            return (
              <div
                key={item.id}
                onClick={() => onSelectAsset(item.id)}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 10,
                  padding: "10px 12px",
                  borderRadius: 8,
                  border: `1px solid ${isSelected ? "var(--brand)" : "var(--line)"}`,
                  background: isSelected ? "#eef5ff" : "#fff",
                  cursor: "pointer",
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 700, fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {item.title}
                  </div>
                  <div style={{ fontSize: 11, color: "var(--t3)", marginTop: 2 }}>
                    {roleTag} · {item.created_at ? new Date(item.created_at).toLocaleString() : ""}
                  </div>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
                  <span className={`tag ${st.cls}`}>{st.text}</span>
                  <button className="btn sm" type="button">
                    打开编辑
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
