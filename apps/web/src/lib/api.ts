export const API_BASE = import.meta.env.VITE_API_BASE || "";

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
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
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
  return JSON.parse(rawText) as T;
}
