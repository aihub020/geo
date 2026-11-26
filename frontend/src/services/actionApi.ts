import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";
import type { GeneratedAssetItem } from "./assetApi";

export interface ActionTypeOption {
  key: string;
  label: string;
  default_layer: string;
}

export interface ActionPlatformOption {
  name: string;
  domain: string;
  url: string;
  category: string;
  priority: string;
}

export interface IndexPlatformOption {
  key: string;
  name: string;
  url: string;
}

export interface ActionLedgerMetaResult {
  workspace_id: string;
  industry_pack: string;
  action_types: ActionTypeOption[];
  platforms: ActionPlatformOption[];
  index_platforms: IndexPlatformOption[];
  ready_assets: GeneratedAssetItem[];
  ready_assets_count: number;
  published_assets_count: number;
}

export interface ActionHitCitationDetail {
  citation_id: string;
  run_id: string;
  question_id: string;
  question_text: string;
  raw_url: string;
  normalized_url: string;
  domain: string;
  captured_at: string | null;
}

export interface ActionCitationHitInfo {
  is_hit: boolean;
  post_publish_hit_count: number;
  pre_publish_hit_count: number;
  hit_run_ids: string[];
  hit_question_ids: string[];
  hit_citations: ActionHitCitationDetail[];
}

export interface ActionLinkedQuestion {
  id: string;
  text: string;
  quadrant: string;
}

export interface ActionLogItem {
  id: string;
  workspace_id: string;
  action_type: string;
  action_type_label: string;
  published_url: string;
  normalized_url: string;
  platform: string;
  published_at: string | null;
  question_ids: string[];
  questions: ActionLinkedQuestion[];
  asset_id: string | null;
  asset_title: string | null;
  asset_type: string | null;
  index_submitted: boolean;
  citation_hit: ActionCitationHitInfo;
  created_at: string | null;
  updated_at: string | null;
}

export interface ActionHitSummary {
  total_actions: number;
  hit_actions: number;
  action_url_hit_rate: number;
  total_post_publish_citation_hits: number;
  total_pre_publish_citation_hits: number;
}

export interface ActionLogListResult {
  workspace_id: string;
  total_count: number;
  all_actions_count: number;
  index_submitted_count: number;
  hit_summary: ActionHitSummary;
  action_logs: ActionLogItem[];
}

export interface ActionLogCreatePayload {
  action_type: string;
  published_url: string;
  platform: string;
  published_at?: string;
  question_ids?: string[];
  asset_id?: string | null;
  index_submitted?: boolean;
}

export interface ActionLogUpdatePayload {
  action_type?: string;
  published_url?: string;
  platform?: string;
  published_at?: string;
  question_ids?: string[];
  index_submitted?: boolean;
}

export interface ActionCitationSyncResult {
  workspace_id: string;
  scanned_citations: number;
  matched_citations: number;
  updated_citations: number;
  hit_summary: ActionHitSummary;
}

export function fetchActionLedgerMeta(workspaceId: string): Promise<ActionLedgerMetaResult> {
  return requestApiJson<ActionLedgerMetaResult>(
    API_ENDPOINTS.workspaceActionLogsMeta(workspaceId)
  );
}

export function fetchActionLogs(
  workspaceId: string,
  filters?: {
    action_type?: string;
    platform?: string;
    index_submitted?: boolean;
  }
): Promise<ActionLogListResult> {
  const params = new URLSearchParams();
  if (filters?.action_type) params.set("action_type", filters.action_type);
  if (filters?.platform) params.set("platform", filters.platform);
  if (filters?.index_submitted !== undefined) {
    params.set("index_submitted", String(filters.index_submitted));
  }
  const qs = params.toString();
  const baseUrl = API_ENDPOINTS.workspaceActionLogs(workspaceId);
  return requestApiJson<ActionLogListResult>(qs ? `${baseUrl}?${qs}` : baseUrl);
}

export function createActionLog(
  workspaceId: string,
  payload: ActionLogCreatePayload
): Promise<{
  action_log: ActionLogItem;
  asset_status: string | null;
  hit_summary: ActionHitSummary;
}> {
  return requestApiJson(API_ENDPOINTS.workspaceActionLogs(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateActionLog(
  workspaceId: string,
  actionLogId: string,
  payload: ActionLogUpdatePayload
): Promise<{
  action_log: ActionLogItem;
  hit_summary: ActionHitSummary;
}> {
  return requestApiJson(API_ENDPOINTS.workspaceActionLogDetail(workspaceId, actionLogId), {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteActionLog(
  workspaceId: string,
  actionLogId: string
): Promise<{ deleted_id: string; workspace_id: string }> {
  return requestApiJson(API_ENDPOINTS.workspaceActionLogDetail(workspaceId, actionLogId), {
    method: "DELETE",
  });
}

export function syncActionLogCitations(
  workspaceId: string
): Promise<ActionCitationSyncResult> {
  return requestApiJson<ActionCitationSyncResult>(
    API_ENDPOINTS.workspaceActionLogsSyncCitations(workspaceId),
    {
      method: "POST",
    }
  );
}
