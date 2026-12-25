export function disableAllApps(
  packages: string[],
  setEnabled: (packageName: string, enabled: boolean) => void,
) {
  for (const packageName of packages) setEnabled(packageName, false);
}

export function captureOffConfirmed(status: { enabledApps: string[] } | null): boolean {
  return status != null && status.enabledApps.length === 0;
}

const PENDING_KEY = "bachatbol.pendingConsentOff";

export function rememberPendingOff(purpose: string) {
  if (typeof window === "undefined") return;
  const current = pendingOff();
  if (!current.includes(purpose)) localStorage.setItem(PENDING_KEY, JSON.stringify([...current, purpose]));
}

export function pendingOff(): string[] {
  if (typeof window === "undefined") return [];
  try {
    const value = JSON.parse(localStorage.getItem(PENDING_KEY) ?? "[]") as unknown;
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
  } catch {
    return [];
  }
}

export function clearPendingOff(purpose: string) {
  if (typeof window === "undefined") return;
  localStorage.setItem(PENDING_KEY, JSON.stringify(pendingOff().filter((item) => item !== purpose)));
}
