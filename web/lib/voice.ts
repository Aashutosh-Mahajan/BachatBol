// The server refuses clips over 30 s, and MP4 recorders add a little padding. Stop one second early.
export const MAX_VOICE_MS = 29_000;

const MIME_CANDIDATES = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/aac"];

export function pickRecorderMime(isTypeSupported: (type: string) => boolean): string | null {
  return MIME_CANDIDATES.find((type) => isTypeSupported(type)) ?? null;
}

export function clampDurationMs(ms: number): number {
  if (!Number.isFinite(ms) || ms < 0) return 0;
  return Math.min(Math.round(ms), MAX_VOICE_MS);
}

export function voiceErrorKey(err: {
  name?: string;
  status?: number;
  code?: string;
  offline?: boolean;
  silence?: boolean;
}): string {
  if (err.offline) return "voiceOffline";
  if (err.silence) return "voiceSilence";
  if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") return "voiceBlocked";
  if (err.name === "NotFoundError" || err.name === "DevicesNotFoundError") return "voiceNoMic";
  if (err.status === 403 || err.code === "CONSENT_REQUIRED") return "voiceNeedConsent";
  if (err.code === "SPEND_CAP_REACHED") return "voiceDayLimit";
  if (err.status === 429) return "voiceTooMany";
  if (err.status === 503 || err.status === 404) return "voiceUnavailable";
  return "voiceUnavailable";
}

export function formatTimer(ms: number): string {
  const total = Math.floor(clampDurationMs(ms) / 1000);
  const seconds = String(total % 60).padStart(2, "0");
  return `0:${seconds}`;
}
