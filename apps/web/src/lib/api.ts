export const API_BASE = import.meta.env.VITE_API_BASE || "";

export interface ApiErrorShape {
  error?: {
    code: string;
    message: string;
    details?: Record<string, unknown>;
    request_id?: string;
  };
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    ...init,
  });

  if (!res.ok) {
    let message = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as ApiErrorShape;
      if (errBody?.error?.message) {
        message = `[${errBody.error.code}] ${errBody.error.message}`;
      }
    } catch {
      const txt = await res.text();
      if (txt) message = txt.slice(0, 240);
    }
    throw new Error(message);
  }
  return (await res.json()) as T;
}
