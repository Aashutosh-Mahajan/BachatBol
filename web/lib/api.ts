import type { Lang } from "./copy";
import { joinApiUrl } from "./apiUrl";
import { mockFetch } from "./mock";
import { nativeLogout } from "./native";
import { clearSession, getTabToken, leftToOtherTab } from "./session";

const EXPIRED_KEY = "bachatbol.sessionExpired";
let expiring = false;

/** `sentWith` is the token the server refused. A late refusal of an older session must not end this one. */
function expireSession(sentWith: string | null) {
  if (typeof window === "undefined" || expiring || leftToOtherTab() || sentWith !== getTabToken()) return;
  expiring = true;
  nativeLogout();
  clearSession();
  sessionStorage.setItem(EXPIRED_KEY, "1");
  if (window.location.pathname !== "/") window.location.replace("/");
}

export { joinApiUrl };

export class ApiError extends Error {
  status: number;
  /** Seconds to wait, when the server says so. */
  retryAfter: number | null;
  /** The most PDF pages it can read, when that was the problem. */
  maxPages: number | null;
  password?: "required" | "wrong";
  constructor(message: string, status: number, body?: { retry_after_s?: unknown; details?: { max_pages?: unknown; password?: unknown } | null }) {
    super(message);
    this.status = status;
    const password = body?.details?.password;
    if (password === "required" || password === "wrong") this.password = password;
    this.retryAfter = typeof body?.retry_after_s === "number" ? body.retry_after_s : null;
    this.maxPages = typeof body?.details?.max_pages === "number" ? body.details.max_pages : null;
  }
}

function apiBase(): string | null {
  const base = process.env.NEXT_PUBLIC_API_BASE;
  if (!base) return null;
  return base.replace(/\/+$/, "");
}

export function usingMock(): boolean {
  return apiBase() == null;
}

export async function api<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    lang: Lang;
    idempotent?: boolean;
    idempotencyKey?: string;
    version?: number;
    token?: string | null;
  },
): Promise<T> {
  // The page is loading again as the other account. Nothing from this one may be sent.
  if (leftToOtherTab()) return new Promise<T>(() => {});
  const headers: Record<string, string> = {
    Accept: "application/json",
    // The server words its error messages in this language.
    Language: options.lang,
  };
  const token = options.token === undefined ? getTabToken() : options.token;
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.idempotencyKey) headers["Idempotency-Key"] = options.idempotencyKey;
  else if (options.idempotent) {
    throw new Error("IDEMPOTENCY_KEY_REQUIRED");
  }
  if (options.version != null) headers["If-Match"] = String(options.version);

  if (usingMock()) {
    try {
      return (await mockFetch(
        path,
        { method: options.method, headers, body: options.body ? JSON.stringify(options.body) : undefined },
        options.lang,
      )) as T;
    } catch (err) {
      const status = typeof err === "object" && err && "status" in err ? Number(err.status) : 0;
      if (status === 401 && path !== "/demo/session" && path !== "/account/recover" && path !== "/account/login") expireSession(token);
      throw err;
    }
  }

  const response = await fetch(joinApiUrl(apiBase() ?? "", path), {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (response.status === 204) return null as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && path !== "/demo/session" && path !== "/account/recover" && path !== "/account/login") expireSession(token);
    const message = data?.error?.message ?? `HTTP ${response.status}`;
    throw new ApiError(message, response.status);
  }
  return data as T;
}

export async function apiForm<T>(
  path: string,
  options: {
    form: FormData;
    lang: Lang;
    idempotencyKey: string;
    token?: string | null;
  },
): Promise<T> {
  // The page is loading again as the other account. Nothing from this one may be sent.
  if (leftToOtherTab()) return new Promise<T>(() => {});
  const headers: Record<string, string> = {
    Accept: "application/json",
    // The server words its error messages in this language.
    Language: options.lang,
  };
  const token = options.token === undefined ? getTabToken() : options.token;
  if (token) headers.Authorization = `Bearer ${token}`;
  headers["Idempotency-Key"] = options.idempotencyKey;

  if (usingMock()) {
    try {
      return (await mockFetch(path, { method: "POST", headers, body: options.form }, options.lang)) as T;
    } catch (err) {
      const status = typeof err === "object" && err && "status" in err ? Number(err.status) : 0;
      if (status === 401 && path !== "/demo/session" && path !== "/account/recover" && path !== "/account/login") expireSession(token);
      throw err;
    }
  }

  const response = await fetch(joinApiUrl(apiBase() ?? "", path), {
    method: "POST",
    headers,
    body: options.form,
  });

  if (response.status === 204) return null as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    if (response.status === 401 && path !== "/demo/session" && path !== "/account/recover" && path !== "/account/login") expireSession(token);
    const message = data?.error?.code ?? data?.error?.message ?? `HTTP ${response.status}`;
    throw new ApiError(message, response.status, data?.error);
  }
  return data as T;
}

/** POST that answers with a stream of text. The caller reads each part as it arrives. */
export async function apiStream(
  path: string,
  options: { body: unknown; lang: Lang; idempotencyKey: string; signal?: AbortSignal },
  onText: (text: string) => void,
): Promise<void> {
  if (leftToOtherTab()) return new Promise<void>(() => {});
  if (usingMock()) throw new ApiError("SARVAM_UNAVAILABLE", 503);
  const token = getTabToken();
  const response = await fetch(joinApiUrl(apiBase() ?? "", path), {
    method: "POST",
    headers: {
      Accept: "text/event-stream",
      "Content-Type": "application/json",
      Language: options.lang,
      "Idempotency-Key": options.idempotencyKey,
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(options.body),
    signal: options.signal,
  });
  if (!response.ok || !response.body) {
    if (response.status === 401) expireSession(token);
    const data = await response.json().catch(() => null);
    throw new ApiError(data?.error?.message ?? `HTTP ${response.status}`, response.status);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    onText(decoder.decode(value, { stream: true }));
  }
}
