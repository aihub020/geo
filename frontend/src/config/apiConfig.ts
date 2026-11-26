/**
 * 全局 API 路径与超时配置中心（禁止在业务组件中硬编码接口字符串）。
 */

export const API_PREFIX = import.meta.env.VITE_API_PREFIX || "/api/v1";

export const API_ENDPOINTS = {
  HEALTH: `${API_PREFIX}/health`,
  INDUSTRY_PACKS: `${API_PREFIX}/industry-packs`,
  WORKSPACES: `${API_PREFIX}/workspaces`,
  workspaceDetail: (workspaceId: string) => `${API_PREFIX}/workspaces/${workspaceId}`,
  workspaceConflictCheck: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/conflict-check`,
  workspaceEntities: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/entities`,
  workspaceEntityDetail: (workspaceId: string, entityId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/entities/${entityId}`,
  workspaceBootstrapBenchmark: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/entities/bootstrap-benchmark`,
  workspaceDocuments: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/documents`,
  workspaceDocumentUpload: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/documents/upload`,
  documentParse: (documentId: string) =>
    `${API_PREFIX}/documents/${documentId}/parse`,
  workspaceFacts: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts`,
  workspaceFactDetail: (workspaceId: string, factId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/${factId}`,
  workspaceFactExpiryAlerts: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/expiry-alerts`,
  workspaceFactExportSignoff: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/export-signoff`,
  workspaceAuditsRun: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/audits/run`,
  workspaceAudits: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/audits`,
  workspaceAuditExportChecklist: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/audits/export-checklist`,
  workspaceInquiriesImport: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/inquiries/import`,
  workspaceInquiriesImportCsv: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/inquiries/import-csv`,
  INQUIRY_TEMPLATE_CSV: `${API_PREFIX}/inquiries/template-csv`,
  workspaceInquiries: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/inquiries`,
  workspaceProcessDiagnosis: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/process-diagnosis`,
} as const;

export const REQUEST_CONFIG = {
  HEALTH_TIMEOUT_MS: 6000,
  DEFAULT_TIMEOUT_MS: 10000,
} as const;
