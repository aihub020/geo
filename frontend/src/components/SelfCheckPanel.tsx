import React, { useCallback, useEffect, useState } from "react";
import {
  DATA_HEALTH_LABELS,
  RUN_STATUS_LABELS,
  RUN_TYPE_LABELS,
  formatDisplayLabel,
} from "../config/displayLabels";
import {
  SelfCheckData,
  SelfCheckItem,
  SELF_CHECK_STATE_LABEL,
  fetchSelfCheck,
} from "../services/selfCheckApi";

/**
 * 系统自查面板：只展示后端取证结果，不在前端二次推断“应该没问题”。
 * 目的就是用户那句要求——底层没启动、失败了，要在这里看得见，而不是靠报告里编话。
 */
export const SelfCheckPanel: React.FC = () => {
  const [data, setData] = useState<SelfCheckData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setData(await fetchSelfCheck());
    } catch (err) {
      setData(null);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const levelTag = (level: string) => (
    <span className={`tag ${level === "ok" ? "ok" : level === "warn" ? "warn" : "danger"}`}>
      {level === "ok" ? "就绪" : level === "warn" ? "注意" : "失败"}
    </span>
  );

  const renderChecks = (items: SelfCheckItem[]) => (
    <table className="tbl">
      <thead>
        <tr>
          <th>检查项</th>
          <th>状态</th>
          <th>取证结果</th>
          <th>怎么修</th>
        </tr>
      </thead>
      <tbody>
        {items.map((it) => (
          <tr key={it.id}>
            <td>
              <b>{it.name}</b>
            </td>
            <td>
              {levelTag(it.level)}
              <span style={{ fontSize: 12, color: "var(--t3)", marginLeft: 6 }}>
                {SELF_CHECK_STATE_LABEL[it.state] || it.state}
              </span>
            </td>
            <td style={{ fontSize: 13 }}>{it.detail || "—"}</td>
            <td style={{ fontSize: 12, color: "var(--t3)" }}>{it.level === "ok" ? "—" : it.fix || "—"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  if (loading && !data) {
    return (
      <div className="card">
        <div className="card-head">
          <h2>系统自查</h2>
        </div>
        <p className="sub">正在探活依赖项与读取运行记录…</p>
      </div>
    );
  }

  if (error && !data) {
    return (
      <div className="card">
        <div className="card-head">
          <div>
            <h2>系统自查</h2>
            <p className="sub">自查接口本身没跑通，下面就是原始报错，不做掩盖</p>
          </div>
          <button className="btn sm primary" onClick={() => void load()}>
            重试
          </button>
        </div>
        <div className="notice danger">{error}</div>
      </div>
    );
  }

  if (!data) return null;

  const requiredItems = data.checks.filter((c) => c.required);
  const optionalItems = data.checks.filter((c) => !c.required);
  const verdictClass =
    data.summary.fail > 0 ? "danger" : data.summary.required_unavailable > 0 ? "danger" : data.summary.warn > 0 ? "warn" : "ok";

  return (
    <div className="col">
      <div className="card">
        <div className="card-head">
          <div>
            <h2>🩺 系统自查：底层到底有没有跑起来</h2>
            <p className="sub">取证时间：{data.generated_at}｜只报事实，没有数据就写没有数据</p>
          </div>
          <button className="btn sm primary" onClick={() => void load()} disabled={loading}>
            {loading ? "自查中…" : "重新自查"}
          </button>
        </div>
        <div className={`notice ${verdictClass}`}>{data.verdict}</div>
        <div className="grid3" style={{ marginTop: 12 }}>
          <div className="kpi ok">
            <div className="kpi-label">
              <span>就绪项</span>
              <span className="tag ok">{data.summary.ok}</span>
            </div>
          </div>
          <div className="kpi warn">
            <div className="kpi-label">
              <span>需注意</span>
              <span className="tag warn">{data.summary.warn}</span>
            </div>
            <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 8 }}>
              关键不可用 {data.summary.required_unavailable} 项；可选未启动 {data.summary.optional_not_started} 项
            </div>
          </div>
          <div className="kpi">
            <div className="kpi-label">
              <span>失败</span>
              <span className={`tag ${data.summary.fail > 0 ? "danger" : "neutral"}`}>{data.summary.fail}</span>
            </div>
            <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 8 }}>
              最近失败事件：{data.failures.length} 条
            </div>
          </div>
        </div>
      </div>

      {error && data && <div className="notice warn">本次刷新失败，下面是上一次成功取证的结果：{error}</div>}

      <div className="card">
        <div className="card-head">
          <div>
            <h2>关键能力（缺了就出不了真实数据）</h2>
            <p className="sub">数据库、日志、免费实测入口、正文抽取、动态抓取</p>
          </div>
        </div>
        {renderChecks(requiredItems)}
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>可选增强（没开不影响出报告，但相关功能会缺）</h2>
            <p className="sub">付费实测入口、文档解析、本地搜索/监控/订阅容器</p>
          </div>
        </div>
        {renderChecks(optionalItems)}
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>AI 通道与计费口径</h2>
            <p className="sub">Key 是否就绪、是否回传引用页、单价都取自后端通道配置</p>
          </div>
        </div>
        <table className="tbl">
          <thead>
            <tr>
              <th>通道</th>
              <th>模型</th>
              <th>启用</th>
              <th>Key</th>
              <th>引用页</th>
              <th>单价</th>
            </tr>
          </thead>
          <tbody>
            {data.channels.map((ch) => (
              <tr key={ch.channel_key}>
                <td>
                  <b>{ch.name}</b>
                </td>
                <td style={{ fontSize: 12 }}>{ch.model_id || "—"}</td>
                <td>
                  <span className={`tag ${ch.is_active ? "ok" : "neutral"}`}>{ch.is_active ? "启用" : "停用"}</span>
                </td>
                <td>
                  <span className={`tag ${ch.api_key_ready ? "ok" : "warn"}`}>{ch.api_key_ready ? "就绪" : ch.api_key_env || "缺 Key"}</span>
                </td>
                <td style={{ fontSize: 12 }}>{ch.returns_citations ? "可回传" : "不回传"}</td>
                <td style={{ fontSize: 12 }}>{ch.unit_cost_cny > 0 ? `¥${ch.unit_cost_cny.toFixed(4)}/题` : "免费"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>预算与最近运行</h2>
            <p className="sub">
              本月预算合计 ¥{data.budget.total_budget_cny.toFixed(2)}，已花费 ¥{data.budget.total_spent_cny.toFixed(2)}
            </p>
          </div>
        </div>
        <table className="tbl">
          <thead>
            <tr>
              <th>运行</th>
              <th>工作区</th>
              <th>类型 / 状态</th>
              <th>预估 / 实扣</th>
              <th>时间</th>
            </tr>
          </thead>
          <tbody>
            {data.recent_runs.length === 0 && (
              <tr>
                <td colSpan={5} style={{ fontSize: 13, color: "var(--t3)" }}>
                  库里没有任何运行记录——不是“正在跑”，是真的还没跑过。
                </td>
              </tr>
            )}
            {data.recent_runs.map((r) => (
              <tr key={r.run_id}>
                <td style={{ fontSize: 12 }}>{r.run_id.slice(0, 8)}</td>
                <td style={{ fontSize: 12 }}>{r.workspace_id.slice(0, 8)}</td>
                <td style={{ fontSize: 12 }}>
                  {formatDisplayLabel(RUN_TYPE_LABELS, r.run_type)} /{" "}
                  <span className={`tag ${r.status === "completed" ? "ok" : r.status === "budget_rejected" ? "warn" : "neutral"}`}>
                    {formatDisplayLabel(RUN_STATUS_LABELS, r.status)}
                  </span>
                </td>
                <td style={{ fontSize: 12 }}>
                  ¥{r.estimated_cost_cny.toFixed(4)} / ¥{r.actual_cost_cny.toFixed(4)}
                </td>
                <td style={{ fontSize: 12 }}>{r.created_at.replace("T", " ").slice(0, 19)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>AI 实测历史</h2>
            <p className="sub">每家企业最近一次实测用的入口、引用条数和花费</p>
          </div>
        </div>
        <table className="tbl">
          <thead>
            <tr>
              <th>企业</th>
              <th>入口</th>
              <th>状态</th>
              <th>引用 / 花费</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            {data.probe_history.length === 0 && (
              <tr>
                <td colSpan={5} style={{ fontSize: 13, color: "var(--t3)" }}>
                  还没有任何企业跑过 AI 实测。报告里的 AI 原话为空，就是因为这个，不是模型答了被藏起来。
                </td>
              </tr>
            )}
            {data.probe_history.map((p) => (
              <tr key={`${p.workspace_id}-${p.finished_at}`}>
                <td style={{ fontSize: 13 }}>{p.workspace_name}</td>
                <td style={{ fontSize: 12 }}>
                  {p.mode === "paid" ? "付费" : p.mode === "free" ? "免费" : "未知"}
                  <br />
                  <span style={{ color: "var(--t3)" }}>{p.channel_name || "—"}</span>
                </td>
                <td>
                  <span className={`tag ${p.status === "ok" ? "ok" : p.status === "skipped" ? "neutral" : "warn"}`}>
                    {p.status ? formatDisplayLabel(RUN_STATUS_LABELS, p.status) : "—"}
                  </span>
                </td>
                <td style={{ fontSize: 12 }}>
                  {p.citation_count} 条 / ¥{p.actual_cost_cny.toFixed(4)}
                </td>
                <td style={{ fontSize: 12 }}>{p.message || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>库内数据量</h2>
            <p className="sub">块 1/2 有没有内容，看这里就知道是不是真的没数据</p>
          </div>
        </div>
        <div className="grid3">
          {Object.entries(data.data_health).map(([k, v]) => (
            <div key={k} className="kpi">
              <div className="kpi-label">
                <span>{formatDisplayLabel(DATA_HEALTH_LABELS, k, k)}</span>
                <span className="tag neutral">{v}</span>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h2>运行日志（最近 30 条）</h2>
            <p className="sub">实测、诊断、自查每一步的结果都记在这里，含错误原文</p>
          </div>
        </div>
        <table className="tbl">
          <thead>
            <tr>
              <th>时间</th>
              <th>级别</th>
              <th>来源 / 动作</th>
              <th>状态</th>
              <th>说明</th>
            </tr>
          </thead>
          <tbody>
            {data.events.length === 0 && (
              <tr>
                <td colSpan={5} style={{ fontSize: 13, color: "var(--t3)" }}>
                  当前还没有运行事件记录。若刚启动过工作台，说明还没有任何诊断/实测跑过。
                </td>
              </tr>
            )}
            {data.events.map((e, idx) => (
              <tr key={`${e.ts}-${idx}`}>
                <td style={{ fontSize: 12 }}>{e.ts.replace("T", " ").slice(0, 19)}</td>
                <td>{levelTag(e.level)}</td>
                <td style={{ fontSize: 12 }}>
                  {e.source} / {e.action}
                </td>
                <td>
                  <span className={`tag ${e.status === "ok" ? "ok" : e.status === "warn" || e.status === "skipped" ? "warn" : "danger"}`}>
                    {e.status ? formatDisplayLabel(RUN_STATUS_LABELS, e.status) : "—"}
                  </span>
                </td>
                <td style={{ fontSize: 12 }}>{e.message || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};