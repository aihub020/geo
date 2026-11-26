import { REQUEST_CONFIG } from "../config/apiConfig";

export interface ApiEnvelope<T> {
  code: number;
  message: string;
  data: T;
}

/**
 * 统一解析后端 REST 响应；遇到 Nginx 502/504 等非 JSON 网关页面时给出明确中文排障提示。
 */
export async function parseApiResponse<T>(response: Response): Promise<T> {
  const contentType = (response.headers.get("content-type") ?? "").toLowerCase();
  const rawText = await response.text();

  if (!contentType.includes("application/json")) {
    const trimmed = rawText.trim();
    if (trimmed.startsWith("<") || response.status >= 500) {
      throw new Error(
        `后端容器未就绪或启动异常（HTTP ${response.status}），请执行 docker compose ps 与 docker logs geo_backend 排查`
      );
    }
    throw new Error(`后端返回非 JSON 响应（HTTP ${response.status}）`);
  }

  let payload: ApiEnvelope<T>;
  try {
    payload = JSON.parse(rawText) as ApiEnvelope<T>;
  } catch {
    throw new Error(`后端响应 JSON 解析失败（HTTP ${response.status}）`);
  }

  if (!response.ok || payload.code !== 0) {
    throw new Error(payload.message || `HTTP ${response.status}`);
  }
  return payload.data;
}

export async function requestApiJson<T>(
  url: string,
  init?: RequestInit,
  timeoutMs: number = REQUEST_CONFIG.DEFAULT_TIMEOUT_MS
): Promise<T> {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  try {
    const isFormData = typeof FormData !== "undefined" && init?.body instanceof FormData;
    const response = await fetch(url, {
      ...init,
      headers: isFormData
        ? { ...(init?.headers ?? {}) }
        : { "Content-Type": "application/json", ...(init?.headers ?? {}) },
      signal: controller.signal,
    });
    return await parseApiResponse<T>(response);
  } finally {
    window.clearTimeout(timer);
  }
}
