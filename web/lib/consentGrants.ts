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
}
