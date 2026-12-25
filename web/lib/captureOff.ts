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
  pendingPurposes: string[];
}): boolean {
  return Boolean(!input.demo && input.accountId && input.pendingPurposes.length > 0);
}

export function consentPostAllowed(input: {
  demo: boolean;
  capturedAccountId: string | null;
  activeAccountId: string | null;
}): boolean {
  return Boolean(
    !input.demo && input.capturedAccountId && input.activeAccountId && input.activeAccountId === input.capturedAccountId,
  );
}

const PENDING_KEY = "bachatbol.pendingConsentOff";

type PendingMap = Record<string, string[]>;

function asPurposes(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : [];
}

function readPendingMap(): PendingMap {
  if (typeof window === "undefined") return {};
  try {
    const value = JSON.parse(localStorage.getItem(PENDING_KEY) ?? "null") as unknown;
    if (!value || typeof value !== "object" || Array.isArray(value)) return {};
    const record = value as { accountId?: unknown; purposes?: unknown } & Record<string, unknown>;
    if (typeof record.accountId === "string" && Array.isArray(record.purposes)) {
      return { [record.accountId]: asPurposes(record.purposes) };
    }
    const map: PendingMap = {};
    for (const [accountId, purposes] of Object.entries(record)) {
      const list = asPurposes(purposes);
      if (list.length > 0) map[accountId] = list;
    }
    return map;
  } catch {
    return {};
  }
}

function writePendingMap(map: PendingMap) {
  const next: PendingMap = {};
  for (const [accountId, purposes] of Object.entries(map)) {
    if (purposes.length > 0) next[accountId] = purposes;
  }
  if (Object.keys(next).length === 0) localStorage.removeItem(PENDING_KEY);
  else localStorage.setItem(PENDING_KEY, JSON.stringify(next));
}

export function rememberPendingOff(purpose: string, accountId: string | null) {
  if (typeof window === "undefined" || !accountId) return;
  const map = readPendingMap();
  const purposes = map[accountId] ? [...map[accountId]] : [];
  if (!purposes.includes(purpose)) purposes.push(purpose);
  map[accountId] = purposes;
  writePendingMap(map);
}

export function pendingOff(accountId: string | null): string[] {
  if (!accountId) return [];
  return readPendingMap()[accountId] ?? [];
}

export function clearPendingOff(purpose: string, accountId: string | null) {
  if (typeof window === "undefined" || !accountId) return;
  const map = readPendingMap();
  if (!map[accountId]) return;
  map[accountId] = map[accountId].filter((item) => item !== purpose);
  writePendingMap(map);
}
