import type { JobStatusPayload } from "./types";

export const API_BASE = import.meta.env.VITE_API_BASE || "";

let cachedSessionToken: string | null = null;

export function setAquilaSessionToken(token: string | null | undefined): void {
  if (token && token.trim()) {
    cachedSessionToken = token.trim();
  }
}

export interface ApiErrorShape {
  error?: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
    request_id?: string;
  };
  detail?: string;
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((init?.headers as Record<string, string>) || {}),
  };
  if (cachedSessionToken) {
    headers["X-Aquila-Session-Token"] = cachedSessionToken;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  });

  // Always read body stream once as text to avoid "body stream already read" TypeError
  const rawText = await res.text();

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    if (rawText) {
      try {
        const errBody = JSON.parse(rawText) as ApiErrorShape;
        if (errBody?.error?.message) {
          message = `[${errBody.error.code}] ${errBody.error.message}`;
        } else if (typeof errBody?.detail === "string") {
          message = `[HTTP_${res.status}] ${errBody.detail}`;
        } else {
          message = `HTTP ${res.status}: ${rawText.slice(0, 240)}`;
        }
      } catch {
        message = `HTTP ${res.status}: ${rawText.slice(0, 240)}`;
      }
    } else if (res.status >= 500) {
      message = `HTTP ${res.status}: Local Backend API (127.0.0.1:8000) returned empty response or is restarting.`;
    }
    throw new Error(message);
  }

  if (!rawText) {
    return {} as T;
  }
  const parsed = JSON.parse(rawText) as T;
  if (
    parsed &&
    typeof parsed === "object" &&
    "session_token" in (parsed as Record<string, unknown>) &&
    typeof (parsed as Record<string, unknown>).session_token === "string"
  ) {
    setAquilaSessionToken((parsed as Record<string, unknown>).session_token as string);
  }
  return parsed;
}

export async function waitForBackgroundJob(
  jobId: string,
  onProgress?: (job: JobStatusPayload) => void,
  pollIntervalMs: number = 450
): Promise<JobStatusPayload> {
  const terminal = new Set(["SUCCEEDED", "FAILED", "CANCELLED"]);
  for (let i = 0; i < 600; i++) {
    const job = await apiRequest<JobStatusPayload>(`/api/v1/jobs/${encodeURIComponent(jobId)}`);
    if (onProgress) onProgress(job);
    if (terminal.has(job.status)) {
      if (job.status === "FAILED") {
        throw new Error(
          `[${job.error?.code || "JOB_FAILED"}] ${job.error?.message || "Background job failed."}`
        );
      }
      if (job.status === "CANCELLED") {
        throw new Error("[JOB_CANCELLED] Task cancelled by user.");
      }
      return job;
    }
    await new Promise((r) => setTimeout(r, pollIntervalMs));
  }
  throw new Error("[JOB_TIMEOUT] Background job polling timed out.");
}
