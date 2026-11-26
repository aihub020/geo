import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export interface JudgeRunResult {
  run_id: string;
  workspace_id: string;
  judge_version: string;
  judged_records: number;
  mention_rows_created: number;
  self_metrics: {
    sample_count: number;
    exposure_rate: number;
    mention_rate: number;
    recommendation_rate: number;
  };
  conflict_count: number;
  negative_count: number;
}

export interface ClaimConflictItem {
  claim: string;
  attribute: string;
  fact_card_id: string | null;
  subject?: string;
  expected: string | null;
  actual: string;
  result: string;
  diff: string;
}

export interface MisleadingSourceItem {
  raw_url: string;
  normalized_url: string;
  domain: string;
  platform_type: string;
}

export interface HallucinationRiskItem {
  mention_id: string;
  run_id: string;
  answer_record_id: string;
  question_id: string;
  question_text: string;
  entity_id: string;
  entity_name: string;
  entity_role: "self" | "competitor";
  judge_version: string;
  stance: "positive" | "neutral" | "negative";
  has_hallucination: boolean;
  has_negative_risk: boolean;
  conflicts: ClaimConflictItem[];
  answer_excerpt: string;
  suspected_misleading_sources: MisleadingSourceItem[];
  created_at: string;
}

export function judgeRun(runId: string, judgeVersion?: string): Promise<JudgeRunResult> {
  return requestApiJson<JudgeRunResult>(API_ENDPOINTS.runJudge(runId), {
    method: "POST",
    body: JSON.stringify(judgeVersion ? { judge_version: judgeVersion } : {}),
  });
}

export function fetchHallucinations(
  workspaceId: string,
  runId?: string
): Promise<HallucinationRiskItem[]> {
  const base = API_ENDPOINTS.workspaceHallucinations(workspaceId);
  const url = runId ? `${base}?run_id=${encodeURIComponent(runId)}` : base;
  return requestApiJson<HallucinationRiskItem[]>(url);
}
