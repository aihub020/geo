import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export interface PlatformRuleItem {
  key: string;
  name: string;
  vendor?: string;
  recipe_version?: string;
  output_format?: string;
  crawler_strategy?: string;
  citation_preference?: {
    high_priority_sources?: string[];
    avoid_formats?: string[];
  };
  content_archetype?: {
    format_code?: string;
    display_name?: string;
    tone?: string;
    structure_tips?: string[];
    recommended_publish_channels?: string[];
  };
  admin_manual?: {
    why_ai_prefers?: string;
    deploy_steps?: string[];
    whitebox_checklist?: string[];
  };
  default_prompt?: string;
}

export interface AuditRuleItem {
  code: string;
  dimension: "website" | "seo" | "b2b" | "wiki" | "registry" | "social" | "process";
  severity: "critical" | "high" | "medium" | "low";
  title: string;
  business_impact: string;
  deduction: number;
  recommendation: string;
}

export interface AiRulesPayload {
  platforms: PlatformRuleItem[];
  opportunity_weights: {
    demand: number;
    growth: number;
    low_comp: number;
    v_gap: number;
    match: number;
  };
  position_decay: number;
  quadrant_thresholds: {
    visibility_mid: number;
    demand_mid: number;
    hhi_mid: number;
    avg_brands_blue_ocean_max: number;
  };
  intent_keywords: {
    gold: string[];
    silver: string[];
    waste: string[];
  };
  invalid_keywords: string[];
  refusal_keywords: string[];
  stance_keywords: {
    recommend_keywords: string[];
    negative_keywords: string[];
    intro_recommend_markers: string[];
  };
  audit_rules: {
    thresholds: Record<string, number>;
    masking: Record<string, string>;
    rules: AuditRuleItem[];
  };
}

export interface IndustryPackFull {
  pack_id: string;
  name: string;
  version: string;
  description: string;
  benchmark_enterprise: Record<string, unknown>;
  entity_anchors: Record<string, unknown>;
  seed_keywords: {
    products: string[];
    processes: string[];
    applications: string[];
  };
  units: {
    custom_definitions: string[];
    nonlinear_conversions: Record<string, {
      unit_aliases: string[];
      target_unit: string;
      formula_fallback: string;
      lookup_table: Record<string, number>;
    }>;
    key_parameters: Array<{
      name: string;
      canonical_unit: string;
      aliases: string[];
      nonlinear_rule?: string | null;
      tolerance: number;
    }>;
  };
  platforms: Record<string, unknown>;
  question_templates: Record<string, string[]>;
  signal_sources: Record<string, unknown>;
}

export function fetchAiRulesApi(): Promise<AiRulesPayload> {
  return requestApiJson<AiRulesPayload>(API_ENDPOINTS.SYSTEM_AI_RULES);
}

export function saveAiRulesApi(payload: Partial<AiRulesPayload>): Promise<AiRulesPayload> {
  return requestApiJson<AiRulesPayload>(API_ENDPOINTS.SYSTEM_AI_RULES, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function fetchSystemIndustryPacksApi(): Promise<IndustryPackFull[]> {
  return requestApiJson<IndustryPackFull[]>(API_ENDPOINTS.SYSTEM_INDUSTRY_PACKS);
}

export function createIndustryPackApi(payload: IndustryPackFull): Promise<IndustryPackFull> {
  return requestApiJson<IndustryPackFull>(API_ENDPOINTS.SYSTEM_INDUSTRY_PACKS, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateIndustryPackApi(packId: string, payload: IndustryPackFull): Promise<IndustryPackFull> {
  return requestApiJson<IndustryPackFull>(API_ENDPOINTS.systemIndustryPackDetail(packId), {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function updateSystemChannelApi(
  channelKey: string,
  payload: {
    name?: string;
    model_id?: string;
    is_active?: boolean;
    estimated_unit_cost_cny?: number;
  }
): Promise<Record<string, unknown>> {
  return requestApiJson<Record<string, unknown>>(API_ENDPOINTS.systemChannelDetail(channelKey), {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function updatePaidAiSettingApi(payload: {
  allow_paid_ai: boolean;
  monthly_budget_default_cny?: number;
}): Promise<{ allow_paid_ai: boolean; monthly_budget_default_cny: number }> {
  return requestApiJson(API_ENDPOINTS.SYSTEM_PAID_AI, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}
