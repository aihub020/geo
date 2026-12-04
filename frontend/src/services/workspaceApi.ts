import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type WorkspaceTier = "audit" | "managed" | "exclusive";
export type EntityRole = "self" | "competitor";

export interface ExclusiveScope {
  products: string[];
  regions: string[];
}

export interface ContactHook {
  contact_name?: string;
  phone?: string;
  wechat?: string;
  email?: string;
  website?: string;
  cta_text?: string;
  sample_code?: string;
}

export interface WorkspaceItem {
  id: string;
  name: string;
  industry_pack: string;
  tier: WorkspaceTier;
  is_exclusive: boolean;
  exclusive_scope: ExclusiveScope;
  monthly_budget_cny: string | number;
  contact_hook: ContactHook;
  whitelabel_config: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface WorkspaceCreatePayload {
  name: string;
  industry_pack: string;
  tier: WorkspaceTier;
  is_exclusive: boolean;
  exclusive_scope: ExclusiveScope;
  monthly_budget_cny?: number;
  contact_hook: ContactHook;
  whitelabel_config?: Record<string, unknown>;
}

export type WorkspaceUpdatePayload = Partial<WorkspaceCreatePayload>;

export interface ConflictItem {
  other_workspace_id: string;
  other_workspace_name: string;
  other_is_exclusive: boolean;
  overlapping_products: string[];
  overlapping_regions: string[];
  reason: string;
}

export interface ConflictCheckResult {
  workspace_id: string;
  workspace_name: string;
  industry_pack: string;
  is_exclusive: boolean;
  has_conflict: boolean;
  conflicts: ConflictItem[];
}

export interface EntityItem {
  id: string;
  workspace_id: string;
  name: string;
  role: EntityRole;
  aliases: string[];
  negative_aliases: string[];
  domains: string[];
  anchors: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export function batchDeleteWorkspacesApi(
  workspaceIds: string[]
): Promise<{ deleted_ids: string[]; deleted_count: number }> {
  return requestApiJson<{ deleted_ids: string[]; deleted_count: number }>(
    API_ENDPOINTS.workspacesBatchDelete,
    {
      method: "POST",
      body: JSON.stringify({ workspace_ids: workspaceIds }),
    }
  );
}

export interface AdminOverviewData {
  banned_words: string[];
  compliance_rules: Record<string, unknown>;
  platform_preferences: Record<string, unknown>;
  channels: Array<{
    id: string;
    name: string;
    kind: string;
    provider: string;
    model_id: string;
    is_active: boolean;
  }>;
  crawler_nodes: Array<{
    name: string;
    role: string;
    status: string;
    license: string;
  }>;
  monthly_budget_default_cny: number;
}

export function fetchAdminOverview(): Promise<AdminOverviewData> {
  return requestApiJson<AdminOverviewData>(API_ENDPOINTS.SYSTEM_ADMIN_OVERVIEW);
}
