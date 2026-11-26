import { API_ENDPOINTS } from "../config/apiConfig";
import { requestApiJson } from "./apiClient";

export interface CalibrationRunItem {
  id: string;
  workspace_id: string;
  question_set_id: string;
  question_set_version?: string;
  platform: string;
  channel_name: string;
  status: string;
  target_count: number;
  captured_count: number;
  followup_added_total: number;
  created_at: string;
}

export interface CalibrationTaskItem {
  order: number;
  question_id: string;
  text: string;
  group: "treatment" | "control" | "explore";
  intent: string;
  captured_count: number;
  is_captured: boolean;
  latest_is_valid: boolean | null;
  latest_answer_preview: string;
  latest_citations: Array<{ raw_url: string; domain: string }>;
  latest_screenshot_filename: string | null;
  latest_captured_at: string | null;
}

export interface CalibrationBoardResult {
  run: CalibrationRunItem;
  tasks: CalibrationTaskItem[];
}

export interface CalibrationCapturePayload {
  workspace_id: string;
  run_id: string;
  question_id: string;
  platform: string;
  captured_at?: string;
  page_url?: string;
  answer_text: string;
  citations: Array<{ title: string; url: string }>;
  followup_questions: string[];
  screenshot_base64?: string | null;
}

export interface CalibrationCaptureResult {
  answer_record_id: string;
  workspace_id: string;
  run_id: string;
  question_id: string;
  is_valid: boolean;
  invalid_reason: string | null;
  citation_count: number;
  followup_added_count: number;
  screenshot_filename: string | null;
  run_status: string;
  captured_count: number;
  target_count: number;
}

export function fetchCalibrationRuns(workspaceId: string): Promise<CalibrationRunItem[]> {
  return requestApiJson<CalibrationRunItem[]>(
    API_ENDPOINTS.workspaceCalibrationRuns(workspaceId)
  );
}

export function createCalibrationRun(
  workspaceId: string,
  payload: {
    question_set_id: string;
    platform: string;
    questions_count?: number;
  }
): Promise<CalibrationRunItem> {
  return requestApiJson<CalibrationRunItem>(
    API_ENDPOINTS.workspaceCalibrationRuns(workspaceId),
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

export function fetchCalibrationBoard(
  workspaceId: string,
  runId: string
): Promise<CalibrationBoardResult> {
  return requestApiJson<CalibrationBoardResult>(
    API_ENDPOINTS.workspaceCalibrationBoard(workspaceId, runId)
  );
}

export function captureCalibrationAnswer(
  payload: CalibrationCapturePayload
): Promise<CalibrationCaptureResult> {
  return requestApiJson<CalibrationCaptureResult>(API_ENDPOINTS.CALIBRATION_CAPTURE, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
