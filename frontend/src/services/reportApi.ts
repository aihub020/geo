import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export interface VisibilityMetricsPayload {
  sample_count: number;
  question_count: number;
  exposure_rate: number;
  mention_rate: number;
  recommendation_rate: number;
  weighted_visibility: number;
  top1_rate: number;
  share_of_voice: number;
  citation_share: number;
  fact_accuracy: number | null;
  negative_rate: number;
  ci_bootstrap: {
    exposure_rate: [number, number];
    mention_rate: [number, number];
    recommendation_rate: [number, number];
    weighted_visibility: [number, number];
  };
  ci_wilson: {
    exposure_rate: [number, number];
    mention_rate: [number, number];
    recommendation_rate: [number, number];
  };
}

export interface EntityComparisonItem {
  entity_id: string;
  entity_name: string;
  role: "self" | "competitor";
  exposure_rate: number;
  mention_rate: number;
  recommendation_rate: number;
  weighted_visibility: number;
  top1_rate: number;
  negative_count: number;
}

export interface MetricsOverviewResult {
  workspace_id: string;
  workspace_name: string;
  run: {
    id: string;
    run_type: string;
    status: string;
    channel_name: string;
    question_set_version: string;
    channel_fingerprint: string;
    created_at: string;
  } | null;
  needs_judge: boolean;
  excluded_from_report: boolean;
  excluded_reason: string | null;
  judge_version: string | null;
  self_metrics: VisibilityMetricsPayload;
  entity_comparison: EntityComparisonItem[];
  source_battlemap: {
    total_citations: number;
    unique_domains: number;
    by_platform_type: Array<{ platform_type: string; count: number; share: number }>;
    top_domains: Array<{
      domain: string;
      platform_type: string;
      count: number;
      share: number;
      is_self_owned: boolean;
    }>;
  };
  api_app_consistency: {
    compared_questions: number;
    matched_questions: number;
    consistency_rate: number | null;
    threshold: number;
  };
  quadrant_summary: Record<string, number>;
  hallucination_count: number;
  action_hit_summary?: {
    total_actions: number;
    hit_actions: number;
    action_url_hit_rate: number;
    total_post_publish_citation_hits: number;
  };
}

export interface DidBlock {
  treatment_questions: number;
  control_questions: number;
  treatment_mean_delta: number;
  control_mean_delta: number;
  did_point: number;
  ci_95: [number, number];
  is_statistically_positive: boolean;
}

export interface ComparisonCitationItem {
  citation_id: string;
  raw_url: string;
  normalized_url: string;
  domain: string;
  platform_type: string;
  is_self_owned: boolean;
  matched_action_log_id: string | null;
  matched_action_platform: string | null;
}

export interface RepresentativeAnswerPayload {
  answer_record_id: string;
  repeat_index: number;
  answer_text: string;
  is_mentioned: boolean;
  is_recommended: boolean;
  rank_position: number | null;
  stance: "positive" | "neutral" | "negative";
  captured_at: string | null;
  citations: ComparisonCitationItem[];
}

export interface QuestionSideBySideItem {
  question_id: string;
  question_text: string;
  group: "treatment" | "control" | "explore" | string;
  quadrant: string;
  intent: string;
  baseline_mention_rate: number;
  retest_mention_rate: number;
  mention_delta: number;
  baseline_weighted_visibility: number;
  retest_weighted_visibility: number;
  weighted_delta: number;
  change_status: "improved" | "unchanged" | "regressed";
  hit_action_urls: string[];
  highlight_terms?: string[];
  newly_mentioned?: boolean;
  baseline_answer: RepresentativeAnswerPayload | null;
  retest_answer: RepresentativeAnswerPayload | null;
}

export interface RetestCitationHitItem {
  citation_id: string;
  action_log_id: string;
  action_type: string;
  platform: string;
  published_url: string;
  published_at: string | null;
  question_id: string;
  question_text: string;
  raw_url: string;
  normalized_url: string;
  captured_at: string | null;
}

export interface ActionBetweenRunsItem {
  id: string;
  action_type: string;
  action_type_label: string;
  platform: string;
  published_url: string;
  published_at: string | null;
  index_submitted: boolean;
  in_between_window: boolean;
  is_hit: boolean;
  post_publish_hit_count: number;
}

export interface MetricsDiffResult {
  workspace_id: string;
  baseline_run_id: string;
  retest_run_id: string;
  baseline_question_set_version: string;
  retest_question_set_version: string;
  question_set_changed: boolean;
  question_set_warning: string | null;
  baseline_fingerprint: string;
  retest_fingerprint: string;
  fingerprint_changed: boolean;
  baseline_invalidated: boolean;
  invalidation_reason: string | null;
  baseline_metrics: VisibilityMetricsPayload;
  retest_metrics: VisibilityMetricsPayload;
  did_mention_rate: DidBlock;
  did_weighted_visibility: DidBlock;
  highlight_terms: string[];
  actions_between_runs: ActionBetweenRunsItem[];
  retest_citation_hits: RetestCitationHitItem[];
  question_comparisons: QuestionSideBySideItem[];
}

export interface TimelineRunPoint {
  run_id: string;
  x_label: string;
  run_type: string;
  channel_id: string;
  channel_name: string;
  channel_fingerprint: string;
  fingerprint_changed_from_prev: boolean;
  question_set_id: string;
  question_set_version: string;
  created_at: string | null;
  sample_count: number;
  exposure_rate: number;
  mention_rate: number;
  recommendation_rate: number;
  weighted_visibility: number;
  top1_rate: number;
  ci_bootstrap_mention: [number, number];
}

export interface TimelineActionMarker {
  action_id: string;
  action_type: string;
  action_type_label: string;
  platform: string;
  published_url: string;
  published_at: string | null;
  aligned_run_index: number | null;
  aligned_x_label: string | null;
  is_hit: boolean;
  post_publish_hit_count: number;
}

export interface CitationDecayAlertItem {
  channel_id: string;
  channel_name: string;
  url: string;
  last_cited_run_id: string;
  last_cited_at: string | null;
  missed_consecutive_runs: number;
  alert_level: "warning";
  title: string;
  suggestion: string;
}

export interface MetricsTimelineResult {
  workspace_id: string;
  workspace_name: string;
  retest_interval_days: number;
  days_since_last_run: number | null;
  retest_due: boolean;
  has_fingerprint_drift: boolean;
  run_points: TimelineRunPoint[];
  action_markers: TimelineActionMarker[];
  citation_decay_alerts?: CitationDecayAlertItem[];
  action_hit_summary: {
    total_actions: number;
    hit_actions: number;
    action_url_hit_rate: number;
    total_post_publish_citation_hits: number;
  };
}

export interface VisibilityReportResult {
  asset_id: string;
  workspace_id: string;
  report_tier: "fast" | "deep";
  filename: string;
  output_path: string;
  pdf_generated: boolean;
  fallback_mode: string | null;
  html_content: string;
}

export interface MonthlyAssessmentReportResult {
  asset_id: string;
  workspace_id: string;
  period_label: string;
  baseline_run_id: string;
  retest_run_id: string;
  baseline_invalidated: boolean;
  filename: string;
  output_path: string;
  pdf_generated: boolean;
  fallback_mode: string | null;
  html_content: string;
}

export function fetchMetricsOverview(
  workspaceId: string,
  runId?: string
): Promise<MetricsOverviewResult> {
  const base = API_ENDPOINTS.workspaceMetricsOverview(workspaceId);
  const url = runId ? `${base}?run_id=${encodeURIComponent(runId)}` : base;
  return requestApiJson<MetricsOverviewResult>(url);
}

export function fetchMetricsDiff(
  workspaceId: string,
  baselineRunId: string,
  retestRunId: string
): Promise<MetricsDiffResult> {
  const base = API_ENDPOINTS.workspaceMetricsDiff(workspaceId);
  const url = `${base}?baseline_run_id=${encodeURIComponent(
    baselineRunId
  )}&retest_run_id=${encodeURIComponent(retestRunId)}`;
  return requestApiJson<MetricsDiffResult>(url);
}

export function fetchMetricsTimeline(
  workspaceId: string,
  filters?: { question_set_id?: string; channel_id?: string }
): Promise<MetricsTimelineResult> {
  const params = new URLSearchParams();
  if (filters?.question_set_id) params.set("question_set_id", filters.question_set_id);
  if (filters?.channel_id) params.set("channel_id", filters.channel_id);
  const qs = params.toString();
  const base = API_ENDPOINTS.workspaceMetricsTimeline(workspaceId);
  return requestApiJson<MetricsTimelineResult>(qs ? `${base}?${qs}` : base);
}

export function exportVisibilityReport(
  workspaceId: string,
  payload: { report_tier: "fast" | "deep"; run_id?: string; export_pdf?: boolean }
): Promise<VisibilityReportResult> {
  return requestApiJson<VisibilityReportResult>(
    API_ENDPOINTS.workspaceVisibilityReport(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export function exportMonthlyAssessmentReport(
  workspaceId: string,
  payload: {
    baseline_run_id?: string;
    retest_run_id?: string;
    period_label?: string;
    export_pdf?: boolean;
  }
): Promise<MonthlyAssessmentReportResult> {
  return requestApiJson<MonthlyAssessmentReportResult>(
    API_ENDPOINTS.workspaceMonthlyAssessmentReport(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export interface OaWeeklyTodoItem {
  id: string;
  priority: "紧急" | "本周必做" | "增单推荐";
  title: string;
  description: string;
  target_page: string;
  done: boolean;
}

export interface OaChannelHealthCard {
  channel_id: string;
  channel_name: string;
  score: number | null;
  status_label: string;
  issue_count: number;
  fix_page: string;
}

export interface OaCompetitorBar {
  entity_id: string;
  entity_name: string;
  role: "self" | "competitor";
  recommendation_pct: number;
  mention_pct: number;
}

export interface OaBayesianWeightItem {
  channel: string;
  inquiries: number;
  converted: number;
  ai_inquiries: number;
  posterior_conversion_rate: number;
  weight_multiplier: number;
  suggestion: string;
}

export interface OaHomeData {
  workspace_id: string;
  workspace_name: string;
  industry_pack: string;
  enabled_channels: string[];
  directory_status: string;
  weekly_todos: OaWeeklyTodoItem[];
  channel_health: OaChannelHealthCard[];
  competitor_bars: OaCompetitorBar[];
  expiry_alerts: {
    expiring_soon_count?: number;
    expired_count?: number;
    expiring_soon?: Array<{
      id: string;
      subject: string;
      attribute: string;
      expires_at: string;
      days_left: number;
    }>;
  };
  recent_opportunities: Array<{
    id: string;
    title: string;
    summary: string;
    total_score: number;
    time_window: string;
    status: string;
  }>;
  bayesian_weights: OaBayesianWeightItem[];
  hallucination_count: number;
  verified_fact_count: number;
  question_count: number;
}

export function fetchOaHome(workspaceId: string): Promise<OaHomeData> {
  return requestApiJson<OaHomeData>(API_ENDPOINTS.workspaceOaHome(workspaceId));
}

export interface WechatIcebreakerResult {
  workspace_id: string;
  title: string;
  html_content: string;
  markdown_summary?: string;
}

export function exportWechatIcebreaker(
  workspaceId: string,
  runId?: string
): Promise<WechatIcebreakerResult> {
  const base = API_ENDPOINTS.workspaceWechatIcebreaker(workspaceId);
  const url = runId ? `${base}?run_id=${encodeURIComponent(runId)}` : base;
  return requestApiJson<WechatIcebreakerResult>(url, { method: "POST" });
}
