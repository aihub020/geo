/**
 * 下一代 GEO 获客实战工作台统一后端 API 客户端（100% 真实持久化接口，零硬编码路径）。
 */

import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";
import { WorkspaceItem } from "./workspaceApi";

export interface EngineProbeItem {
  status: "online" | "offline";
  license?: string;
  installed?: boolean;
  chromium_ready?: boolean;
  pdfplumber?: boolean;
  rapidocr_onnxruntime?: boolean;
  dashscope_configured?: boolean;
  deepseek_configured?: boolean;
  http_status?: number;
  error?: string;
  url?: string;
}

export interface SystemHealthData {
  status: string;
  app_name: string;
  version: string;
  banned_words_count: number;
  engines_health: {
    direct_web_searcher?: EngineProbeItem & { mode?: string };
    llm_gateway?: EngineProbeItem;
    trafilatura?: EngineProbeItem;
    crawl4ai: EngineProbeItem;
    document_parser: EngineProbeItem;
    searxng: EngineProbeItem;
    changedetection: EngineProbeItem;
    rsshub: EngineProbeItem;
  };
}

export interface BudgetSummaryData {
  workspace_id: string;
  workspace_name: string;
  monthly_budget_cny: number;
  monthly_spent_cny: number;
  remaining_budget_cny: number;
  usage_ratio: number;
  run_count_this_month: number;
}

export interface PlatformCatalogItem {
  key: string;
  name: string;
  category: string;
  domain: string;
  cost_tag: string;
  ai_affinity: string;
  login_wall: boolean;
  default_enabled: boolean;
  advice: string;
}

export interface PlatformCatalogData {
  categories: Array<{ key: string; label: string }>;
  platforms: PlatformCatalogItem[];
}

export interface CompetitorDimension {
  key: string;
  label: string;
}

export interface CompetitorMatrixRow {
  entity_id: string;
  name: string;
  role: "self" | "competitor";
  domains: string[];
  objective_metrics: {
    covered_platforms: number;
    search_top_hits: number;
    ai_recommended_count: number;
  };
  dimension_values: Record<string, string>;
  crawl_summary?: {
    url?: string;
    title?: string;
    word_count?: number;
    engine?: string;
  };
}

export interface CompetitorMatrixData {
  workspace_id: string;
  workspace_name: string;
  dimensions: CompetitorDimension[];
  rows: CompetitorMatrixRow[];
}

export interface FullDiagnosisSummary {
  workspace_id: string;
  company_name: string;
  website_url: string;
  generated_at: string;
  core_products: string[];
  site_crawl: {
    reachable: boolean;
    target_url: string;
    crawled_page_count: number;
    crawled_pages?: Array<{
      section: string;
      url: string;
      label: string;
      title: string;
      text_chars: number;
      clean_excerpt?: string;
    }>;
    company_intro?: string;
    products?: string[];
    spec_rows?: Array<{ subject: string; attribute: string; value: string; source_url: string }>;
    certifications?: string[];
    contacts?: { phones: string[]; address: string };
  };
  platform_probe: {
    search_available: boolean;
    search_error?: string | null;
    total_probed: number;
    covered_count: number;
    blank_count: number; blank_count_note?: string;
    platforms: Array<{
      key: string;
      name: string;
      category: string;
      domain: string;
      detected: boolean;
      hit_count: number;
      score: number | null;
      status_label: string;
      needs_plugin_capture: boolean;
      has_negative: boolean;
      top_hits: Array<{ title: string; url: string; snippet?: string }>;
      search_query?: string; verify_search_url?: string;
      cost_tag: string;
      ai_affinity: string;
      diag_card: {
        fact: string;
        impact: string;
        prescription: string;
        action_target: string;
      };
    }>;
  };
  competitors: Array<{
    name: string;
    appear_count: number;
    best_rank: number | null;
    sample_domains: string[];
    sample_url: string;
    page_dissection?: CompetitorPageDissection | null;
  }>;
  keywords: Array<{
    text: string;
    source_type: string;
    intent: string;
    buyer_role: string;
    quadrant: string;
    grade_label: string;
    commercial_score: number;
    is_rejected: boolean;
  }>;
  blue_ocean_cards: Array<{
    product: string;
    direction: string;
    search_query: string;
    evidence_note: string;
    opportunity_score: number;
    score_note: string;
    why_fit: string;
    first_step: string;
    evidence_urls: Array<{ title: string; url: string; domain: string }>;
    signal_available: boolean;
  }>;
  citation_map?: CitationMapData;
  ai_probe?: {
    ran: boolean;
    status: string;
    message: string;
    channel_name?: string;
    channel_key?: string;
    question_count?: number;
    question_texts?: string[];
    discovered_competitors?: string[];
  };
  stats: {
    crawled_pages: number;
    facts_created: number;
    platforms_probed: number;
    platforms_covered: number;
    competitors_created: number;
    keywords_created: number;
    blue_ocean_count: number;
    cited_domains?: number;
  };
}

export interface CitationMapData {
  total_cited_urls: number;
  unique_domains: number;
  category_breakdown: Array<{ category: string; count: number; share_pct: number }>;
  top_domains: Array<{
    domain: string;
    category: string;
    hit_count: number;
    share_pct: number;
    sample_urls: Array<{ title: string; url: string }>;
  }>;
  top_urls?: Array<{ title: string; url: string; domain: string; category: string; hit_count?: number }>;
  empty_reason?: string | null;
}

export interface CompetitorPageDissection {
  url: string;
  engine: string;
  title: string;
  title_pattern: string;
  word_count: number;
  table_count: number;
  faq_count: number;
  headings: string[];
  blind_spots: string[];
  markdown_excerpt: string;
}

export function fetchWorkspacesList(): Promise<WorkspaceItem[]> {
  return requestApiJson<WorkspaceItem[]>(API_ENDPOINTS.WORKSPACES);
}

export function deleteWorkspaceApi(workspaceId: string): Promise<{ deleted_id: string }> {
  return requestApiJson<{ deleted_id: string }>(API_ENDPOINTS.workspaceDetail(workspaceId), {
    method: "DELETE",
  });
}

export function updateWorkspaceApi(
  workspaceId: string,
  payload: Record<string, unknown>
): Promise<WorkspaceItem> {
  return requestApiJson<WorkspaceItem>(API_ENDPOINTS.workspaceDetail(workspaceId), {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function purgeDirtyFactsApi(
  workspaceId: string
): Promise<{ deleted_count: number; remaining_count: number }> {
  return requestApiJson(API_ENDPOINTS.workspaceFactsPurgeDirty(workspaceId), {
    method: "POST",
  });
}

export function fetchConflictCheckApi(workspaceId: string): Promise<{
  has_conflict: boolean;
  conflicts: Array<{ other_workspace_name: string; overlapping_products: string[]; reason: string }>;
}> {
  return requestApiJson(API_ENDPOINTS.workspaceConflictCheck(workspaceId));
}

export function fetchIndustryPacksApi(): Promise<Array<Record<string, unknown>>> {
  return requestApiJson(API_ENDPOINTS.INDUSTRY_PACKS);
}

export function fetchSystemHealth(): Promise<SystemHealthData> {
  return requestApiJson<SystemHealthData>(API_ENDPOINTS.HEALTH, undefined, REQUEST_CONFIG.HEALTH_TIMEOUT_MS);
}

export function fetchWorkspaceBudgetSummary(workspaceId: string): Promise<BudgetSummaryData> {
  return requestApiJson<BudgetSummaryData>(API_ENDPOINTS.workspaceBudgetSummary(workspaceId));
}

export function fetchPlatformsCatalog(): Promise<PlatformCatalogData> {
  return requestApiJson<PlatformCatalogData>(API_ENDPOINTS.SYSTEM_PLATFORMS);
}

export function savePlatformsCatalog(payload: PlatformCatalogData): Promise<PlatformCatalogData> {
  return requestApiJson<PlatformCatalogData>(API_ENDPOINTS.SYSTEM_PLATFORMS, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export interface FullDiagnosisPayload {
  company_name: string;
  website_url?: string;
  main_products?: string[];
  industry_label?: string;
  target_customers?: string;
  common_questions?: string[];
  excluded_orders?: string;
  industry_pack?: string;
  enabled_platform_keys?: string[];
  run_ai_probe?: boolean;
  confirm_live_cost?: boolean;
  probe_mode?: "free" | "paid";
  probe_question_limit?: number;
}

export function runFullDiagnosisApi(payload: FullDiagnosisPayload): Promise<FullDiagnosisSummary> {
  return requestApiJson<FullDiagnosisSummary>(API_ENDPOINTS.FULL_DIAGNOSIS, { method: "POST", body: JSON.stringify(payload) }, REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS);
}

export function deepCrawlWorkspaceApi(
  workspaceId: string,
  payload?: { website_url?: string; main_products?: string[]; enabled_platform_keys?: string[] }
): Promise<FullDiagnosisSummary> {
  return requestApiJson<FullDiagnosisSummary>(
    API_ENDPOINTS.workspaceDeepCrawl(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(payload || {}),
    },
    REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
  );
}

export function fetchCompetitorMatrix(workspaceId: string): Promise<CompetitorMatrixData> {
  return requestApiJson<CompetitorMatrixData>(API_ENDPOINTS.workspaceCompetitorMatrix(workspaceId));
}

export function saveCompetitorDimensions(
  workspaceId: string,
  dimensions: CompetitorDimension[]
): Promise<CompetitorMatrixData> {
  return requestApiJson<CompetitorMatrixData>(API_ENDPOINTS.workspaceCompetitorDimensions(workspaceId), {
    method: "PUT",
    body: JSON.stringify({ dimensions }),
  });
}

export function patchEntityMatrixValues(
  workspaceId: string,
  entityId: string,
  payload: { dimension_values?: Record<string, string>; auto_extract?: boolean; target_url?: string }
): Promise<{ entity_id: string; name: string; dimension_values: Record<string, string> }> {
  return requestApiJson(
    API_ENDPOINTS.workspaceEntityMatrixValues(workspaceId, entityId),
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    },
    REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
  );
}

export function dissectCompetitorPageApi(
  workspaceId: string,
  url: string
): Promise<CompetitorPageDissection> {
  return requestApiJson<CompetitorPageDissection>(
    API_ENDPOINTS.workspaceCompetitorCrawlPage(workspaceId),
    {
      method: "POST",
      body: JSON.stringify({ url }),
    },
    REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
  );
}

export function fetchCompetitorWatches(workspaceId: string): Promise<Array<Record<string, unknown>>> {
  return requestApiJson(API_ENDPOINTS.workspaceCompetitorWatches(workspaceId));
}

export function addCompetitorWatch(
  workspaceId: string,
  payload: { entity_name: string; url: string; note?: string }
): Promise<Record<string, unknown>> {
  return requestApiJson(API_ENDPOINTS.workspaceCompetitorWatches(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteCompetitorWatch(workspaceId: string, watchId: string): Promise<{ deleted_id: string }> {
  return requestApiJson(API_ENDPOINTS.workspaceCompetitorWatchDetail(workspaceId, watchId), {
    method: "DELETE",
  });
}

export function syncCompetitorWatchesApi(workspaceId: string): Promise<Record<string, unknown>> {
  return requestApiJson(
    API_ENDPOINTS.workspaceCompetitorWatchesSync(workspaceId),
    {
      method: "POST",
      body: JSON.stringify({ mode: "live" }),
    },
    30000
  );
}

export function convertToClientPortalApi(workspaceId: string): Promise<{
  workspace_id: string;
  workspace_name: string;
  tier: string;
  client_portal_enabled: boolean;
}> {
  return requestApiJson(API_ENDPOINTS.workspaceConvertOfficial(workspaceId), {
    method: "POST",
  });
}

export function fetchWorkspaceMemories(workspaceId: string): Promise<Array<{ id: string; category: string; content: string; source: string; created_at: string }>> {
  return requestApiJson(API_ENDPOINTS.workspaceMemories(workspaceId));
}

export function addWorkspaceMemory(
  workspaceId: string,
  payload: { category: string; content: string; source?: string }
): Promise<{ id: string; category: string; content: string }> {
  return requestApiJson(API_ENDPOINTS.workspaceMemories(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function deleteWorkspaceMemory(workspaceId: string, memoryId: string): Promise<{ deleted_id: string }> {
  return requestApiJson(API_ENDPOINTS.workspaceMemoryDetail(workspaceId, memoryId), {
    method: "DELETE",
  });
}

export function fetchAdminOverview(): Promise<{
  banned_words: string[];
  platform_preferences: Record<string, unknown>;
  channels: Array<Record<string, unknown>>;
  crawler_nodes: Array<{ name: string; role: string; status: string; license: string }>;
  monthly_budget_default_cny: number;
}> {
  return requestApiJson(API_ENDPOINTS.SYSTEM_ADMIN_OVERVIEW);
}

export function saveBannedWordsApi(words: string[]): Promise<{ banned_words: string[]; count: number }> {
  return requestApiJson(API_ENDPOINTS.SYSTEM_BANNED_WORDS, {
    method: "PUT",
    body: JSON.stringify({ words }),
  });
}

export function compilePlatformAssetApi(
  workspaceId: string,
  payload: {
    platform_key: string;
    topic: string;
    competitor_weakness?: string;
    custom_notes?: string;
    fact_card_ids?: string[];
  }
): Promise<{
  platform_key: string;
  platform_name?: string;
  strategy_tip?: string;
  title: string;
  content_markdown: string;
  content_html?: string;
  plain_text?: string;
  word_count?: number;
  facts_used_count?: number;
  compliance_warnings?: string[];
  asset_id?: string;
  generation_mode?: "llm_live" | "offline_structured";
}> {
  return requestApiJson(
    API_ENDPOINTS.workspaceCompilePlatformAsset(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(payload),
    },
    REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
  );
}

/**
 * 微信公众号富文本一键带样式直贴复制（保留第 4 版 ClipboardItem 底层能力，降级支持纯文本）。
 */
export async function copyRichHtmlToClipboard(html: string, plainText: string): Promise<boolean> {
  try {
    if (typeof ClipboardItem !== "undefined" && navigator.clipboard && navigator.clipboard.write) {
      const htmlBlob = new Blob([html], { type: "text/html" });
      const textBlob = new Blob([plainText], { type: "text/plain" });
      await navigator.clipboard.write([
        new ClipboardItem({
          "text/html": htmlBlob,
          "text/plain": textBlob,
        }),
      ]);
      return true;
    }
    await navigator.clipboard.writeText(plainText);
    return true;
  } catch {
    return false;
  }
}
