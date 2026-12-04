import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export interface GrabOrderCitationLink {
  url: string;
  domain: string;
  platform: string;
}

export interface GrabOrderProbeInfo {
  ran: boolean;
  status: string;
  message: string;
  mode: string;
  channel_name: string;
  channel_key: string;
  model_id: string;
  question_texts: string[];
  question_kinds: Array<{ text: string; kind: string }>;
  citation_capable: boolean;
  citation_count: number;
  citation_note: string;
  estimated_cost_cny: number;
  actual_cost_cny: number;
}

export interface GrabOrderAiQuote {
  question_text: string;
  question_kind: string;
  channel_name: string;
  is_self_mentioned: boolean;
  is_self_recommended: boolean;
  answer_excerpt: string;
  full_answer: string;
  citations: GrabOrderCitationLink[];
}

export interface GrabOrderRival {
  name: string;
  mention_count: number;
  recommend_count: number;
  best_rank: number | null;
  channel_name: string;
  question_text: string;
  question_kind: string;
  quote_excerpt: string;
  full_answer: string;
  feature_tags: string[];
}

export interface GrabOrderPoisonSource {
  question_text: string;
  claim_summary: string;
  correct_fact: string;
  answer_excerpt: string;
  source_urls: Array<{ url: string; platform: string }>;
}

export interface GrabOrderBlock1 {
  has_ai_probe_data: boolean;
  total_samples: number;
  self_mentioned_count: number;
  self_recommended_count: number;
  verdict_text: string;
  probe: GrabOrderProbeInfo;
  ai_mentioned_competitors: GrabOrderRival[];
  self_quotes: GrabOrderAiQuote[];
  question_self_mentioned: Record<string, boolean>;
  poison_sources: GrabOrderPoisonSource[];
}

export interface GrabOrderStrengthItem {
  text: string;
  source: string;
  source_detail: string;
  count: number;
}

export interface GrabOrderBlock2 {
  strengths: string[];
  strength_items: GrabOrderStrengthItem[];
  strength_note: string;
  strength_sources: {
    crawl_items: number;
    self_items: number;
    doc_items: number;
    crawl_facts: number;
    self_facts: number;
    website_url?: string;
    crawled_pages?: number;
  };
  gaps: string[];
  competitor_edges: Array<{
    name: string;
    why_ai_prefers: string;
    evidence_quote: string;
    source_question: string;
  }>;
cited_pages: Array<{
    title: string;
    url: string;
    domain: string;
    platform_label: string;
    hit_count: number;
    question_texts: string[];
  }>;
  platform_summary: Array<{ platform: string; count: number }>;
  citation_gap_note: string;
}

export interface GrabOrderBlock3 {
  market_summary: {
    ai_sample_count: number;
    rival_count: number;
    rival_names: string[];
    repeat_rivals: string[];
    uncovered_question_count: number;
    blank_question_count: number;
    verdict_text: string;
  };
  items: Array<{
    keyword: string;
    kind_label: string;
    intent_label: string;
    why_easy: string;
    ai_coverage: "covered_self" | "covered_others" | "not_covered";
    ai_coverage_label: string;
  }>;
}

export interface GrabOrderConclusion {
  no: string;
  title: string;
  detail: string;
  basis: string;
}

export interface GrabOrderReportResult {
  workspace_id: string;
  company_name: string;
  website_url: string;
  generated_at: string;
  tier: string;
  is_official_workbench: boolean;
  probe: GrabOrderProbeInfo;
  inputs_summary: {
    main_products: string[];
    target_customers: string;
    common_questions: string[];
    excluded_orders: string;
  };
  block1_ai_recommendations: GrabOrderBlock1;
  block2_enterprise_reality: GrabOrderBlock2;
  block3_market_opportunities: GrabOrderBlock3;
  block4_diagnosis_conclusions: GrabOrderConclusion[];
  inherited_summary: {
    products_count: number;
    facts_count: number;
    competitors_count: number;
    keywords_count: number;
  };
}

export function fetchGrabOrderReport(workspaceId: string): Promise<GrabOrderReportResult> {
  return requestApiJson<GrabOrderReportResult>(API_ENDPOINTS.workspaceGrabOrderReport(workspaceId));
}

/** 已有企业补跑一轮 AI 实测（免费入口不调用 AI；付费入口必须显式传 confirm_live_cost）。 */
export function runDiagnosticProbe(
  workspaceId: string,
  payload: { confirm_live_cost: boolean; probe_mode?: "free" | "paid"; max_questions?: number }
): Promise<{ ran: boolean; status: string; message: string; citation_note?: string }> {
  return requestApiJson<{ ran: boolean; status: string; message: string; citation_note?: string }>(
    API_ENDPOINTS.workspaceDiagnosticProbe(workspaceId),
    { method: "POST", body: JSON.stringify(payload) }
  );
}

export function convertToOfficialWorkbench(workspaceId: string): Promise<{
  workspace_id: string;
  workspace_name: string;
  tier: string;
  client_portal_enabled: boolean;
  inherited_products?: number;
  inherited_competitors?: number;
  inherited_keywords?: number;
}> {
  return requestApiJson(API_ENDPOINTS.workspaceConvertOfficial(workspaceId), { method: "POST" });
}