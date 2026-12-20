const API_BASE = import.meta.env.VITE_API_URL ?? "/api";

/** Limpa tokens legados em localStorage (migração para cookies HttpOnly). */
export function clearTokens() {
  try {
    localStorage.removeItem("aster-access");
    localStorage.removeItem("aster-refresh");
    localStorage.removeItem("aster-demo-users-v1");
    localStorage.removeItem("aster-current-user");
    localStorage.removeItem("aster-password-reset-v1");
  } catch {
    /* ignore */
  }
}

export class ApiError extends Error {
  status: number;
  body: unknown;
  constructor(status: number, body: unknown, message?: string) {
    super(message ?? `API ${status}`);
    this.status = status;
    this.body = body;
  }
}

let csrfToken: string | null = null;
let csrfPending: Promise<string> | null = null;
async function getCsrf(): Promise<string> {
  if (csrfToken) return csrfToken;
  if (!csrfPending) csrfPending = fetch(`${API_BASE}/auth/csrf/`, {
    credentials: "include", cache: "no-store", signal: AbortSignal.timeout(10000),
  }).then(async (res) => {
    if (!res.ok) throw new Error("Não foi possível preparar a sessão segura.");
    const data = await res.json();
    csrfToken = data.csrfToken;
    return data.csrfToken as string;
  }).finally(() => { csrfPending = null; });
  return csrfPending;
}

let refreshPending: Promise<boolean> | null = null;
export async function refreshAccess(): Promise<boolean> {
  if (!refreshPending) refreshPending = (async () => {
    const res = await fetch(`${API_BASE}/auth/token/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": await getCsrf() },
      credentials: "include",
      body: JSON.stringify({}),
      signal: AbortSignal.timeout(15000),
    });
    if (!res.ok) clearTokens();
    return res.ok;
  })().finally(() => { refreshPending = null; });
  return refreshPending;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  retry = true,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }

  const method = (options.method ?? "GET").toUpperCase();
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) headers.set("X-CSRFToken", await getCsrf());
  const res = await fetch(`${API_BASE}${path}`, {
    signal: AbortSignal.timeout(60000),
    ...options,
    headers,
    credentials: "include",
  });

  if (res.status === 401 && retry) {
    const ok = await refreshAccess();
    if (ok) return apiFetch<T>(path, options, false);
  }

  if (res.status === 204) return undefined as T;

  const text = await res.text();
  let body: unknown = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = text;
    }
  }

  if (!res.ok) {
    const detail = body && typeof body === "object" && "detail" in body && typeof body.detail === "string" ? body.detail : undefined;
    throw new ApiError(res.status, body, detail);
  }
  return body as T;
}

export type Paginated<T> = {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
};

export function unwrapList<T>(data: Paginated<T> | T[]): T[] {
  return Array.isArray(data) ? data : data.results;
}
