import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type QuestionIntent =
  | "selection"
  | "comparison"
  | "troubleshooting"
  | "supplier"
  | "pricing"
  | "compliance";

export type BuyerRole = "procurement" | "engineer" | "boss" | "unknown";

export type QuestionQuadrant =
  | "blue_ocean"
  | "competitor_steal"
  | "red_ocean"
  | "drop"
  | "unclassified";

export type QuestionSourceType =
  | "inquiry"
  | "sales_form"
  | "suggest"
  | "qa"
  | "ai_followup"
  | "tender"
  | "competitor"
  | "llm_expand";

export type QuestionSetGroup = "treatment" | "control" | "explore";

export interface QuestionConfigMeta {
  control_ratio_min: number;
  quadrant_thresholds: {
    visibility_mid: number;
    demand_mid: number;
    hhi_mid: number;
    avg_brands_blue_ocean_max: number;
  };
  cluster_similarity_threshold: number;
  max_template_expand_default: number;
}

export interface QuestionItem {
  id: string;
  workspace_id: string;
  text: string;
  cluster_id: string | null;
  intent: QuestionIntent;
  buyer_role: BuyerRole;
  region: string | null;
  condition: string | null;
  is_branded: boolean;
  quadrant: QuestionQuadrant;
  source_type: QuestionSourceType;
  opportunity_card_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface QuestionCreatePayload {
  text: string;
  intent?: QuestionIntent;
  buyer_role?: BuyerRole;
  region?: string;
  condition?: string;
  is_branded?: boolean;
  quadrant?: QuestionQuadrant;
  source_type?: QuestionSourceType;
}

export interface QuestionUpdatePayload {
  text?: string;
  intent?: QuestionIntent;
  buyer_role?: BuyerRole;
  region?: string;
  condition?: string;
  is_branded?: boolean;
  quadrant?: QuestionQuadrant;
}

export interface QuestionMinePayload {
  include_inquiries: boolean;
  sales_form_texts: string[];
  expand_from_pack: boolean;
  intents?: QuestionIntent[];
  products?: string[];
  applications?: string[];
  region?: string;
  condition?: string;
  max_expand?: number;
}

export interface QuestionMineResult {
  created_count: number;
  skipped_duplicate_count: number;
  masking_stats: Record<string, number>;
  items: QuestionItem[];
}

export interface ClusterSummaryItem {
  cluster_id: string;
  representative_text: string;
  member_count: number;
  question_ids: string[];
}

export interface QuestionClusterResult {
  total_questions: number;
  cluster_count: number;
  clustered_questions: number;
  similarity_threshold: number;
  clusters: ClusterSummaryItem[];
}

export interface ClassifyQuadrantsResult {
  total_questions: number;
  classified_non_branded: number;
  counts_by_quadrant: Record<string, number>;
}

export interface QuestionSetItemInput {
  question_id: string;
  group: QuestionSetGroup;
}

export interface QuestionSetValidationResult {
  is_valid: boolean;
  errors: string[];
  warnings: string[];
  total_count: number;
  treatment_count: number;
  control_count: number;
  explore_count: number;
  required_control_min: number;
  control_ratio: number;
  control_ratio_min: number;
  intent_distribution: {
    treatment: Record<string, number>;
    control: Record<string, number>;
    explore: Record<string, number>;
  };
}

export interface FrozenQuestionSnapshotItem {
  question_id: string;
  text: string;
  group: QuestionSetGroup;
  is_branded: boolean;
  intent: QuestionIntent;
  buyer_role: BuyerRole;
  quadrant: QuestionQuadrant;
  source_type: QuestionSourceType;
  cluster_id: string | null;
}

export interface QuestionSetItem {
  id: string;
  workspace_id: string;
  version_tag: string;
  frozen_at: string | null;
  is_frozen: boolean;
  items_snapshot: FrozenQuestionSnapshotItem[];
  created_at: string;
  updated_at: string;
}

export function fetchQuestions(
  workspaceId: string,
  filters?: {
    intent?: QuestionIntent;
    quadrant?: QuestionQuadrant;
    source_type?: QuestionSourceType;
    is_branded?: boolean;
    search?: string;
  }
): Promise<QuestionItem[]> {
  const params = new URLSearchParams();
  if (filters?.intent) params.set("intent", filters.intent);
  if (filters?.quadrant) params.set("quadrant", filters.quadrant);
  if (filters?.source_type) params.set("source_type", filters.source_type);
  if (filters?.is_branded !== undefined) params.set("is_branded", String(filters.is_branded));
  if (filters?.search?.trim()) params.set("search", filters.search.trim());
  const qs = params.toString();
  const baseUrl = API_ENDPOINTS.workspaceQuestions(workspaceId);
  return requestApiJson<QuestionItem[]>(qs ? `${baseUrl}?${qs}` : baseUrl);
}

export function createQuestion(
  workspaceId: string,
  payload: QuestionCreatePayload
): Promise<QuestionItem> {
  return requestApiJson<QuestionItem>(API_ENDPOINTS.workspaceQuestions(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateQuestion(
  workspaceId: string,
  questionId: string,
  payload: QuestionUpdatePayload
): Promise<QuestionItem> {
  return requestApiJson<QuestionItem>(
    API_ENDPOINTS.workspaceQuestionDetail(workspaceId, questionId),
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export function deleteQuestion(
  workspaceId: string,
  questionId: string
): Promise<{ deleted_id: string }> {
  return requestApiJson<{ deleted_id: string }>(
    API_ENDPOINTS.workspaceQuestionDetail(workspaceId, questionId),
    { method: "DELETE" }
  );
}

export function mineQuestions(
  workspaceId: string,
  payload: QuestionMinePayload
): Promise<QuestionMineResult> {
  return requestApiJson<QuestionMineResult>(API_ENDPOINTS.workspaceQuestionsMine(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function clusterQuestions(
  workspaceId: string,
  similarityThreshold?: number
): Promise<QuestionClusterResult> {
  return requestApiJson<QuestionClusterResult>(
    API_ENDPOINTS.workspaceQuestionsCluster(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(
        similarityThreshold !== undefined ? { similarity_threshold: similarityThreshold } : {}
      ),
    }
  );
}

export function mergeQuestionCluster(
  workspaceId: string,
  questionIds: string[]
): Promise<{ cluster_id: string; merged_count: number; question_ids: string[] }> {
  return requestApiJson(API_ENDPOINTS.workspaceQuestionsClusterMerge(workspaceId), {
    method: "POST",
    body: JSON.stringify({ question_ids: questionIds }),
  });
}

export function classifyQuadrants(workspaceId: string): Promise<ClassifyQuadrantsResult> {
  return requestApiJson<ClassifyQuadrantsResult>(
    API_ENDPOINTS.workspaceQuestionsClassifyQuadrants(workspaceId),
    {
      method: "POST",
      body: JSON.stringify({ overrides: [] }),
    }
  );
}

export function fetchQuestionSets(workspaceId: string): Promise<QuestionSetItem[]> {
  return requestApiJson<QuestionSetItem[]>(API_ENDPOINTS.workspaceQuestionSets(workspaceId));
}

export function validateQuestionSet(
  workspaceId: string,
  items: QuestionSetItemInput[]
): Promise<QuestionSetValidationResult> {
  return requestApiJson<QuestionSetValidationResult>(
    API_ENDPOINTS.workspaceQuestionSetValidate(workspaceId),
    {
      method: "POST",
      body: JSON.stringify({ items }),
    }
  );
}

export function freezeQuestionSet(
  workspaceId: string,
  versionTag: string,
  items: QuestionSetItemInput[]
): Promise<QuestionSetItem> {
  return requestApiJson<QuestionSetItem>(API_ENDPOINTS.workspaceQuestionSetFreeze(workspaceId), {
    method: "POST",
    body: JSON.stringify({ version_tag: versionTag, items }),
  });
}
