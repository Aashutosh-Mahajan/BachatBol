import type { Lang } from "./copy";

const TOKEN_KEY = "bachatbol.token";
const LANG_KEY = "bachatbol.lang";
const DEMO_KEY = "bachatbol.demo";
const ACCOUNT_KEY = "bachatbol.account";

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(TOKEN_KEY);
}

export function setSession(token: string, isDemo: boolean, accountId: string | null = null) {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(DEMO_KEY, isDemo ? "1" : "0");
  if (accountId) localStorage.setItem(ACCOUNT_KEY, accountId);
  else localStorage.removeItem(ACCOUNT_KEY);
}

export function getAccountId(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(ACCOUNT_KEY);
}

export function clearSession() {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(DEMO_KEY);
  localStorage.removeItem(ACCOUNT_KEY);
}

export function isDemo(): boolean {
  if (typeof window === "undefined") return false;
  return localStorage.getItem(DEMO_KEY) === "1";
}

export function getLang(): Lang {
  if (typeof window === "undefined") return "en-IN";
  return localStorage.getItem(LANG_KEY) === "hi-IN" ? "hi-IN" : "en-IN";
}

export function setLang(lang: Lang) {
  localStorage.setItem(LANG_KEY, lang);
}
