/**
 * AI 实测入口（免费 / 付费）接口。
 *
 * 为什么单独一个文件：入口的模型、单价、预估费用、能否回传引用、Key 是否就绪
 * 全部由后端 probe_channels 维护，前端只透出与展示，禁止在页面里写死价格。
 */

import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export const PROBE_MODE_FREE = "free";
export const PROBE_MODE_PAID = "paid";

export type ProbeMode = typeof PROBE_MODE_FREE | typeof PROBE_MODE_PAID;

export interface AiProbeChannelCandidate {
  channel_key: string;
  channel_name: string;
  model_id: string;
  unit_cost_cny: number;
  billable: boolean;
  api_key_ready: boolean;
  returns_citations: boolean;
}

export interface AiProbeModeOption {
  mode: ProbeMode;
  label: string;
  available: boolean;
  reason: string;
  channel_key: string;
  channel_name: string;
  model_id: string;
  unit_cost_cny: number;
  estimated_cost_cny: number;
  returns_citations: boolean;
  api_key_ready: boolean;
  /** 这个入口到底会不会发 AI 请求：免费为 false，付费为 true。 */
  ai_called?: boolean;
  /** 付费入口展示用：你通道配置里已启用的候选通道，模型与单价原样透出。 */
  candidates?: AiProbeChannelCandidate[];
}

export interface AiProbeOptions {
  modes: AiProbeModeOption[];
  question_count: number;
  default_mode: ProbeMode;
  note: string;
}

export function fetchAiProbeOptions(questionCount: number): Promise<AiProbeOptions> {
  return requestApiJson<AiProbeOptions>(
    API_ENDPOINTS.AI_PROBE_OPTIONS(questionCount),
    undefined,
    REQUEST_CONFIG.DEFAULT_TIMEOUT_MS
  );
}

/** 把预估费用按人民币习惯展示：0 显示 ¥0.00，小额保留到分以下两位有效数字。 */
export function formatCny(amount: number): string {
  if (!Number.isFinite(amount) || amount <= 0) return "¥0.00";
  if (amount < 0.01) return `¥${amount.toFixed(4)}`;
  return `¥${amount.toFixed(2)}`;
}