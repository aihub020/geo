import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export interface SourceDocItem {
  id: string;
  workspace_id: string;
  filename: string;
  parse_status: string;
  page_count?: number | null;
  fact_count: number;
  chunk_count?: number;
  created_at: string;
}

export interface DocChunkItem {
  chunk_id: string;
  kind: "heading" | "paragraph" | "table";
  page: number;
  title: string;
  text: string;
  headers?: string[];
  rows?: string[][];
}

export interface ConflictGapAuditData {
  workspace_id: string;
  conflict_count: number;
  gap_count: number;
  conflicts: Array<{ type: string; severity: string; attribute: string; detail: string }>;
  gaps: Array<{ type: string; severity: string; item: string; detail: string }>;
}

export interface ExpiryAlertData {
  workspace_id: string;
  warn_days: number;
  auto_expired_count: number;
  expired_count: number;
  expiring_soon_count: number;
  items: Array<{ id: string; subject: string; attribute: string; expires_at?: string | null; is_expired: boolean; is_expiring_soon: boolean }>;
}

export function fetchWorkspaceDocumentsApi(workspaceId: string): Promise<SourceDocItem[]> {
  return requestApiJson<SourceDocItem[]>(API_ENDPOINTS.workspaceDocuments(workspaceId));
}

export function fetchDocumentChunksApi(
  workspaceId: string,
  documentId: string
): Promise<{ document_id: string; filename: string; chunks: DocChunkItem[] }> {
  return requestApiJson(API_ENDPOINTS.workspaceDocumentChunks(workspaceId, documentId));
}

export function fetchFactExpiryAlertsApi(workspaceId: string): Promise<ExpiryAlertData> {
  return requestApiJson<ExpiryAlertData>(API_ENDPOINTS.workspaceFactExpiryAlerts(workspaceId));
}

export function fetchConflictGapAuditApi(workspaceId: string): Promise<ConflictGapAuditData> {
  return requestApiJson<ConflictGapAuditData>(API_ENDPOINTS.workspaceFactConflictGapAudit(workspaceId));
}

export function updateFactCardApi(
  workspaceId: string,
  factId: string,
  payload: {
    subject?: string;
    attribute?: string;
    raw_value?: string;
    unit?: string | null;
    expires_at?: string | null;
    status?: string;
  }
): Promise<Record<string, unknown>> {
  return requestApiJson(API_ENDPOINTS.workspaceFactDetail(workspaceId, factId), {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function exportFactsCsvApi(workspaceId: string): Promise<{ filename: string; csv: string }> {
  return requestApiJson(API_ENDPOINTS.workspaceFactExportCsv(workspaceId));
}

export function importFactsCsvApi(
  workspaceId: string,
  csvText: string
): Promise<{ created_count: number; error_count: number; errors: string[] }> {
  return requestApiJson(API_ENDPOINTS.workspaceFactImportCsv(workspaceId), {
    method: "POST",
    body: JSON.stringify({ csv_text: csvText }),
  });
}

export function clientConfirmFactApi(
  workspaceId: string,
  factId: string,
  payload: { action: "confirm" | "reject"; raw_value?: string; signed_by?: string }
): Promise<{ id: string; status: string; raw_value: string }> {
  return requestApiJson(API_ENDPOINTS.workspaceFactClientConfirm(workspaceId, factId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
