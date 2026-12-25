export function disableAllApps(
  packages: string[],
  setEnabled: (packageName: string, enabled: boolean) => void,
) {
  for (const packageName of packages) setEnabled(packageName, false);
}

export function captureOffConfirmed(status: { enabledApps?: unknown } | null): boolean {
  return Boolean(
    status &&
      Array.isArray(status.enabledApps) &&
      status.enabledApps.every((item) => typeof item === "string") &&
      status.enabledApps.length === 0,
  );
}

export function pendingRetryAllowed(input: {
  demo: boolean;
  accountId: string | null;
  pendingAccountId: string | null;
}): boolean {
  return Boolean(!input.demo && input.accountId && input.pendingAccountId && input.accountId === input.pendingAccountId);
}

const PENDING_KEY = "bachatbol.pendingConsentOff";

type PendingOff = { accountId: string; purposes: string[] };

function readPending(): PendingOff | null {
  if (typeof window === "undefined") return null;
  try {
    const value = JSON.parse(localStorage.getItem(PENDING_KEY) ?? "null") as unknown;
    if (!value || typeof value !== "object") return null;
    const record = value as { accountId?: unknown; purposes?: unknown };
    if (typeof record.accountId !== "string" || !Array.isArray(record.purposes)) return null;
    return {
      accountId: record.accountId,
      purposes: record.purposes.filter((item): item is string => typeof item === "string"),
    };
  } catch {
    return null;
  }
}

export function rememberPendingOff(purpose: string, accountId: string | null) {
  if (typeof window === "undefined" || !accountId) return;
  const current = readPending();
  const purposes = current?.accountId === accountId ? current.purposes : [];
  if (!purposes.includes(purpose)) purposes.push(purpose);
  localStorage.setItem(PENDING_KEY, JSON.stringify({ accountId, purposes }));
}

export function pendingOff(accountId: string | null): string[] {
  const current = readPending();
  if (!current || !accountId || current.accountId !== accountId) return [];
  return current.purposes;
}

export function pendingAccountId(): string | null {
  return readPending()?.accountId ?? null;
}

export function clearPendingOff(purpose: string, accountId: string | null) {
  if (typeof window === "undefined") return;
  const current = readPending();
  if (!current || !accountId || current.accountId !== accountId) return;
  const purposes = current.purposes.filter((item) => item !== purpose);
  if (purposes.length === 0) localStorage.removeItem(PENDING_KEY);
  else localStorage.setItem(PENDING_KEY, JSON.stringify({ accountId, purposes }));
}
