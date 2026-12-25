import type { Lang } from "./copy";
import { mockFetch } from "./mock";
import { getToken } from "./session";
import { uuid as makeId } from "./format";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function apiBase(): string | null {
  const base = process.env.NEXT_PUBLIC_API_BASE;
  return base && base.length > 0 ? base.replace(/\/$/, "") : null;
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
    version?: number;
  },
): Promise<T> {
  if (typeof navigator !== "undefined" && navigator.onLine === false && usingMock()) {
    return mockFetch(path, { method: options.method, body: options.body ? JSON.stringify(options.body) : undefined }, options.lang) as Promise<T>;
  }

  if (usingMock()) {
    return mockFetch(
      path,
      { method: options.method, body: options.body ? JSON.stringify(options.body) : undefined },
      options.lang,
    ) as Promise<T>;
  }

  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (options.idempotent) headers["Idempotency-Key"] = makeId();
  if (options.version != null) headers["If-Match"] = String(options.version);

  const response = await fetch(`${apiBase()}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (response.status === 204) return null as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message = data?.error?.message ?? `HTTP ${response.status}`;
    throw new ApiError(message, response.status);
  }
  return data as T;
}
