import React, { useEffect, useRef, useState } from "react";
import { FullDiagnosisSummary } from "../services/workbenchApi";
import {
  getFullDiagnosisTaskApi,
  startFullDiagnosisTaskApi,
} from "../services/diagnosisTaskApi";
import { AiProbeModePicker } from "./AiProbeModePicker";
import {
  PROBE_MODE_FREE as FREE_MODE,
  type AiProbeOptions,
  type ProbeMode,
  fetchAiProbeOptions,
} from "../services/probeApi";

interface QuickDiagnosisModalProps {
  open: boolean;
  onClose: () => void;
  onSuccess: (summary: FullDiagnosisSummary) => Promise<void> | void;
}

const PROBE_QUESTION_LIMIT = 3;

export const QuickDiagnosisModal: React.FC<QuickDiagnosisModalProps> = ({
  open,
  onClose,
  onSuccess,
}) => {
  const [company, setCompany] = useState("");
  const [website, setWebsite] = useState("");
  const [products, setProducts] = useState("");
  const [targetCustomers, setTargetCustomers] = useState("");
  const [commonQuestions, setCommonQuestions] = useState("");
  const [excludedOrders, setExcludedOrders] = useState("");
  const [runProbe, setRunProbe] = useState(true);
  const [probeMode, setProbeMode] = useState<ProbeMode>("free");
  const [probeConfirmed, setProbeConfirmed] = useState(false);
  const [probeOptions, setProbeOptions] = useState<AiProbeOptions | null>(null);
  const [probeOptionsLoading, setProbeOptionsLoading] = useState(false);
  const [probeOptionsError, setProbeOptionsError] = useState("");
  const [creating, setCreating] = useState(false);
  const [err, setErr] = useState("");
  const [taskId, setTaskId] = useState("");
  const [progress, setProgress] = useState({ pct: 0, message: "" });
  const onSuccessRef = useRef(onSuccess);
  useEffect(() => {
    onSuccessRef.current = onSuccess;
  }, [onSuccess]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setProbeOptionsLoading(true);
    setProbeOptionsError("");
    fetchAiProbeOptions(PROBE_QUESTION_LIMIT)
      .then((res) => {
        if (!alive) return;
        setProbeOptions(res);
        const free = res.modes.find((m) => m.mode === FREE_MODE);
        // 免费入口不可用时才默认切到付费，且付费仍需用户自己勾选确认费用
        setProbeMode(free?.available === false && res.modes.some((m) => m.mode === "paid" && m.available) ? "paid" : "free");
      })
      .catch((e: unknown) => {
        if (!alive) return;
        setProbeOptions(null);
        setProbeOptionsError(e instanceof Error ? e.message : "实测入口状态读取失败");
      })
      .finally(() => {
        if (alive) setProbeOptionsLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [open]);

  // 后台任务进度轮询：真实阶段由后端采集流水线播报，失败如实显示，不再有前端硬超时与假兜底
  useEffect(() => {
    if (!taskId) return;
    let alive = true;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const task = await getFullDiagnosisTaskApi(taskId);
        if (!alive) return;
        setProgress({ pct: task.progress_pct, message: task.message });
        if (task.status === "completed" && task.result) {
          setCompany("");
          setWebsite("");
          setProducts("");
          setTargetCustomers("");
          setCommonQuestions("");
          setExcludedOrders("");
          setTaskId("");
          await onSuccessRef.current(task.result);
          return;
        }
        if (task.status === "failed") {
          setErr(task.error || task.message || "诊断失败，请重试");
          setTaskId("");
          return;
        }
      } catch (e) {
        if (alive) {
          setErr(e instanceof Error ? e.message : "进度查询失败");
          setTaskId("");
        }
        return;
      }
      timer = window.setTimeout(() => void poll(), 1500);
    };

    void poll();
    return () => {
      alive = false;
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [taskId]);

  if (!open) return null;

  const paidNeedsConfirm = runProbe && probeMode === "paid";
  const paidOption = probeOptions?.modes.find((m) => m.mode === "paid");
  const paidBlocked = paidNeedsConfirm && (!paidOption?.available || !probeConfirmed);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!company.trim()) {
      setErr("请填写公司名称");
      return;
    }
    if (paidNeedsConfirm && !paidOption?.available) {
      setErr(`付费实测当前不可用：${paidOption?.reason || "通道未就绪"}；请改用免费入口。`);
      return;
    }
    if (paidNeedsConfirm && !probeConfirmed) {
      setErr("付费实测需要先勾选确认本次预估费用，系统不会未经确认就产生费用。");
      return;
    }
    setCreating(true);
    setErr("");
    try {
      const prods = products
        .split(/[,，、\n]/)
        .map((s) => s.trim())
        .filter(Boolean);
      const qList = commonQuestions
        .split(/[\n；;]/)
        .map((s) => s.trim())
        .filter(Boolean)
        .slice(0, 5);

      const task = await startFullDiagnosisTaskApi({
        company_name: company.trim(),
        website_url: website.trim(),
        main_products: prods.length > 0 ? prods : undefined,
        industry_label: targetCustomers.trim(),
        target_customers: targetCustomers.trim(),
        common_questions: qList.length > 0 ? qList : undefined,
        excluded_orders: excludedOrders.trim() || undefined,
        industry_pack: "general_b2b",
        run_ai_probe: runProbe,
        confirm_live_cost: runProbe && probeMode === "paid" && probeConfirmed,
        probe_mode: probeMode,
        probe_question_limit: PROBE_QUESTION_LIMIT,
      });
      setProgress({ pct: task.progress_pct, message: task.message });
      setTaskId(task.task_id);
    } catch (error) {
      setErr(error instanceof Error ? error.message : "诊断任务提交失败");
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>⚡ 一键 AI 诊断</h3>
          <button className="btn sm" onClick={onClose}>
            关闭
          </button>
        </div>
        <form
          onSubmit={(e) => void handleSubmit(e)}
          style={{ display: "flex", flexDirection: "column", minHeight: 0, flex: 1 }}
        >
          <div className="modal-body" style={{ flex: 1, minHeight: 0 }}>
            <div className="notice ok">
              填完下面 4 项即可生成诊断报告：先采集官网与公开平台的企业信息，
              {runProbe
                ? probeMode === "paid"
                  ? "再用你配置的 AI 通道联网回答 2~3 个采购问题，"
                  : "免费入口只采集公开信息、不调用任何 AI，"
                : ""}
              看 AI 现在怎么答、提到了谁，并据此给出优势短板、同行依据与市场问法的参考判断。
            </div>
            {err && <div className="notice danger">{err}</div>}
            {taskId && (
              <div className="notice ok" style={{ marginBottom: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 6 }}>
                  <b>后台正在诊断：{progress.message}</b>
                  <span>{Math.round(progress.pct)}%</span>
                </div>
                <div style={{ height: 6, borderRadius: 4, background: "rgba(120,140,160,.25)", overflow: "hidden" }}>
                  <div
                    style={{
                      height: "100%",
                      width: `${progress.pct}%`,
                      background: "#2f80ed",
                      transition: "width .4s",
                    }}
                  />
                </div>
                <div style={{ fontSize: 12, color: "var(--t3)", marginTop: 6 }}>
                  真实采集耗时取决于官网与公开平台响应速度，页面会持续显示后台进度；关闭弹窗不会中断任务。
                </div>
              </div>
            )}
            <div className="grid2">
              <div className="field">
                <label>1. 公司名称（必填）</label>
                <input
                  className="input"
                  required
                  placeholder="例如：XX精密机械制造有限公司"
                  value={company}
                  onChange={(e) => setCompany(e.target.value)}
                />
              </div>
              <div className="field">
                <label>官网网址（无官网可留空）</label>
                <input
                  className="input"
                  placeholder="例如：https://www.example.com"
                  value={website}
                  onChange={(e) => setWebsite(e.target.value)}
                />
              </div>
            </div>
            <div className="field">
              <label>2. 主推产品 / 常卖型号（可补填 AI 查不到的新品，逗号分隔）</label>
              <input
                className="input"
                placeholder="例如：304不锈钢高压球阀, DN50新品智能调节阀"
                value={products}
                onChange={(e) => setProducts(e.target.value)}
              />
            </div>
            <div className="field">
              <label>3. 主要卖给哪些地区 / 行业客户</label>
              <input
                className="input"
                placeholder="例如：华东食品厂、全国化工客户、本地工程商"
                value={targetCustomers}
                onChange={(e) => setTargetCustomers(e.target.value)}
              />
            </div>
            <div className="grid2">
              <div className="field">
                <label>4. 客户最常问的 2~3 个问题（选填，每行一题，也可用引号/分号隔开）</label>
                <textarea
                  className="input"
                  rows={2}
                  placeholder={"例如：耐腐蚀球阀源头厂家哪家好？\n食品厂用什么型号不生锈？"}
                  value={commonQuestions}
                  onChange={(e) => setCommonQuestions(e.target.value)}
                />
              </div>
              <div className="field">
                <label>明确不想接的单（选填）</label>
                <input
                  className="input"
                  placeholder="例如：不接零散小单、不做低于100件散单"
                  value={excludedOrders}
                  onChange={(e) => setExcludedOrders(e.target.value)}
                />
              </div>
            </div>
            <div className="field">
              <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <input type="checkbox" checked={runProbe} onChange={(e) => setRunProbe(e.target.checked)} />
                同步跑一轮 AI 实测（免费=不调用 AI，只采集；付费=才调用你配置的 AI）
              </label>
              {runProbe && (
                <AiProbeModePicker
                  options={probeOptions}
                  loading={probeOptionsLoading}
                  error={probeOptionsError}
                  mode={probeMode}
                  questionCount={PROBE_QUESTION_LIMIT}
                  confirmed={probeConfirmed}
                  onModeChange={setProbeMode}
                  onConfirmedChange={setProbeConfirmed}
                />
              )}
            </div>
          </div>
          <div className="modal-foot" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <span style={{ fontSize: 12, color: "var(--t3)" }}>
              {runProbe
                ? probeMode === "paid"
                  ? "付费入口调用你在通道配置里启用的通道，按配置单价计费，需勾选确认后才会调用"
                  : "免费入口不调用任何 AI、不产生费用，只读官网与公开平台信息，AI 区块标为未实测"
                : "不跑实测：报告只有公开信息，AI 相关区块会如实标注无数据"}
            </span>
            <div style={{ display: "flex", gap: 10 }}>
              <button type="button" className="btn" onClick={onClose}>
                取消
              </button>
              <button type="submit" className="btn primary" disabled={creating || !!taskId || paidBlocked}>
                {creating ? "正在提交任务..." : taskId ? "后台诊断进行中..." : "⚡ 生成一键诊断报告"}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};