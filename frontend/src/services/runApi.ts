import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type RunType = "baseline" | "retest" | "explore" | "calibration";

export interface ChannelSummaryItem {
  id: string;
  channel_key: string;
  name: string;
  kind: "api_proxy" | "consumer_manual" | "search_probe";
  mode_group?: "api_live" | "plugin_calibration" | "search_probe";
  mode_label?: string;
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
    execution_mode?: string;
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
  final_url?: string | null;
  domain: string;
  platform_type?: string | null;
  matched_entity_id?: string | null;
  matched_entity_name?: string | null;
}

export interface AsyncRunTaskStatus {
  task_id: string;
  workspace_id: string;
  question_set_id: string;
  channel_keys: string[];
  status: "running" | "completed" | "failed";
  phase: "sampling" | "judging" | "completed" | "failed";
  total_calls: number;
  completed_calls: number;
  progress_pct: number;
  current_channel: string;
  current_question: string;
  completed_channels: number;
  failed_channels: number;
  total_actual_cost_cny: number;
  errors: Array<{ channel_key: string; error: string }>;
  discovered_competitors: DiscoveredCompetitorItem[];
}

export interface PlatformTopDomainItem {
  domain: string;
  count: number;
  share_pct: number;
}

export interface PlatformPerformanceRow {
  channel_key: string;
  channel_name: string;
  provider: string;
  model_id: string;
  kind: string;
  mode_group: "api_live" | "plugin_calibration" | "search_probe";
  mode_label: string;
  is_active: boolean;
  has_api_key: boolean;
  run_count: number;
  latest_run_id: string | null;
  latest_run_at: string | null;
  tested: boolean;
  valid_sample_count: number;
  mention_count: number;
  recommend_count: number;
  mention_rate: number | null;
  mention_ci_wilson: [number, number] | null;
  recommendation_rate: number | null;
  recommendation_ci_wilson: [number, number] | null;
  citation_share: number | null;
  total_citations: number;
  self_citations: number;
  top_cited_domains: PlatformTopDomainItem[];
}

export interface PlatformPerformanceResult {
  workspace_id: string;
  total_completed_runs: number;
  tested_platforms_count: number;
  platforms: PlatformPerformanceRow[];
}

export interface DiscoveredCompetitorItem {
  candidate_name: string;
  appearances: number;
  best_rank: number;
  sample_record_id?: string;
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

export function fetchRunTaskStatus(workspaceId: string, taskId: string): Promise<AsyncRunTaskStatus> {
  return requestApiJson<AsyncRunTaskStatus>(API_ENDPOINTS.workspaceRunTaskStatus(workspaceId, taskId));
}

export function fetchPlatformPerformance(workspaceId: string): Promise<PlatformPerformanceResult> {
  return requestApiJson<PlatformPerformanceResult>(API_ENDPOINTS.workspaceMetricsPlatforms(workspaceId));
}

export function fetchDiscoveredCompetitors(workspaceId: string): Promise<DiscoveredCompetitorItem[]> {
  return requestApiJson<DiscoveredCompetitorItem[]>(API_ENDPOINTS.workspaceDiscoveredCompetitors(workspaceId));
}

export function confirmDiscoveredCompetitors(
  workspaceId: string,
  names: string[]
): Promise<{ created_count: number; skipped: string[] }> {
  return requestApiJson<{ created_count: number; skipped: string[] }>(
    API_ENDPOINTS.workspaceDiscoveredCompetitorsConfirm(workspaceId),
    {
      method: "POST",
      body: JSON.stringify({ names }),
    }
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
