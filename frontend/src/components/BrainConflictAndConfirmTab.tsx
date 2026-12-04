import React, { useEffect, useState } from "react";
import {
  ConflictGapAuditData,
  clientConfirmFactApi,
  fetchConflictGapAuditApi,
} from "../services/factBrainApi";

interface FactRowLite {
  id: string;
  category: string;
  subject: string;
  attribute: string;
  raw_value: string;
  unit?: string | null;
  status: string;
}

interface BrainConflictAndConfirmTabProps {
  workspaceId: string;
  facts: FactRowLite[];
  onReloadFacts: () => Promise<void>;
  onNotify: (msg: string) => void;
}

export const BrainConflictAndConfirmTab: React.FC<BrainConflictAndConfirmTabProps> = ({
  workspaceId,
  facts,
  onReloadFacts,
  onNotify,
}) => {
  const [audit, setAudit] = useState<ConflictGapAuditData | null>(null);
  const [loading, setLoading] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editVal, setEditVal] = useState("");
  const [filterMode, setFilterMode] = useState<"all" | "pending" | "spec">("all");

  const signedCount = facts.filter((f) => f.status === "client_signed").length;
  const filteredFacts = facts.filter((f) => {
    if (filterMode === "pending") return f.status !== "client_signed";
    if (filterMode === "spec") return f.category === "product_spec";
    return true;
  });

  async function loadAudit() {
    setLoading(true);
    try {
      const res = await fetchConflictGapAuditApi(workspaceId);
      setAudit(res);
    } catch {
      setAudit(null);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void loadAudit();
  }, [workspaceId, facts.length]);

  async function handleConfirm(factId: string) {
    try {
      await clientConfirmFactApi(workspaceId, factId, { action: "confirm", signed_by: "客户在线确认" });
      await onReloadFacts();
      onNotify("✅ 已标记「信息属实」并完成客户签收！");
    } catch (err) {
      onNotify(`操作失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleRejectSubmit(factId: string) {
    try {
      await clientConfirmFactApi(workspaceId, factId, {
        action: "reject",
        raw_value: editVal.trim() || undefined,
      });
      setEditingId(null);
      setEditVal("");
      await onReloadFacts();
      onNotify("已提交修正意见，内部运营将复核更新！");
    } catch (err) {
      onNotify(`操作失败：${err instanceof Error ? err.message : String(err)}`);
    }
  }

  return (
    <div className="col">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>🔍 《全网参数冲突与缺口提醒表》</h2>
            <p className="sub">自动比对官网抓取、上传画册与外部平台公开摘要，标出数值/年份冲突及官网图片盲区</p>
          </div>
          <button className="btn sm primary" disabled={loading} onClick={() => void loadAudit()}>
            {loading ? "核查中..." : "🔄 重新全网核查"}
          </button>
        </div>

        {audit && (
          <div className="col">
            {audit.conflicts.length === 0 ? (
              <div className="notice ok">✅ 暂未发现官网、文档与外部平台之间的数字/年份冲突。</div>
            ) : (
              <div>
                <h3 style={{ fontSize: 14, color: "var(--danger)", marginBottom: 8 }}>⚠️ 参数与口径冲突 ({audit.conflicts.length})</h3>
                {audit.conflicts.map((c, idx) => (
                  <div key={idx} className="notice danger" style={{ marginBottom: 6 }}>
                    <b>[{c.attribute}]</b> {c.detail}
                  </div>
                ))}
              </div>
            )}

            {audit.gaps.length === 0 ? (
              <div className="notice ok">✅ 行业核心技术指标与官网可读性检查全部完整！</div>
            ) : (
              <div>
                <h3 style={{ fontSize: 14, color: "var(--warn)", marginBottom: 8 }}>📌 资料与官网可读性缺口 ({audit.gaps.length})</h3>
                {audit.gaps.map((g, idx) => (
                  <div key={idx} className="notice warn" style={{ marginBottom: 6 }}>
                    <b>[{g.item}]</b> {g.detail}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>✍️ 企业资料逐项核对签收清单（已签收 {signedCount} / {facts.length} 条）</h2>
            <p className="sub">只有确认属实的企业参数、认证与案例，才会被用于生成 GEO 文章与官网 AI 引导代码；发现错误可直接在此修改</p>
          </div>
          <div className="actions" style={{ gap: 6 }}>
            <button className={`btn sm ${filterMode === "all" ? "primary" : ""}`} onClick={() => setFilterMode("all")}>
              全部 ({facts.length})
            </button>
            <button className={`btn sm ${filterMode === "pending" ? "primary" : ""}`} onClick={() => setFilterMode("pending")}>
              仅看待确认 ({facts.length - signedCount})
            </button>
            <button className={`btn sm ${filterMode === "spec" ? "primary" : ""}`} onClick={() => setFilterMode("spec")}>
              仅看规格参数 ({facts.filter((f) => f.category === "product_spec").length})
            </button>
          </div>
        </div>
        {filteredFacts.length === 0 ? (
          <div className="notice info">当前筛选条件下暂无待确认的企业资料。</div>
        ) : (
          <table className="tbl">
            <thead>
              <tr><th>型号/对象</th><th>指标</th><th>当前录入值</th><th>确认状态</th><th style={{ width: 240 }}>核对签收</th></tr>
            </thead>
            <tbody>
              {filteredFacts.map((f) => (
                <tr key={f.id}>
                  <td><b>{f.subject}</b></td>
                  <td>{f.attribute}</td>
                  <td>
                    {editingId === f.id ? (
                      <div style={{ display: "flex", gap: 6 }}>
                        <input className="input" value={editVal} onChange={(e) => setEditVal(e.target.value)} placeholder="输入正确数值" />
                        <button className="btn sm primary" onClick={() => void handleRejectSubmit(f.id)}>提交修改</button>
                        <button className="btn sm" onClick={() => setEditingId(null)}>取消</button>
                      </div>
                    ) : (
                      <span>{f.raw_value} {f.unit || ""}</span>
                    )}
                  </td>
                  <td>
                    <span className={`tag ${f.status === "client_signed" ? "ok" : f.status === "rejected" ? "danger" : "neutral"}`}>
                      {f.status === "client_signed" ? "✓ 客户已确认属实" : f.status === "rejected" ? "已驳回待改" : "待确认"}
                    </span>
                  </td>
                  <td>
                    <div className="actions" style={{ gap: 6 }}>
                      <button
                        className="btn sm primary"
                        disabled={f.status === "client_signed"}
                        onClick={() => void handleConfirm(f.id)}
                      >
                        √ 信息属实
                      </button>
                      <button
                        className="btn sm"
                        onClick={() => {
                          setEditingId(f.id);
                          setEditVal(f.raw_value);
                        }}
                      >
                        × 有误，修改
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
};
