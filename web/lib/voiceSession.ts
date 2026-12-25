import type { CaptureStatus, Draft } from "./contracts";

export function voiceSessionId(
  token: string | null,
  accountId: string | null,
  demo: boolean,
  demoKey: string | null = null,
): string | null {
  if (!token) return null;
  if (demo) return demoKey ? `demo:${demoKey}` : null;
  return accountId ? `private:${accountId}` : null;
}

export function voiceMicAllowed(input: { granted: boolean; pendingOff: boolean }): boolean {
  return input.granted && !input.pendingOff;
}

export function voiceAllowResult(input: { serverOk: boolean; pendingOff: boolean }): {
  clearPending: boolean;
  micAllowed: boolean;
} {
  if (!input.serverOk) return { clearPending: false, micAllowed: !input.pendingOff };
  return { clearPending: input.pendingOff, micAllowed: true };
}

export function voiceSendAllowed(input: {
  originToken: string | null;
  currentToken: string | null;
  cancelled: boolean;
  live: boolean;
  seq: number;
  currentSeq: number;
}): boolean {
  if (!input.live || input.cancelled) return false;
  if (input.seq !== input.currentSeq) return false;
  if (!input.originToken || input.originToken !== input.currentToken) return false;
  return true;
}

export function captureVoiceOutcome(status: CaptureStatus): "drafts" | "silence" | "processing" | "failed" {
  if (status.state === "processing") return "processing";
  if (status.state === "failed") return "failed";
  const drafts = status.results.map((item) => item.draft).filter((item): item is Draft => Boolean(item));
  return drafts.length === 0 ? "silence" : "drafts";
}

export function stopMediaTracks(stream: { getTracks: () => Array<{ stop: () => void; readyState?: string }> } | null) {
  stream?.getTracks().forEach((track) => track.stop());
}
