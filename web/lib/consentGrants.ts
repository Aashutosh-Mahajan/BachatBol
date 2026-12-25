import type { ConsentRequest } from "./contracts";

const KEY = "bachatbol.consentGrants";

type Purpose = ConsentRequest["purpose"];

function load(): Purpose[] {
  if (typeof window === "undefined") return [];
  try {
    const value = JSON.parse(localStorage.getItem(KEY) ?? "[]") as unknown;
    return Array.isArray(value) ? value.filter((item): item is Purpose => typeof item === "string") : [];
  } catch {
    return [];
  }
}

export function grantedOnThisDevice(): Purpose[] {
  return load();
}

export function rememberGrant(purpose: Purpose) {
  if (typeof window === "undefined") return;
  const next = [...new Set([...load(), purpose])];
  localStorage.setItem(KEY, JSON.stringify(next));
}

export function forgetGrant(purpose: Purpose) {
  if (typeof window === "undefined") return;
  localStorage.setItem(KEY, JSON.stringify(load().filter((item) => item !== purpose)));
}

export function clearGrants() {
  if (typeof window === "undefined") return;
  localStorage.removeItem(KEY);
  localStorage.removeItem(VOICE_KEY);
}

const VOICE_KEY = "bachatbol.voiceGrants";

function loadVoice(): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(VOICE_KEY) ?? "[]";
    const value = JSON.parse(raw) as unknown;
    const kept = Array.isArray(value)
      ? value.filter((item): item is string => typeof item === "string" && /^(private|demo):[^:]+$/.test(item))
      : [];
    const next = JSON.stringify(kept);
    if (raw !== next) localStorage.setItem(VOICE_KEY, next);
    return kept;
  } catch {
    localStorage.removeItem(VOICE_KEY);
    return [];
  }
}

export function voiceGrantedFor(sessionId: string | null): boolean {
  return Boolean(sessionId) && loadVoice().includes(sessionId as string);
}

export function rememberVoiceGrant(sessionId: string | null) {
  if (typeof window === "undefined" || !sessionId) return;
  localStorage.setItem(VOICE_KEY, JSON.stringify([...new Set([...loadVoice(), sessionId])]));
}

export function forgetVoiceGrant(sessionId: string | null) {
  if (typeof window === "undefined" || !sessionId) return;
  localStorage.setItem(VOICE_KEY, JSON.stringify(loadVoice().filter((item) => item !== sessionId)));
}
