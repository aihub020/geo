/**
 * 全局 API 路径与超时配置中心（禁止在业务组件中硬编码接口字符串）。
 */

export const API_PREFIX = import.meta.env.VITE_API_PREFIX || "/api/v1";

export const API_ENDPOINTS = {
  HEALTH: `${API_PREFIX}/health`,
  SYSTEM_ADMIN_OVERVIEW: `${API_PREFIX}/system/admin-overview`,
  SYSTEM_SELF_CHECK: `${API_PREFIX}/system/self-check`,
  SYSTEM_BANNED_WORDS: `${API_PREFIX}/system/banned-words`,
  SYSTEM_PLATFORMS: `${API_PREFIX}/system/platforms`,
  SYSTEM_AI_RULES: `${API_PREFIX}/system/ai-rules`,
  SYSTEM_INDUSTRY_PACKS: `${API_PREFIX}/system/industry-packs`,
  systemIndustryPackDetail: (packId: string) => `${API_PREFIX}/system/industry-packs/${packId}`,
  systemChannelDetail: (channelKey: string) => `${API_PREFIX}/system/channels/${channelKey}`,
  SYSTEM_PAID_AI: `${API_PREFIX}/system/paid-ai`,
  INDUSTRY_PACKS: `${API_PREFIX}/industry-packs`,
  WORKSPACES: `${API_PREFIX}/workspaces`,
  FULL_DIAGNOSIS: `${API_PREFIX}/workspaces/full-diagnosis`,
  FULL_DIAGNOSIS_TASKS: `${API_PREFIX}/workspaces/full-diagnosis/tasks`,
  fullDiagnosisTask: (taskId: string) =>
    `${API_PREFIX}/workspaces/full-diagnosis/tasks/${encodeURIComponent(taskId)}`,
  presalesDiagnosis: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/presales-diagnosis`,
  AI_PROBE_OPTIONS: (questionCount: number) =>
    `${API_PREFIX}/workspaces/ai-probe/options?question_count=${questionCount}`,
  workspaceDeepCrawl: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/deep-crawl`,
  workspaceCompetitorCrawlPage: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/competitors/crawl-page`,
  workspaceCompetitorMatrix: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/competitor-matrix`,
  workspaceCompetitorDimensions: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/competitor-dimensions`,
  workspaceEntityMatrixValues: (workspaceId: string, entityId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/entities/${entityId}/matrix-values`,
  workspaceDetail: (workspaceId: string) => `${API_PREFIX}/workspaces/${workspaceId}`,
  clientPortalWorkspace: (workspaceId: string) => `${API_PREFIX}/client-portal/${workspaceId}`,
  workspaceMaintenanceCleanup: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/maintenance/cleanup`,
  workspacesBatchDelete: `${API_PREFIX}/workspaces/batch-delete`,
  workspaceChannels: (workspaceId: string) => `${API_PREFIX}/workspaces/${workspaceId}/channels`,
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
  workspaceFactsPurgeDirty: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/purge-dirty`,
  workspaceFactExpiryAlerts: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/expiry-alerts`,
  workspaceFactExportSignoff: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/export-signoff`,
  workspaceDocumentChunks: (workspaceId: string, documentId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/documents/${documentId}/chunks`,
  workspaceFactClientConfirm: (workspaceId: string, factId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/${factId}/client-confirm`,
  workspaceFactConflictGapAudit: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/conflict-gap-audit`,
  workspaceFactExportCsv: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/export-csv`,
  workspaceFactImportCsv: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/facts/import-csv`,
  workspaceAuditsRun: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/audits/run`,
  workspaceAudits: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/audits`,
  workspaceAuditExportChecklist: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/audits/export-checklist`,
  workspaceQuestions: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions`,
  workspaceQuestionDetail: (workspaceId: string, questionId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/${questionId}`,
  workspaceQuestionsMine: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/mine`,
  workspaceQuestionsCluster: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/cluster`,
  workspaceQuestionsClusterMerge: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/clusters/merge`,
  workspaceQuestionsClassifyQuadrants: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/classify-quadrants`,
  workspaceQuestionSets: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/question-sets`,
  workspaceQuestionSetValidate: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/question-sets/validate`,
  workspaceQuestionSetFreeze: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/question-sets/freeze`,
  CHANNELS: `${API_PREFIX}/channels`,
  workspaceBudgetSummary: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/budget-summary`,
  workspaceRunsEstimate: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/runs/estimate`,
  workspaceRuns: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/runs`,
  workspaceRunDetail: (workspaceId: string, runId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/runs/${runId}`,
  workspaceCalibrationRuns: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/calibration/runs`,
  workspaceCalibrationBoard: (workspaceId: string, runId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/calibration/runs/${runId}/board`,
  CALIBRATION_CAPTURE: `${API_PREFIX}/calibration/capture`,
  workspaceCalibrationScreenshot: (workspaceId: string, filename: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/calibration/screenshots/${encodeURIComponent(filename)}`,
  runJudge: (runId: string) => `${API_PREFIX}/runs/${runId}/judge`,
  workspaceHallucinations: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/hallucinations`,
  workspaceMetricsOverview: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/metrics/overview`,
  workspaceOaHome: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/oa-home`,
  workspaceMetricsDiff: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/metrics/diff`,
  workspaceMetricsTimeline: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/metrics/timeline`,
  workspaceVisibilityReport: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/reports/visibility-audit`,
  workspaceMonthlyAssessmentReport: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/reports/monthly-assessment`,
  workspaceGrabOrderReport: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/reports/grab-order`,
  SIGNAL_PROVIDERS: `${API_PREFIX}/signals/providers`,
  SIGNALS_FETCH: `${API_PREFIX}/signals/fetch`,
  SIGNALS_LIST: `${API_PREFIX}/signals`,
  SIGNALS_TOPICS_ANALYZE: `${API_PREFIX}/signals/topics/analyze`,
  SIGNALS_TOPICS_LIST: `${API_PREFIX}/signals/topics`,
  workspaceBlueOceanAnalyze: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/blue-ocean/analyze`,
  workspaceOpportunities: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/opportunities`,
  workspaceOpportunityDetail: (workspaceId: string, cardId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/opportunities/${cardId}`,
  workspaceOpportunityPromoteQuestions: (workspaceId: string, cardId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/opportunities/${cardId}/promote-questions`,
  BLUE_OCEAN_INDUSTRY_REPORT: `${API_PREFIX}/blue-ocean/industry-report`,
  workspaceAssets: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/assets`,
  workspaceAssetDetail: (workspaceId: string, assetId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/assets/${assetId}`,
  workspaceAssetStatus: (workspaceId: string, assetId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/assets/${assetId}/status`,
  assetComplianceCheck: (assetId: string) =>
    `${API_PREFIX}/assets/${assetId}/compliance-check`,
  ASSET_GENERATORS: `${API_PREFIX}/assets/generators`,
  workspaceAssetsGenerate: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/assets/generate`,
  workspaceDirectory: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/directory`,
  workspaceDirectoryCompile: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/directory/compile`,
  workspaceDirectoryIndexSubmissions: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/directory/index-submissions`,
  workspaceDirectoryDownloadZip: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/directory/download-zip`,
  workspaceDirectoryPushIndex: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/directory/push-index`,
  workspaceActionLogsMeta: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/action-logs/meta`,
  workspaceActionLogs: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/action-logs`,
  workspaceActionLogDetail: (workspaceId: string, actionLogId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/action-logs/${actionLogId}`,
  workspaceActionLogsSyncCitations: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/action-logs/sync-citations`,
  workspacePublishChannels: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/publish-channels`,
  workspaceActionLogDirectPublish: (workspaceId: string, actionLogId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/action-logs/${actionLogId}/direct-publish`,
  // v4.1 新增核心端点
  workspacePublishGate: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/publish-gate`,
  workspaceMemories: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/memories`,
  workspaceMemoryDetail: (workspaceId: string, memoryId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/memories/${memoryId}`,
  workspaceCompetitorWatches: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/competitor-watches`,
  workspaceCompetitorWatchDetail: (workspaceId: string, watchId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/competitor-watches/${watchId}`,
  workspaceCompetitorWatchesSync: (workspaceId: string) =>
`${API_PREFIX}/workspaces/${workspaceId}/competitor-watches/sync`,
  workspaceGrabOrderReportHtml: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/reports/grab-order/html`,
  workspaceDiagnosticProbe: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/diagnostic-probe`,
  workspaceConvertOfficial: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/convert-official`,
  workspaceQuestionFanout: (workspaceId: string, questionId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/${questionId}/fanout`,
  workspaceQuestionsIntentFunnel: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/intent-funnel`,
  workspaceAssetsGenerateCounterAttack: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/assets/generate-counter-attack`,
  workspaceWhiteboxGeoAudit: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/audits/whitebox-geo`,
  PLATFORM_RECIPES: `${API_PREFIX}/assets/platform-recipes`,
  workspaceCompilePlatformAsset: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/assets/compile-platform`,
  workspaceAutoLiveRun: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/runs/auto-live-test`,
  workspaceRunTaskStatus: (workspaceId: string, taskId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/runs/tasks/${taskId}`,
  workspaceMetricsPlatforms: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/metrics/platforms`,
  workspaceDiscoveredCompetitors: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/discovered-competitors`,
  workspaceDiscoveredCompetitorsConfirm: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/discovered-competitors/confirm`,
  workspaceCitationMap: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/citation-map`,
  workspaceQuestionCompetitorComparison: (workspaceId: string, questionId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/${questionId}/competitor-comparison`,
  workspacePlatformPrompts: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/platform-prompts`,
  workspacePlatformPromptItem: (workspaceId: string, platformKey: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/platform-prompts/${platformKey}`,
  workspaceOpportunitiesFourSignals: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/opportunities/four-signals`,
  workspaceQuestionsBatchDelete: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/batch-delete`,
  workspaceQuestionVariants: (workspaceId: string, questionId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/${questionId}/variants`,
  workspaceQuestionsStability: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/questions/stability`,
  workspaceAlertWebhook: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/alert-webhook`,
  workspaceAlertWebhookPatrol: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/alert-webhook/patrol`,
  workspaceCompetitorsThreeTier: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/competitors/three-tier`,
  workspaceCompetitorsCitationGap: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/competitors/citation-gap`,
  workspaceActionCenter: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/action-center`,
  workspaceHallucinationsCleanupDoc: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/hallucinations/cleanup-doc`,
  workspaceAccountMatrix: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/account-matrix`,
  workspaceAccountMatrixItem: (workspaceId: string, accountId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/account-matrix/${accountId}`,
  workspaceAssetRewriteLegacy: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/assets/rewrite-legacy`,
  workspaceAssetVideoScript3Col: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/assets/video-script-3col`,
  workspaceAuditVideoGeoDiagnose: (workspaceId: string) =>
    `${API_PREFIX}/workspaces/${workspaceId}/audits/video-geo-diagnose`,
} as const;

export const REQUEST_CONFIG = {
  HEALTH_TIMEOUT_MS: 6000,
  DEFAULT_TIMEOUT_MS: 10000,
  LIVE_AI_TIMEOUT_MS: 120000,
} as const;
