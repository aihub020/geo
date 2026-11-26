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

export interface MetricsDiffResult {
  workspace_id: string;
  baseline_run_id: string;
  retest_run_id: string;
  baseline_fingerprint: string;
  retest_fingerprint: string;
  fingerprint_changed: boolean;
  baseline_invalidated: boolean;
  invalidation_reason: string | null;
  baseline_metrics: VisibilityMetricsPayload;
  retest_metrics: VisibilityMetricsPayload;
  did_mention_rate: DidBlock;
  did_weighted_visibility: DidBlock;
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
