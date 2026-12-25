type PendingWrite = {
  fingerprint: string;
  key: string;
};

function uuid(): string {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return "00000000-0000-4000-8000-" + Date.now().toString(16).padStart(12, "0");
}

const pending = new Map<string, PendingWrite>();

export function writeFingerprint(value: unknown): string {
  return JSON.stringify(value ?? null);
}

/** One key per write. Same fingerprint reuses it until finishWrite. */
export function beginWrite(scope: string, sameAs: unknown): string {
  const fingerprint = writeFingerprint(sameAs);
  const current = pending.get(scope);
  if (current && current.fingerprint === fingerprint) return current.key;
  const key = uuid();
  pending.set(scope, { fingerprint, key });
  return key;
}

export function finishWrite(scope: string): void {
  pending.delete(scope);
}

export function peekWrite(scope: string): PendingWrite | undefined {
  return pending.get(scope);
}
