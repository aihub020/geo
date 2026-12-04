/** 一键诊断后台任务 API：提交即返回 task_id，前端轮询真实阶段进度（无前端硬超时）。 */
import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";
import type { FullDiagnosisPayload, FullDiagnosisSummary } from "./workbenchApi";

export interface FullDiagnosisTask {
  task_id: string;
  workspace_id: string | null;
  status: "running" | "completed" | "failed";
  phase: string;
  progress_pct: number;
  message: string;
  result: FullDiagnosisSummary | null;
  error: string | null;
  created_at: string;
  updated_at: string;
}

export function startFullDiagnosisTaskApi(payload: FullDiagnosisPayload): Promise<FullDiagnosisTask> {
  return requestApiJson<FullDiagnosisTask>(
    API_ENDPOINTS.FULL_DIAGNOSIS_TASKS,
    { method: "POST", body: JSON.stringify(payload) },
    REQUEST_CONFIG.DEFAULT_TIMEOUT_MS
  );
}

export function getFullDiagnosisTaskApi(taskId: string): Promise<FullDiagnosisTask> {
  return requestApiJson<FullDiagnosisTask>(API_ENDPOINTS.fullDiagnosisTask(taskId));
}
