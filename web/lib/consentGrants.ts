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
  localStorage.removeItem(OWN_GRANT_KEY);
  forgetOwnVoice();
}

const VOICE_KEY = "bachatbol.voiceGrants";
const OWN_GRANT_KEY = "bachatbol.ownVoiceGrants";
/** The recorded clip itself, see lib/ownVoice.ts. */
export const OWN_VOICE_KEY = "bachatbol.ownVoice";

/** Which sessions agreed to a microphone purpose. */
const grantKey = (purpose: Purpose) => (purpose === "sarvam_own_voice" ? OWN_GRANT_KEY : VOICE_KEY);

export function forgetOwnVoice() {
  if (typeof window === "undefined") return;
  localStorage.removeItem(OWN_VOICE_KEY);
}

function loadVoice(key: string): string[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = localStorage.getItem(key) ?? "[]";
    const value = JSON.parse(raw) as unknown;
    const kept = Array.isArray(value)
      ? value.filter((item): item is string => typeof item === "string" && /^(private|demo):[^:]+$/.test(item))
      : [];
    const next = JSON.stringify(kept);
    if (raw !== next) localStorage.setItem(key, next);
    return kept;
  } catch {
    localStorage.removeItem(key);
    return [];
  }
}

export function voiceGrantedFor(sessionId: string | null, purpose: Purpose = "sarvam_voice"): boolean {
  return Boolean(sessionId) && loadVoice(grantKey(purpose)).includes(sessionId as string);
}

export function rememberVoiceGrant(sessionId: string | null, purpose: Purpose = "sarvam_voice") {
  if (typeof window === "undefined" || !sessionId) return;
  const key = grantKey(purpose);
  localStorage.setItem(key, JSON.stringify([...new Set([...loadVoice(key), sessionId])]));
}

export function forgetVoiceGrant(sessionId: string | null, purpose: Purpose = "sarvam_voice") {
  if (typeof window === "undefined" || !sessionId) return;
  const key = grantKey(purpose);
  localStorage.setItem(key, JSON.stringify(loadVoice(key).filter((item) => item !== sessionId)));
}
