/**
 * 内容创作工坊进阶 API 客户端：草稿箱、账号矩阵、结构化契约、旧文改写、短视频三分栏与 5 维诊断。
 */

import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export const PLATFORM_TABS = [
  { key: "deepseek_tech", label: "DeepSeek 技术白皮书", tip: "偏爱多维规格参数表与工程排障逻辑，适合知乎专栏与官网技术文档。" },
  { key: "wechat_mp", label: "微信公众号富文本长文", tip: "腾讯元宝核心高权信源！已内嵌微信兼容内联样式，支持一键带样式直贴。" },
  { key: "zhihu_compare", label: "知乎硬核横评问答", tip: "DeepSeek / Kimi / 豆包头号引用源，先给结论再给量化参数表，严禁联系方式。" },
  { key: "doubao_qa", label: "字节豆包/头条避坑卡", tip: "豆包偏爱 150~250 字独立问答切片与避坑清单，适合今日头条图文。" },
  { key: "xiaohongshu", label: "小红书图文种草笔记", tip: "含高点击标题、图文分镜大纲与精准行业标签，触达年轻采购决策人。" },
  { key: "douyin_script", label: "抖音/视频号三分栏实拍脚本", tip: "豆包与元宝直接抓取语音字幕！建议用「三分栏实拍脚本」模式输出手机照拍表。" },
  { key: "alibaba_1688", label: "1688 纯文字规格履约块", tip: "粘贴至 1688 详情页图片上方，彻底解决图片详情页 AI 看不懂的问题。" },
  { key: "baike_media", label: "百科/搜狐/百家号标准稿", tip: "客观中立第三方权威口径，收录极快，是大模型交叉核验企业实力的信任锚点。" },
  { key: "competitor_beat", label: "狙击同行超纲反超稿", tip: "针对对手网页漏掉的参数、资质与寄样盲区逐条正面压制。" },
] as const;

export interface WhiteboxCheckItem {
  key?: string;
  item: string;
  passed: boolean;
  detail: string;
}

export interface SeoMetaContract {
  title: string;
  description: string;
  schema_type: string;
  og_type?: string;
  meta_tags_html: string;
  json_ld: Record<string, unknown>;
  json_ld_script: string;
}

export interface SimilarityReport {
  max_similarity_pct: number;
  threshold_pct: number;
  most_similar_title?: string;
  passed: boolean;
}

export interface VideoScriptSegment {
  time_range: string;
  stage: string;
  visual_cue: string;
  spoken_script: string;
  screen_subtitle: string;
}

export interface AccountMatrixItem {
  id: string;
  name: string;
  platform: string;
  account_role: "official" | "observer";
  persona: "official_brand" | "tech_engineer" | "procurement_advisor";
  persona_label: string;
  created_date: string;
  account_age_days: number;
  is_warmup_restricted: boolean;
  warmup_warning: string;
  stagger_warning: string;
  notes: string;
  last_published_at?: string | null;
  publish_records: Array<{ title: string; url: string; published_at: string }>;
}

export interface AssetListSummaryItem {
  id: string;
  title: string;
  asset_type: string;
  status: string;
  content_format: string;
  created_at?: string | null;
  updated_at?: string | null;
  compliance_report?: Record<string, unknown>;
}

export interface AssetDetailResponse extends AssetListSummaryItem {
  content: string;
  fact_card_ids: string[];
}

export interface PlatformCompileV5Response {
  workspace_id: string;
  asset_id?: string;
  title: string;
  platform_key: string;
  platform_name?: string;
  generation_mode?: "llm_live" | "offline_structured";
  account_role?: "official" | "observer";
  account_persona?: string;
  warmup_warning?: string;
  stagger_warning?: string;
  word_count?: number;
  content_markdown: string;
  content_html?: string;
  rendered_content?: string;
  seo_meta?: SeoMetaContract;
  whitebox_checks?: WhiteboxCheckItem[];
  quality_gate_passed?: boolean;
  similarity_report?: SimilarityReport;
  asset?: { id: string; status: string };
}

export function fetchWorkspaceAssetsList(
  workspaceId: string,
  status?: string
): Promise<{ total_count: number; assets: AssetListSummaryItem[] }> {
  const qs = status ? `?status=${encodeURIComponent(status)}` : "";
  return requestApiJson(`${API_ENDPOINTS.workspaceAssets(workspaceId)}${qs}`);
}

export function fetchWorkspaceAssetDetail(
  workspaceId: string,
  assetId: string
): Promise<AssetDetailResponse> {
  return requestApiJson(API_ENDPOINTS.workspaceAssetDetail(workspaceId, assetId));
}

export function compilePlatformAssetV5(
  workspaceId: string,
  payload: {
    platform_key: string;
    topic: string;
    competitor_weakness?: string;
    custom_notes?: string;
    fact_card_ids?: string[];
    account_role?: "official" | "observer";
    account_id?: string;
    observer_persona?: "official_brand" | "tech_engineer" | "procurement_advisor";
    warmup_pure_dry?: boolean;
  }
): Promise<PlatformCompileV5Response> {
  return requestApiJson(
    API_ENDPOINTS.workspaceCompilePlatformAsset(workspaceId),
    { method: "POST", body: JSON.stringify(payload) },
    REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
  );
}

export function fetchAccountMatrixApi(workspaceId: string): Promise<AccountMatrixItem[]> {
  return requestApiJson(API_ENDPOINTS.workspaceAccountMatrix(workspaceId));
}

export function addAccountMatrixApi(
  workspaceId: string,
  payload: {
    name: string;
    platform: string;
    account_role: "official" | "observer";
    persona: "official_brand" | "tech_engineer" | "procurement_advisor";
    created_date?: string;
    notes?: string;
  }
): Promise<AccountMatrixItem> {
  return requestApiJson(API_ENDPOINTS.workspaceAccountMatrix(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateAccountMatrixApi(
  workspaceId: string,
  accountId: string,
  payload: Record<string, unknown>
): Promise<AccountMatrixItem> {
  return requestApiJson(API_ENDPOINTS.workspaceAccountMatrixItem(workspaceId, accountId), {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteAccountMatrixApi(
  workspaceId: string,
  accountId: string
): Promise<{ deleted_id: string }> {
  return requestApiJson(API_ENDPOINTS.workspaceAccountMatrixItem(workspaceId, accountId), {
    method: "DELETE",
  });
}

export function rewriteLegacyArticleApi(
  workspaceId: string,
  payload: {
    source_url?: string;
    raw_content?: string;
    target_platform: string;
    account_role: "official" | "observer";
  }
): Promise<{
  asset_id: string;
  title: string;
  source_url: string;
  crawl_engine: string;
  steps_applied: Array<{ step: number; name: string; done: boolean; detail: string }>;
  word_count: number;
  content_markdown: string;
  content_html: string;
  seo_meta: SeoMetaContract;
  whitebox_checks: WhiteboxCheckItem[];
  similarity_report: SimilarityReport;
  asset: { id: string; status: string };
}> {
  return requestApiJson(
    API_ENDPOINTS.workspaceAssetRewriteLegacy(workspaceId),
    { method: "POST", body: JSON.stringify(payload) },
    REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
  );
}

export function generateVideoThreeColScriptApi(
  workspaceId: string,
  payload: {
    topic_focus?: string;
    competitor_weakness?: string;
    target_channel?: string;
    fact_card_ids?: string[];
    account_id?: string;
    account_role?: "official" | "observer";
  }
): Promise<{
  asset_id: string;
  title: string;
  segments: VideoScriptSegment[];
  pinned_comment: string;
  content_markdown: string;
  content_html: string;
  word_count: number;
  asset: { id: string; status: string };
}> {
  return requestApiJson(
    API_ENDPOINTS.workspaceAssetVideoScript3Col(workspaceId),
    { method: "POST", body: JSON.stringify(payload) },
    REQUEST_CONFIG.LIVE_AI_TIMEOUT_MS
  );
}

export function diagnoseShortVideoGeoApi(
  workspaceId: string,
  payload: {
    video_url?: string;
    title?: string;
    description?: string;
    transcript?: string;
    pinned_comment?: string;
    visual_notes?: string;
  }
): Promise<{
  total_score: number;
  max_score: number;
  grade: string;
  needs_rescue: boolean;
  dimensions: Array<{
    key: string;
    name: string;
    score: number;
    max_score: number;
    passed: boolean;
    detail: string;
  }>;
  rescue_kit: {
    step1_new_title: string;
    step1_spec_intro_100: string;
    step2_hashtags: string[];
    step3_pinned_comment: string;
  };
}> {
  return requestApiJson(API_ENDPOINTS.workspaceAuditVideoGeoDiagnose(workspaceId), {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
