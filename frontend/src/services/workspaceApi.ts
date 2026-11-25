import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";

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

export interface EntityPayload {
  name: string;
  role: EntityRole;
  aliases: string[];
  negative_aliases: string[];
  domains: string[];
  anchors: Record<string, unknown>;
}

export interface BootstrapBenchmarkResult {
  workspace_id: string;
  industry_pack: string;
  benchmark_brand: string;
  created_count: number;
  skipped_count: number;
  entities: EntityItem[];
}

export interface IndustryPackDetail {
  pack_id: string;
  name: string;
  version: string;
  description: string;
  benchmark_enterprise: {
    brand_name: string;
    aliases: string[];
    sample_competitors: string[];
  } | null;
  entity_anchors: {
    cas_numbers: Array<{ code: string; label: string }>;
    grade_patterns: string[];
    standards: string[];
    major_origins: string[];
  };
  seed_keywords: {
    products: string[];
    processes: string[];
    applications: string[];
  };
  units: {
    key_parameters: Array<{
      name: string;
      canonical_unit: string;
      aliases: string[];
      tolerance: number;
    }>;
  };
  platforms: {
    b2b: Array<{ name: string; domain: string; priority: string }>;
    media_and_associations: Array<{ name: string; domain: string; priority: string }>;
    wiki_and_registry: Array<{ name: string; domain: string; priority: string }>;
  };
}

interface ApiEnvelope<T> {
  code: number;
  message: string;
  data: T;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(
    () => controller.abort(),
    REQUEST_CONFIG.DEFAULT_TIMEOUT_MS
  );

  try {
    const response = await fetch(url, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      signal: controller.signal,
    });
    const payload = (await response.json()) as ApiEnvelope<T>;
    if (!response.ok || payload.code !== 0) {
      throw new Error(payload.message || `HTTP ${response.status}`);
    }
    return payload.data;
  } finally {
    window.clearTimeout(timer);
  }
}

export function fetchIndustryPacks(): Promise<IndustryPackDetail[]> {
  return requestJson<IndustryPackDetail[]>(API_ENDPOINTS.INDUSTRY_PACKS);
}

export function fetchWorkspaces(): Promise<WorkspaceItem[]> {
  return requestJson<WorkspaceItem[]>(API_ENDPOINTS.WORKSPACES);
}

export function createWorkspace(payload: WorkspaceCreatePayload): Promise<WorkspaceItem> {
  return requestJson<WorkspaceItem>(API_ENDPOINTS.WORKSPACES, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateWorkspace(
  workspaceId: string,
  payload: WorkspaceUpdatePayload
): Promise<WorkspaceItem> {
  return requestJson<WorkspaceItem>(API_ENDPOINTS.workspaceDetail(workspaceId), {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteWorkspace(workspaceId: string): Promise<{ deleted_id: string }> {
  return requestJson<{ deleted_id: string }>(API_ENDPOINTS.workspaceDetail(workspaceId), {
    method: "DELETE",
  });
}

export function checkWorkspaceConflict(workspaceId: string): Promise<ConflictCheckResult> {
  return requestJson<ConflictCheckResult>(
    API_ENDPOINTS.workspaceConflictCheck(workspaceId)
  );
}

export function fetchEntities(workspaceId: string): Promise<EntityItem[]> {
  return requestJson<EntityItem[]>(API_ENDPOINTS.workspaceEntities(workspaceId));
}

export function createEntity(
  workspaceId: string,
  payload: EntityPayload
): Promise<EntityItem> {
  return requestJson<EntityItem>(API_ENDPOINTS.workspaceEntities(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateEntity(
  workspaceId: string,
  entityId: string,
  payload: Partial<EntityPayload>
): Promise<EntityItem> {
  return requestJson<EntityItem>(
    API_ENDPOINTS.workspaceEntityDetail(workspaceId, entityId),
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export function deleteEntity(
  workspaceId: string,
  entityId: string
): Promise<{ deleted_id: string }> {
  return requestJson<{ deleted_id: string }>(
    API_ENDPOINTS.workspaceEntityDetail(workspaceId, entityId),
    {
      method: "DELETE",
    }
  );
}

export function bootstrapBenchmarkEntities(
  workspaceId: string
): Promise<BootstrapBenchmarkResult> {
  return requestJson<BootstrapBenchmarkResult>(
    API_ENDPOINTS.workspaceBootstrapBenchmark(workspaceId),
    {
      method: "POST",
    }
  );
}
