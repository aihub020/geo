import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type SignalScope = "public" | "workspace";
export type SignalFetchMode = "mock" | "live";

export interface SignalProviderMeta {
  provider: string;
  display_name: string;
  signal_type: string;
  scope: SignalScope;
  requires_workspace: boolean;
  description: string;
  config_summary: string;
}

export interface ProviderFetchReport {
  provider: string;
  display_name: string;
  signal_type: string;
  scope: SignalScope;
  status: "ok" | "degraded" | "skipped";
  message: string;
  fetched_count: number;
  inserted_count: number;
  skipped_duplicate_count: number;
}

export interface MarketSignalItem {
  id: string;
  workspace_id: string | null;
  scope: SignalScope;
  industry_pack: string;
  provider: string;
  signal_type: string;
  title: string;
  url: string | null;
  summary: string;
  published_at: string | null;
  source_name: string;
  is_simulated: boolean;
  fetched_at: string | null;
  raw_json: Record<string, unknown>;
  created_at: string | null;
}

export interface SignalFetchResult {
  industry_pack: string;
  workspace_id: string | null;
  mode: SignalFetchMode;
  total_fetched: number;
  inserted_count: number;
  skipped_duplicate_count: number;
  provider_results: ProviderFetchReport[];
  new_signals: MarketSignalItem[];
}

export interface SignalSummary {
  total_count: number;
  public_count: number;
  workspace_private_count: number;
  by_provider: Record<string, number>;
  by_signal_type: Record<string, number>;
}

export interface SignalListResult {
  industry_pack: string;
  workspace_id: string | null;
  total_filtered: number;
  summary: SignalSummary;
  items: MarketSignalItem[];
}

export interface WeeklyCountPoint {
  week: string;
  count: number;
}

export interface TopicTrendMetrics {
  total_docs: number;
  prev_window_docs: number;
  recent_window_docs: number;
  prev_slope: number;
  recent_slope: number;
  growth_acceleration: number;
  growth_score: number;
  is_qualified: boolean;
  trend_status: "accelerating" | "steady" | "cooling" | "insufficient_docs";
}

export interface SignalTopicItem {
  id: string;
  industry_pack: string;
  topic_label: string;
  keywords: string[];
  weekly_counts: WeeklyCountPoint[];
  growth_acceleration: number;
  trend_metrics: TopicTrendMetrics;
  source_types?: string[];
  sample_titles?: string[];
  updated_at: string | null;
}

export interface TopicAnalysisResult {
  industry_pack: string;
  engine_used: string;
  fallback_reason: string | null;
  window_weeks: number;
  min_docs: number;
  public_signal_count: number;
  topic_count: number;
  qualified_topic_count: number;
  topics: SignalTopicItem[];
}

export interface TopicListResult {
  industry_pack: string;
  window_weeks: number;
  min_docs: number;
  topic_count: number;
  qualified_topic_count: number;
  topics: SignalTopicItem[];
}

export interface OpportunityEvidenceItem {
  id: string;
  source_type: "signal" | "answer" | "inquiry";
  source_id: string;
  excerpt: string;
  url: string | null;
}

export interface OpportunityCardItem {
  id: string;
  workspace_id: string;
  title: string;
  summary: string;
  scores_json: {
    demand: number;
    growth: number;
    competition: number;
    low_comp: number;
    v_gap: number;
    match: number;
    keywords?: string[];
    evidence_type_labels?: string[];
    matched_keywords?: string[];
    missing_keywords?: string[];
    matched_fact_count?: number;
    gap_summary?: string;
    has_live_ai_samples?: boolean;
  };
  total_score: number;
  confidence: "credible" | "hypothesis";
  time_window: string | null;
  recommended_actions: string[];
  status: "new" | "accepted" | "dismissed";
  linked_question_count: number;
  evidence_items: OpportunityEvidenceItem[];
  created_at: string | null;
  updated_at: string | null;
}

export interface OpportunityListResult {
  workspace_id: string;
  industry_pack: string;
  verified_fact_count: number;
  card_count: number;
  total_cards?: number;
  credible_count: number;
  accepted_count?: number;
  cards: OpportunityCardItem[];
  message?: string;
}

export interface PromoteQuestionsResult {
  workspace_id: string;
  card_id: string;
  card_status: string;
  created_count: number;
  skipped_duplicate_count: number;
  questions: Array<{
    id: string;
    text: string;
    intent: string;
    buyer_role: string;
    is_branded: boolean;
    opportunity_card_id: string;
  }>;
}

export interface IndustryReportResult {
  industry_pack: string;
  industry_name: string;
  report_month: string;
  filename: string;
  html_path: string;
  pdf_generated: boolean;
  pdf_path: string | null;
  public_signal_count: number;
  topic_count: number;
  qualified_topic_count: number;
  html_content: string;
}

export function fetchSignalProviders(): Promise<SignalProviderMeta[]> {
  return requestApiJson<SignalProviderMeta[]>(API_ENDPOINTS.SIGNAL_PROVIDERS);
}

export function triggerSignalFetch(payload: {
  industry_pack?: string;
  workspace_id?: string | null;
  providers?: string[];
  mode: SignalFetchMode;
}): Promise<SignalFetchResult> {
  return requestApiJson<SignalFetchResult>(API_ENDPOINTS.SIGNALS_FETCH, {
    method: "POST",
    body: JSON.stringify({
      industry_pack: payload.industry_pack,
      workspace_id: payload.workspace_id || null,
      providers: payload.providers,
      mode: payload.mode,
    }),
  });
}

export function fetchSignalsList(params: {
  industry_pack?: string;
  workspace_id?: string | null;
  provider?: string;
  scope?: "all" | "public" | "workspace";
  keyword?: string;
  limit?: number;
  offset?: number;
}): Promise<SignalListResult> {
  const qs = new URLSearchParams();
  if (params.industry_pack) qs.set("industry_pack", params.industry_pack);
  if (params.workspace_id) qs.set("workspace_id", params.workspace_id);
  if (params.provider) qs.set("provider", params.provider);
  if (params.scope) qs.set("scope", params.scope);
  if (params.keyword && params.keyword.trim()) qs.set("keyword", params.keyword.trim());
  if (params.limit !== undefined) qs.set("limit", String(params.limit));
  if (params.offset !== undefined) qs.set("offset", String(params.offset));
  const queryStr = qs.toString();
  const url = queryStr ? `${API_ENDPOINTS.SIGNALS_LIST}?${queryStr}` : API_ENDPOINTS.SIGNALS_LIST;
  return requestApiJson<SignalListResult>(url);
}

export function triggerTopicAnalysis(payload: {
  industry_pack?: string;
  workspace_id?: string | null;
  engine?: "auto" | "tfidf_cosine" | "keybert_bertopic";
}): Promise<TopicAnalysisResult> {
  return requestApiJson<TopicAnalysisResult>(API_ENDPOINTS.SIGNALS_TOPICS_ANALYZE, {
    method: "POST",
    body: JSON.stringify({
      industry_pack: payload.industry_pack,
      workspace_id: payload.workspace_id || null,
      engine: payload.engine ?? "auto",
    }),
  });
}

export function fetchSignalTopics(params: {
  industry_pack?: string;
  workspace_id?: string | null;
}): Promise<TopicListResult> {
  const qs = new URLSearchParams();
  if (params.industry_pack) qs.set("industry_pack", params.industry_pack);
  if (params.workspace_id) qs.set("workspace_id", params.workspace_id);
  const queryStr = qs.toString();
  const url = queryStr
    ? `${API_ENDPOINTS.SIGNALS_TOPICS_LIST}?${queryStr}`
    : API_ENDPOINTS.SIGNALS_TOPICS_LIST;
  return requestApiJson<TopicListResult>(url);
}

export function analyzeWorkspaceOpportunities(
  workspaceId: string
): Promise<OpportunityListResult> {
  return requestApiJson<OpportunityListResult>(
    API_ENDPOINTS.workspaceBlueOceanAnalyze(workspaceId),
    { method: "POST" }
  );
}

export function fetchWorkspaceOpportunities(
  workspaceId: string,
  params?: {
    confidence?: "credible" | "hypothesis";
    status?: "new" | "accepted" | "dismissed";
  }
): Promise<OpportunityListResult> {
  const qs = new URLSearchParams();
  if (params?.confidence) qs.set("confidence", params.confidence);
  if (params?.status) qs.set("status", params.status);
  const queryStr = qs.toString();
  const base = API_ENDPOINTS.workspaceOpportunities(workspaceId);
  return requestApiJson<OpportunityListResult>(queryStr ? `${base}?${queryStr}` : base);
}

export function updateOpportunityStatus(
  workspaceId: string,
  cardId: string,
  status: "new" | "accepted" | "dismissed"
): Promise<OpportunityCardItem> {
  return requestApiJson<OpportunityCardItem>(
    API_ENDPOINTS.workspaceOpportunityDetail(workspaceId, cardId),
    {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }
  );
}

export function promoteOpportunityQuestions(
  workspaceId: string,
  cardId: string
): Promise<PromoteQuestionsResult> {
  return requestApiJson<PromoteQuestionsResult>(
    API_ENDPOINTS.workspaceOpportunityPromoteQuestions(workspaceId, cardId),
    { method: "POST" }
  );
}

export function exportIndustryOpportunityReport(payload: {
  industry_pack?: string;
  export_pdf?: boolean;
}): Promise<IndustryReportResult> {
  return requestApiJson<IndustryReportResult>(API_ENDPOINTS.BLUE_OCEAN_INDUSTRY_REPORT, {
    method: "POST",
    body: JSON.stringify({
      industry_pack: payload.industry_pack,
      export_pdf: payload.export_pdf ?? false,
    }),
  });
}
