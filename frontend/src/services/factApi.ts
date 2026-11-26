import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type ParseStatus = "pending" | "parsed" | "failed";
export type FactCardStatus =
  | "draft"
  | "verified"
  | "client_signed"
  | "rejected"
  | "expired";

export interface SourceDocumentItem {
  id: string;
  workspace_id: string;
  filename: string;
  storage_path: string;
  sha256: string;
  parser_used: string | null;
  parse_status: ParseStatus;
  page_count: number | null;
  error_msg: string | null;
  fact_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocumentUploadResult {
  deduplicated: boolean;
  document: SourceDocumentItem;
}

export interface DocumentParseResult {
  document: SourceDocumentItem;
  extracted_count: number;
  queued: boolean;
  task_id: string | null;
}

export interface FactCardItem {
  id: string;
  workspace_id: string;
  category: string;
  subject: string;
  attribute: string;
  raw_value: string;
  unit: string | null;
  normalized_value: number | null;
  normalized_unit: string | null;
  source_doc_id: string;
  source_filename: string;
  source_page: number | null;
  source_excerpt: string | null;
  status: FactCardStatus;
  expires_at: string | null;
  version: number;
  signed_by: string | null;
  signed_at: string | null;
  days_until_expiry: number | null;
  is_expired: boolean;
  is_expiring_soon: boolean;
  created_at: string;
  updated_at: string;
}

export interface FactCardCreatePayload {
  category: string;
  subject: string;
  attribute: string;
  raw_value: string;
  unit?: string | null;
  source_doc_id: string;
  source_page?: number | null;
  source_excerpt?: string | null;
  expires_at?: string | null;
}

export interface FactCardUpdatePayload {
  category?: string;
  subject?: string;
  attribute?: string;
  raw_value?: string;
  unit?: string | null;
  source_page?: number | null;
  source_excerpt?: string | null;
  expires_at?: string | null;
  status?: FactCardStatus;
  signed_by?: string | null;
}

export interface ExpiryAlertResult {
  workspace_id: string;
  warn_days: number;
  auto_expired_count: number;
  expired_count: number;
  expiring_soon_count: number;
  items: FactCardItem[];
}

export interface ExportSignoffResult {
  workspace_id: string;
  workspace_name: string;
  format: "html" | "markdown";
  filename: string;
  output_path: string;
  fact_count: number;
  content: string;
}

function requestFactJson<T>(url: string, init?: RequestInit): Promise<T> {
  return requestApiJson<T>(url, init);
}

export function fetchDocuments(workspaceId: string): Promise<SourceDocumentItem[]> {
  return requestFactJson<SourceDocumentItem[]>(API_ENDPOINTS.workspaceDocuments(workspaceId));
}

export function uploadDocument(
  workspaceId: string,
  file: File
): Promise<DocumentUploadResult> {
  const formData = new FormData();
  formData.append("file", file);
  return requestFactJson<DocumentUploadResult>(
    API_ENDPOINTS.workspaceDocumentUpload(workspaceId),
    { method: "POST", body: formData }
  );
}

export function parseDocument(
  workspaceId: string,
  documentId: string,
  runAsync = false
): Promise<DocumentParseResult> {
  return requestFactJson<DocumentParseResult>(API_ENDPOINTS.documentParse(documentId), {
    method: "POST",
    body: JSON.stringify({ workspace_id: workspaceId, run_async: runAsync }),
  });
}

export function fetchFactCards(
  workspaceId: string,
  filters?: {
    status?: FactCardStatus;
    category?: string;
    source_doc_id?: string;
    expiring_only?: boolean;
  }
): Promise<FactCardItem[]> {
  const params = new URLSearchParams();
  if (filters?.status) params.set("status", filters.status);
  if (filters?.category) params.set("category", filters.category);
  if (filters?.source_doc_id) params.set("source_doc_id", filters.source_doc_id);
  if (filters?.expiring_only) params.set("expiring_only", "true");
  const qs = params.toString();
  const base = API_ENDPOINTS.workspaceFacts(workspaceId);
  return requestFactJson<FactCardItem[]>(qs ? `${base}?${qs}` : base);
}

export function createFactCard(
  workspaceId: string,
  payload: FactCardCreatePayload
): Promise<FactCardItem> {
  return requestFactJson<FactCardItem>(API_ENDPOINTS.workspaceFacts(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateFactCard(
  workspaceId: string,
  factId: string,
  payload: FactCardUpdatePayload
): Promise<FactCardItem> {
  return requestFactJson<FactCardItem>(
    API_ENDPOINTS.workspaceFactDetail(workspaceId, factId),
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export function fetchExpiryAlerts(workspaceId: string): Promise<ExpiryAlertResult> {
  return requestFactJson<ExpiryAlertResult>(
    API_ENDPOINTS.workspaceFactExpiryAlerts(workspaceId)
  );
}

export function exportSignoffSheet(
  workspaceId: string,
  format: "html" | "markdown"
): Promise<ExportSignoffResult> {
  return requestFactJson<ExportSignoffResult>(
    API_ENDPOINTS.workspaceFactExportSignoff(workspaceId),
    {
      method: "POST",
      body: JSON.stringify({ format }),
    }
  );
}
