import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type RunType = "baseline" | "retest" | "explore" | "calibration";
export type ExecutionMode = "mock" | "live";

export interface ChannelSummaryItem {
  id: string;
  channel_key: string;
  name: string;
  kind: "api_proxy" | "consumer_manual" | "search_probe";
  provider: string;
  model_id: string;
  is_active: boolean;
  estimated_unit_cost_cny: number;
  fingerprint: string;
  has_api_key: boolean;
  latest_run_status: string | null;
  latest_health_metrics: Record<string, unknown> | null;
}

export interface BudgetSummary {
  workspace_id: string;
  workspace_name: string;
  monthly_budget_cny: number;
  monthly_spent_cny: number;
  remaining_budget_cny: number;
  usage_ratio: number;
  run_count_this_month: number;
}

export interface MdeSnapshot {
  n_questions: number;
  baseline_rate: number;
  alpha: number;
  power: number;
  mde_abs: number | null;
  detectable_target_rate: number | null;
  adequacy: "insufficient" | "trend_only" | "moderate" | "strong";
  message: string;
}

export interface RunEstimateResult {
  workspace_id: string;
  question_set_id: string;
  question_set_version: string;
  channel_key: string;
  channel_name: string;
  channel_fingerprint: string;
  question_count: number;
  eval_question_count: number;
  repeats: number;
  total_calls: number;
  unit_cost_cny: number;
  estimated_cost_cny: number;
  monthly_budget_cny: number;
  monthly_spent_cny: number;
  remaining_budget_cny: number;
  would_exceed_budget: boolean;
  mde_snapshot: MdeSnapshot;
}

export interface MonitoringRunItem {
  id: string;
  workspace_id: string;
  question_set_id: string;
  question_set_version?: string;
  run_type: RunType;
  channel_id: string;
  channel_key?: string;
  channel_name?: string;
  provider?: string;
  kind?: string;
  valid_records_count?: number;
  repeats: number;
  status: string;
  estimated_cost_cny: number;
  actual_cost_cny: number;
  mde_snapshot: MdeSnapshot | null;
  health_metrics: {
    success_rate?: number;
    search_trigger_rate?: number;
    avg_citations?: number;
    valid_rate?: number;
    total_records?: number;
    valid_records?: number;
    execution_mode?: ExecutionMode;
    outage_check?: {
      is_suspected_outage: boolean;
      drop_reasons: string[];
    };
  } | null;
  channel_fingerprint: string;
  created_at: string;
}

export interface AnswerCitationItem {
  id: string;
  raw_url: string;
  normalized_url: string;
  domain: string;
}

export interface AnswerRecordDetail {
  id: string;
  question_id: string;
  question_text: string;
  repeat_index: number;
  answer_text: string;
  response_sha256: string;
  search_triggered: boolean;
  returned_model_version: string | null;
  is_valid: boolean;
  invalid_reason: string | null;
  citations: AnswerCitationItem[];
  created_at: string;
}

export interface RunDetailResult {
  run: MonitoringRunItem;
  answer_records: AnswerRecordDetail[];
}

export function fetchChannels(): Promise<ChannelSummaryItem[]> {
  return requestApiJson<ChannelSummaryItem[]>(API_ENDPOINTS.CHANNELS);
}

export function fetchBudgetSummary(workspaceId: string): Promise<BudgetSummary> {
  return requestApiJson<BudgetSummary>(API_ENDPOINTS.workspaceBudgetSummary(workspaceId));
}

export function estimateRun(
  workspaceId: string,
  payload: {
    question_set_id: string;
    channel_key: string;
    repeats: number;
    baseline_rate?: number;
  }
): Promise<RunEstimateResult> {
  return requestApiJson<RunEstimateResult>(API_ENDPOINTS.workspaceRunsEstimate(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function createAndExecuteRun(
  workspaceId: string,
  payload: {
    question_set_id: string;
    channel_key: string;
    run_type: RunType;
    repeats: number;
    execution_mode: ExecutionMode;
    confirm_live_cost: boolean;
  }
): Promise<MonitoringRunItem> {
  return requestApiJson<MonitoringRunItem>(
    API_ENDPOINTS.workspaceRuns(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    Math.max(REQUEST_CONFIG.DEFAULT_TIMEOUT_MS, 60000)
  );
}

export function fetchRuns(workspaceId: string): Promise<MonitoringRunItem[]> {
  return requestApiJson<MonitoringRunItem[]>(API_ENDPOINTS.workspaceRuns(workspaceId));
}

export function fetchRunDetail(workspaceId: string, runId: string): Promise<RunDetailResult> {
  return requestApiJson<RunDetailResult>(API_ENDPOINTS.workspaceRunDetail(workspaceId, runId));
}

export function judgeRun(runId: string): Promise<Record<string, unknown>> {
  return requestApiJson<Record<string, unknown>>(API_ENDPOINTS.runJudge(runId), {
    method: "POST",
    body: JSON.stringify({}),
  });
}
