import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type AuditDimension =
  | "website"
  | "seo"
  | "b2b"
  | "wiki"
  | "registry"
  | "social"
  | "process";

export interface AuditIssueItem {
  code: string;
  dimension: AuditDimension;
  severity: "critical" | "high" | "medium" | "low";
  title: string;
  business_impact?: string;
  deduction: number;
  recommendation: string;
  evidence: string;
  affected_urls: string[];
}

export interface AuditRecordItem {
  id: string;
  workspace_id: string;
  dimension: AuditDimension;
  target_url: string | null;
  issues_json: AuditIssueItem[];
  consistency_json: Record<string, unknown>;
  score: number | null;
  created_at: string;
  updated_at: string;
}

export interface DimensionSummaryItem {
  dimension: AuditDimension;
  dimension_label: string;
  latest_score: number | null;
  issue_count: number;
  target_url: string | null;
  audited_at: string | null;
}

export interface AuditOverviewResult {
  overall_score: number | null;
  dimension_summary: DimensionSummaryItem[];
  audits: AuditRecordItem[];
}

export interface InquiryItem {
  id: string;
  workspace_id: string;
  channel: string;
  occurred_at: string;
  masked_text: string;
  extracted_questions: string[];
  first_response_mins: number | null;
  followup_count: number;
  is_converted: boolean;
  source_ai: string | null;
  created_at: string;
}

export interface InquiryImportResult {
  imported_count: number;
  masking_stats: Record<string, number>;
  items: InquiryItem[];
}

export interface ProcessDiagnosisResult {
  workspace_id: string;
  total_inquiries: number;
  channel_distribution: Record<string, number>;
  avg_first_response_mins: number | null;
  median_first_response_mins: number | null;
  sla_target_mins: number;
  sla_breach_count: number;
  sla_breach_rate: number;
  avg_followup_count: number;
  converted_count: number;
  conversion_rate: number;
  ai_source_count: number;
  ai_source_rate: number;
  ai_source_breakdown: Record<string, number>;
  top_extracted_questions: string[];
  recommendations: string[];
}

export interface ExportChecklistResult {
  workspace_id: string;
  workspace_name: string;
  format: "html" | "markdown";
  filename: string;
  output_path: string;
  issue_count: number;
  content: string;
}

export function runAudit(
  workspaceId: string,
  payload: {
    dimension: AuditDimension;
    target_url?: string;
    metrics?: Record<string, unknown>;
  }
): Promise<AuditRecordItem> {
  return requestApiJson<AuditRecordItem>(API_ENDPOINTS.workspaceAuditsRun(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function runAllAudits(
  workspaceId: string,
  websiteUrl?: string
): Promise<{ workspace_id: string; audited_dimensions: string[]; overview: AuditOverviewResult }> {
  const query = websiteUrl ? `?website_url=${encodeURIComponent(websiteUrl)}` : "";
  return requestApiJson(`${API_ENDPOINTS.workspaceAudits(workspaceId)}/run-all${query}`, {
    method: "POST",
  });
}

export function fetchAudits(workspaceId: string): Promise<AuditOverviewResult> {
  return requestApiJson<AuditOverviewResult>(API_ENDPOINTS.workspaceAudits(workspaceId));
}

export function exportAuditChecklist(
  workspaceId: string,
  format: "html" | "markdown"
): Promise<ExportChecklistResult> {
  return requestApiJson<ExportChecklistResult>(
    API_ENDPOINTS.workspaceAuditExportChecklist(workspaceId),
    {
      method: "POST",
      body: JSON.stringify({ format }),
    }
  );
}

export function importInquiriesBatch(
  workspaceId: string,
  rows: Array<{
    channel: string;
    text: string;
    first_response_mins?: number;
    followup_count?: number;
    is_converted?: boolean;
    source_ai?: string;
  }>
): Promise<InquiryImportResult> {
  return requestApiJson<InquiryImportResult>(
    API_ENDPOINTS.workspaceInquiriesImport(workspaceId),
    {
      method: "POST",
      body: JSON.stringify({ rows }),
    }
  );
}

export function importInquiriesCsv(
  workspaceId: string,
  file: File
): Promise<InquiryImportResult> {
  const formData = new FormData();
  formData.append("file", file);
  return requestApiJson<InquiryImportResult>(
    API_ENDPOINTS.workspaceInquiriesImportCsv(workspaceId),
    { method: "POST", body: formData }
  );
}

export function fetchInquiries(workspaceId: string): Promise<InquiryItem[]> {
  return requestApiJson<InquiryItem[]>(API_ENDPOINTS.workspaceInquiries(workspaceId));
}

export function fetchProcessDiagnosis(
  workspaceId: string
): Promise<ProcessDiagnosisResult> {
  return requestApiJson<ProcessDiagnosisResult>(
    API_ENDPOINTS.workspaceProcessDiagnosis(workspaceId)
  );
}
