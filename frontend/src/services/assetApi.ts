import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type AssetContentFormat =
  | "markdown"
  | "html"
  | "text"
  | "json_ld"
  | "catalog_json"
  | "robots_txt"
  | "sitemap_xml";

export type AssetStatus =
  | "draft"
  | "compliance_failed"
  | "ready"
  | "published"
  | "archived";

export interface CompliancePhraseHit {
  word: string;
  excerpt: string;
}

export interface ComplianceReport {
  passed: boolean;
  is_machine_structured?: boolean;
  content_format?: AssetContentFormat;
  has_unconfirmed_placeholder?: boolean;
  blocked_reasons?: string[];
  banned_word_hits?: CompliancePhraseHit[];
  fake_review_hits?: CompliancePhraseHit[];
  unconfirmed_hits?: CompliancePhraseHit[];
  template_placeholder_hits?: CompliancePhraseHit[];
  unverified_fact_ids?: string[];
  syntax_errors?: string[];
  disclosures_applied?: string[];
  checked_at?: string;
}

export interface GeneratedAssetItem {
  id: string;
  workspace_id: string;
  title: string;
  asset_type: string;
  template_version: string;
  content_format: AssetContentFormat;
  require_interest_disclosure: boolean;
  fact_card_ids: string[];
  has_unconfirmed_placeholder: boolean;
  compliance_report: ComplianceReport;
  status: AssetStatus;
  output_path: string | null;
  content?: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface AssetListResult {
  workspace_id: string;
  total_count: number;
  ready_count: number;
  failed_count: number;
  published_count: number;
  assets: GeneratedAssetItem[];
}

export function fetchWorkspaceAssets(workspaceId: string): Promise<AssetListResult> {
  return requestApiJson<AssetListResult>(API_ENDPOINTS.workspaceAssets(workspaceId));
}

export function fetchWorkspaceAssetDetail(
  workspaceId: string,
  assetId: string
): Promise<GeneratedAssetItem> {
  return requestApiJson<GeneratedAssetItem>(
    API_ENDPOINTS.workspaceAssetDetail(workspaceId, assetId)
  );
}

export function createAssetDraft(
  workspaceId: string,
  payload: {
    title: string;
    asset_type: string;
    content: string;
    content_format: AssetContentFormat;
    fact_card_ids?: string[];
    require_interest_disclosure?: boolean;
    run_check_immediately?: boolean;
  }
): Promise<GeneratedAssetItem> {
  return requestApiJson<GeneratedAssetItem>(API_ENDPOINTS.workspaceAssets(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function runAssetComplianceCheck(
  assetId: string,
  payload: {
    workspace_id?: string;
    updated_content?: string;
    content_format?: AssetContentFormat;
    require_interest_disclosure?: boolean;
  }
): Promise<GeneratedAssetItem> {
  return requestApiJson<GeneratedAssetItem>(API_ENDPOINTS.assetComplianceCheck(assetId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function transitionAssetStatus(
  workspaceId: string,
  assetId: string,
  status: AssetStatus
): Promise<GeneratedAssetItem> {
  return requestApiJson<GeneratedAssetItem>(
    API_ENDPOINTS.workspaceAssetStatus(workspaceId, assetId),
    {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }
  );
}

export interface AssetArchetypeMeta {
  code: string;
  name: string;
  target_ai: string;
}

export interface AssetGeneratorMeta {
  asset_type: "article" | "site_fix_pack" | "marketing_plan" | "process_sop";
  display_name: string;
  target_layer: string;
  content_format: string;
  supports_interest_disclosure: boolean;
  description: string;
  supported_archetypes?: AssetArchetypeMeta[];
}

export interface GenerateAssetPayload {
  asset_type: "article" | "site_fix_pack" | "marketing_plan" | "process_sop";
  title?: string;
  topic_focus?: string;
  require_interest_disclosure?: boolean;
  include_contact_hook?: boolean;
  target_platform?: string;
}

export function fetchAssetGenerators(): Promise<AssetGeneratorMeta[]> {
  return requestApiJson<AssetGeneratorMeta[]>(API_ENDPOINTS.ASSET_GENERATORS);
}

export function generateWorkspaceAsset(
  workspaceId: string,
  payload: GenerateAssetPayload
): Promise<GeneratedAssetItem> {
  return requestApiJson<GeneratedAssetItem>(
    API_ENDPOINTS.workspaceAssetsGenerate(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export type DirectoryPageStatus = "draft" | "online" | "degraded" | "offline";

export interface DirectoryIndexSubmissionItem {
  key: string;
  name: string;
  url: string;
  submitted: boolean;
  submitted_at: string | null;
}

export interface DirectoryStatusResult {
  initialized: boolean;
  id?: string;
  workspace_id: string;
  industry_slug?: string;
  slug?: string;
  public_url?: string;
  status?: DirectoryPageStatus;
  status_label?: string;
  fact_count?: number;
  current_verified_facts?: number;
  min_facts_for_index: number;
  is_indexable?: boolean;
  dist_root: string;
  page_dir?: string;
  page_files_exist?: boolean;
  index_submissions: Record<string, DirectoryIndexSubmissionItem>;
  bot_hits_30d?: Record<string, unknown>;
  validation?: Record<string, { valid: boolean; message: string }>;
  previews?: {
    html: string;
    markdown: string;
    schema_jsonld?: string;
    nlweb_mcp?: string;
    catalog_json: string;
    robots_txt: string;
    sitemap_xml: string;
    llms_txt: string;
    nginx_gone_conf: string;
  };
  updated_at?: string | null;
}

export function fetchWorkspaceDirectory(
  workspaceId: string
): Promise<DirectoryStatusResult> {
  return requestApiJson<DirectoryStatusResult>(
    API_ENDPOINTS.workspaceDirectory(workspaceId)
  );
}

export function compileWorkspaceDirectory(
  workspaceId: string,
  payload: { slug?: string; status?: DirectoryPageStatus }
): Promise<DirectoryStatusResult> {
  return requestApiJson<DirectoryStatusResult>(
    API_ENDPOINTS.workspaceDirectoryCompile(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export function updateDirectoryIndexSubmission(
  workspaceId: string,
  platform_key: string,
  submitted: boolean
): Promise<DirectoryStatusResult> {
  return requestApiJson<DirectoryStatusResult>(
    API_ENDPOINTS.workspaceDirectoryIndexSubmissions(workspaceId),
    {
      method: "PATCH",
      body: JSON.stringify({ platform_key, submitted }),
    }
  );
}
