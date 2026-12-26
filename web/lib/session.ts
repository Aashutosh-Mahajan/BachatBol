import type { Lang } from "./copy";
import { deviceLang, isLang } from "./langs";
import { otherTabAction } from "./otherTab";

const TOKEN_KEY = "bachatbol.token";
const LANG_KEY = "bachatbol.lang";
const DEMO_KEY = "bachatbol.demo";
const ACCOUNT_KEY = "bachatbol.account";
const PRIVATE_TOKEN_KEY = "bachatbol.private.token";
const PRIVATE_ACCOUNT_KEY = "bachatbol.private.account";
const DEMO_VOICE_KEY = "bachatbol.demoVoice";

// The session this tab was loaded with, or has opened itself since.
let tabToken: string | null = typeof window === "undefined" ? null : localStorage.getItem(TOKEN_KEY);

/** True when another tab changed the account. This tab is then already loading again: send nothing. */
export function leftToOtherTab(): boolean {
  if (typeof window === "undefined") return false;
  const action = otherTabAction(tabToken, localStorage.getItem(TOKEN_KEY));
  if (action === "stay") return false;
  // Loading again empties every form and turns the microphone off.
  if (action === "reload") window.location.reload();
  else window.location.replace("/");
  return true;
}

/** The session requests are sent with: this tab's own, never one that another tab has just stored. */
export function getTabToken(): string | null {
  migratePrivateAccount();
  return tabToken;
}

/** Follow account changes made in other tabs, also after the browser brings this page back from its cache. */
export function watchOtherTabs(): () => void {
  leftToOtherTab();
  window.addEventListener("storage", leftToOtherTab);
  window.addEventListener("pageshow", leftToOtherTab);
  return () => {
    window.removeEventListener("storage", leftToOtherTab);
    window.removeEventListener("pageshow", leftToOtherTab);
  };
}

function migratePrivateAccount() {
  if (typeof window === "undefined") return;
  if (localStorage.getItem(PRIVATE_TOKEN_KEY)) return;
  const token = localStorage.getItem(TOKEN_KEY);
  if (token && localStorage.getItem(DEMO_KEY) === "0") {
    localStorage.setItem(PRIVATE_TOKEN_KEY, token);
    const accountId = localStorage.getItem(ACCOUNT_KEY);
    if (accountId) localStorage.setItem(PRIVATE_ACCOUNT_KEY, accountId);
  }
}

function rotateDemoVoiceKey() {
  localStorage.setItem(DEMO_VOICE_KEY, crypto.randomUUID());
}

function setActiveSession(token: string, isDemo: boolean, accountId: string | null) {
  tabToken = token;
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(DEMO_KEY, isDemo ? "1" : "0");
  if (accountId) localStorage.setItem(ACCOUNT_KEY, accountId);
  else localStorage.removeItem(ACCOUNT_KEY);
  if (isDemo) rotateDemoVoiceKey();
  window.dispatchEvent(new Event("bachatbol:session"));
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  migratePrivateAccount();
  return localStorage.getItem(TOKEN_KEY);
}

export function getPrivateToken(): string | null {
  if (typeof window === "undefined") return null;
  migratePrivateAccount();
  return localStorage.getItem(PRIVATE_TOKEN_KEY);
}

export function getPrivateAccountId(): string | null {
  if (typeof window === "undefined") return null;
  migratePrivateAccount();
  return localStorage.getItem(PRIVATE_ACCOUNT_KEY);
}

export function hasPrivateAccount(): boolean {
  return Boolean(getPrivateToken());
}

export function setSession(token: string, isDemo: boolean, accountId: string | null = null) {
  if (isDemo) {
    setActiveSession(token, true, null);
    return;
  }
  localStorage.setItem(PRIVATE_TOKEN_KEY, token);
  if (accountId) localStorage.setItem(PRIVATE_ACCOUNT_KEY, accountId);
  else localStorage.removeItem(PRIVATE_ACCOUNT_KEY);
  setActiveSession(token, false, accountId);
}

export function setDemoSession(token: string) {
  setActiveSession(token, true, null);
}

export function restorePrivateSession(): boolean {
  const token = getPrivateToken();
  if (!token) return false;
  setActiveSession(token, false, getPrivateAccountId());
  return true;
}

export function getAccountId(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem(ACCOUNT_KEY);
}

export function getDemoVoiceKey(): string | null {
  if (typeof window === "undefined" || !isDemo()) return null;
  let key = localStorage.getItem(DEMO_VOICE_KEY);
  if (!key) {
    key = crypto.randomUUID();
    localStorage.setItem(DEMO_VOICE_KEY, key);
  }
  return key;
}

export function clearSession() {
  // Never sign out an account that another tab opened.
  if (leftToOtherTab()) return;
  tabToken = null;
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(DEMO_KEY);
  localStorage.removeItem(ACCOUNT_KEY);
  window.dispatchEvent(new Event("bachatbol:session"));
}

export function clearPrivateAccount() {
  if (leftToOtherTab()) return;
  localStorage.removeItem(PRIVATE_TOKEN_KEY);
  localStorage.removeItem(PRIVATE_ACCOUNT_KEY);
  clearSession();
}

export function isDemo(): boolean {
  if (typeof window === "undefined") return false;
  return localStorage.getItem(DEMO_KEY) === "1";
}

export function getLang(): Lang {
  if (typeof window === "undefined") return "en-IN";
  const saved = localStorage.getItem(LANG_KEY);
  if (isLang(saved)) return saved;
  return deviceLang(navigator.languages?.length ? navigator.languages : [navigator.language]);
}

export function setLang(lang: Lang) {
  localStorage.setItem(LANG_KEY, lang);
}
