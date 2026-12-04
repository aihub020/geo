/**
 * 系统自查接口：把“底层功能有没有启动、有没有失败、这次到底有没有数据”摊开给用户看。
 *
 * 为什么单独一个文件：判定口径全在后端 self_check_service，前端只按 level 上色展示，
 * 不允许在页面里二次推断“应该是好的”，否则又会变回乱说话。
 */

import { API_ENDPOINTS, REQUEST_CONFIG } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export type SelfCheckLevel = "ok" | "warn" | "fail";

export interface SelfCheckItem {
  id: string;
  name: string;
  state: "ok" | "not_started" | "failed";
  level: SelfCheckLevel;
  required: boolean;
  detail: string;
  fix: string;
}

export interface SelfCheckChannel {
  channel_key: string;
  name: string;
  provider: string;
  model_id: string;
  is_active: boolean;
  api_key_env: string;
  api_key_ready: boolean;
  returns_citations: boolean;
  unit_cost_cny: number;
}

export interface SelfCheckRun {
  run_id: string;
  workspace_id: string;
  run_type: string;
  status: string;
  repeats: number;
  estimated_cost_cny: number;
  actual_cost_cny: number;
  created_at: string;
  channel: string;
}

export interface SelfCheckProbe {
  workspace_id: string;
  workspace_name: string;
  ran: boolean;
  status: string;
  mode: string;
  channel_name: string;
  citation_count: number;
  actual_cost_cny: number;
  message: string;
  finished_at: string;
}

export interface SelfCheckEvent {
  ts: string;
  level: string;
  source: string;
  action: string;
  status: string;
  message: string;
  detail?: Record<string, unknown>;
}

export interface SelfCheckData {
  generated_at: string;
  verdict: string;
  summary: {
    ok: number;
    warn: number;
    fail: number;
    required_unavailable: number;
    optional_not_started: number;
  };
  checks: SelfCheckItem[];
  channels: SelfCheckChannel[];
  budget: {
    total_budget_cny: number;
    total_spent_cny: number;
    workspaces: Array<Record<string, unknown>>;
  };
  recent_runs: SelfCheckRun[];
  data_health: Record<string, number>;
  probe_history: SelfCheckProbe[];
  events: SelfCheckEvent[];
  failures: SelfCheckEvent[];
}

export function fetchSelfCheck(): Promise<SelfCheckData> {
  return requestApiJson<SelfCheckData>(
    API_ENDPOINTS.SYSTEM_SELF_CHECK,
    undefined,
    REQUEST_CONFIG.DEFAULT_TIMEOUT_MS
  );
}

/** 三态到中文口径：只说事实，不粉饰。 */
export const SELF_CHECK_STATE_LABEL: Record<string, string> = {
  ok: "就绪",
  not_started: "未启动",
  failed: "失败",
};