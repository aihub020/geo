/**
 * 全局 API 路径与超时配置中心（禁止在业务组件中硬编码接口字符串）。
 */

export const API_PREFIX = import.meta.env.VITE_API_PREFIX || "/api/v1";

export const API_ENDPOINTS = {
  HEALTH: `${API_PREFIX}/health`,
} as const;

export const REQUEST_CONFIG = {
  HEALTH_TIMEOUT_MS: 6000,
} as const;
