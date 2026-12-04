import React, { useEffect, useState } from "react";
import { API_ENDPOINTS } from "../../config/apiConfig";
import { RUN_STATUS_LABELS, formatDisplayLabel } from "../../config/displayLabels";
import {
  CalibrationBoardResult,
  CalibrationRunItem,
  createCalibrationRun,
  fetchCalibrationBoard,
  fetchCalibrationRuns,
} from "../../services/calibrationApi";
import { SourceBadge } from "./SourceBadge";

interface CalibrationBoardPanelProps {
  workspaceId: string;
  questionSets: Array<{ id: string; version_tag: string; is_frozen: boolean }>;
  onNotify: (msg: string) => void;
}

const CALIBRATION_PLATFORMS = [
  { key: "doubao_web", label: "字节豆包（真机/网页）" },
  { key: "deepseek_web", label: "DeepSeek（真机/网页）" },
  { key: "yuanbao_web", label: "腾讯元宝（真机/网页）" },
  { key: "qwen_web", label: "通义千问（真机/网页）" },
];

export const CalibrationBoardPanel: React.FC<CalibrationBoardPanelProps> = ({
  workspaceId,
  questionSets,
  onNotify,
}) => {
  const [runs, setRuns] = useState<CalibrationRunItem[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>("");
  const [board, setBoard] = useState<CalibrationBoardResult | null>(null);
  const [platform, setPlatform] = useState("doubao_web");
  const [selectedSetId, setSelectedSetId] = useState("");
  const [creating, setCreating] = useState(false);

  async function loadRuns() {
    try {
      const list = await fetchCalibrationRuns(workspaceId);
      setRuns(list || []);
      if (list && list.length > 0 && !list.some((r) => r.id === selectedRunId)) {
        setSelectedRunId(list[0].id);
      }
    } catch {
      // ignore
    }
  }

  useEffect(() => {
    void loadRuns();
    setBoard(null);
  }, [workspaceId]);

  useEffect(() => {
    if (questionSets.length > 0 && !questionSets.some((q) => q.id === selectedSetId)) {
      setSelectedSetId(questionSets[0].id);
    }
  }, [questionSets]);

  useEffect(() => {
    if (!selectedRunId) {
      setBoard(null);
      return;
    }
    void fetchCalibrationBoard(workspaceId, selectedRunId)
      .then((res) => setBoard(res))
      .catch(() => setBoard(null));
  }, [workspaceId, selectedRunId]);

  async function handleCreateCalibration() {
    if (!selectedSetId) {
      onNotify("请先在上方冻结一份考核题集，再发起 C 端真机校准任务！");
      return;
    }
    setCreating(true);
    try {
      const created = await createCalibrationRun(workspaceId, {
        question_set_id: selectedSetId,
        platform,
        questions_count: 10,
      });
      await loadRuns();
      setSelectedRunId(created.id);
      onNotify(`已创建「${created.channel_name}」C 端真机校准任务（共 ${created.target_count} 题），可使用浏览器插件一键回传真机原话与截图！`);
    } catch (err) {
      onNotify(`创建校准任务失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setCreating(false);
    }
  }

  return (
    <div className="card" style={{ marginBottom: 20 }}>
      <div className="card-head">
        <div>
          <h2>📱 手机端真实回答核对（对比豆包/元宝/DeepSeek 手机端真实回答）</h2>
          <p className="sub">创建手机端核对任务后，配合浏览器助手 0 费用回传真实回答与截图，核对接口与手机端是否一致</p>
        </div>
        <SourceBadge
          kind={board && board.run.captured_count > 0 ? "real_crawl" : "not_detected"}
          capturedAt={board?.run?.created_at}
          note={board ? `已回传 ${board.run.captured_count}/${board.run.target_count} 题` : undefined}
        />
      </div>

      <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", marginBottom: 14 }}>
        <select className="select" style={{ width: 220 }} value={platform} onChange={(e) => setPlatform(e.target.value)}>
          {CALIBRATION_PLATFORMS.map((p) => (
            <option key={p.key} value={p.key}>
              {p.label}
            </option>
          ))}
        </select>
        <button className="btn primary" disabled={creating || questionSets.length === 0} onClick={() => void handleCreateCalibration()}>
          {creating ? "创建中..." : "➕ 新建手机端真实回答核对任务"}
        </button>
        {runs.length > 0 && (
          <select
            className="select"
            style={{ width: 280 }}
            value={selectedRunId}
            onChange={(e) => setSelectedRunId(e.target.value)}
          >
            {runs.map((r) => (
              <option key={r.id} value={r.id}>
                {r.channel_name} ({r.captured_count}/{r.target_count} 题) · {formatDisplayLabel(RUN_STATUS_LABELS, r.status)}
              </option>
            ))}
          </select>
        )}
      </div>

      {!board ? (
        <div className="notice info" style={{ margin: 0 }}>
          {runs.length === 0
            ? "当前工作区尚未创建 C 端真机校准任务。点击「➕ 新建 C 端真机校准任务」后，即可用浏览器插件在豆包/元宝/DeepSeek 实测回传。"
            : "正在加载校准任务明细..."}
        </div>
      ) : (
        <table className="tbl">
          <thead>
            <tr>
              <th>序号</th>
              <th>校准采购词</th>
              <th>回传状态</th>
              <th>真机原话摘要与引用</th>
              <th>截图存证</th>
            </tr>
          </thead>
          <tbody>
            {board.tasks.map((t) => (
              <tr key={t.question_id}>
                <td>#{t.order}</td>
                <td><b>{t.text}</b></td>
                <td>
                  <SourceBadge
                    kind={t.is_captured ? "real_crawl" : "not_detected"}
                    capturedAt={t.latest_captured_at}
                  />
                </td>
                <td style={{ fontSize: 12, color: "var(--t2)" }}>
                  {t.is_captured ? (
                    <>
                      <div>{t.latest_answer_preview || "已回传原话"}</div>
                      {t.latest_citations.length > 0 && (
                        <div style={{ marginTop: 4, color: "var(--brand)" }}>
                          引用：{t.latest_citations.map((c) => c.domain).join(" · ")}
                        </div>
                      )}
                    </>
                  ) : (
                    <span style={{ color: "var(--t3)" }}>待浏览器插件回传</span>
                  )}
                </td>
                <td style={{ fontSize: 12 }}>
                  {t.latest_screenshot_filename ? (
                    <a
                      href={API_ENDPOINTS.workspaceCalibrationScreenshot(workspaceId, t.latest_screenshot_filename)}
                      target="_blank"
                      rel="noreferrer"
                      style={{ color: "var(--brand)" }}
                    >
                      查看截图 ↗
                    </a>
                  ) : (
                    "—"
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
};
