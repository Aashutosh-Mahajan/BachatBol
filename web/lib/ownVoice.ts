import { OWN_VOICE_KEY } from "./consentGrants.ts";

// Sarvam takes at most 15 s. Stop there, and cut the little extra a recorder adds.
export const OWN_VOICE_MAX_MS = 15_000;
export const OWN_VOICE_MIN_S = 8;
const MAX_S = 14.9;
export const OWN_VOICE_RATE = 24_000;

/** The person's own voice clip. It is kept in this browser only, and only for the account that recorded it. */
export function saveOwnVoice(session: string | null, wav: string): boolean {
  if (typeof window === "undefined" || !session) return false;
  try {
    localStorage.setItem(OWN_VOICE_KEY, JSON.stringify({ session, wav }));
    return true;
  } catch {
    return false; // No room left in this browser.
  }
}

export function loadOwnVoice(session: string | null): string | null {
  if (typeof window === "undefined" || !session) return null;
  try {
    const kept = JSON.parse(localStorage.getItem(OWN_VOICE_KEY) ?? "null") as { session?: unknown; wav?: unknown } | null;
    return kept?.session === session && typeof kept.wav === "string" ? kept.wav : null;
  } catch {
    return null;
  }
}

/** Says why a clip cannot be used, or null when it is fine. Values are -1 to 1. */
export function ownVoiceProblem(samples: Float32Array, rate: number): "ownVoiceShort" | "ownVoiceSilence" | null {
  if (samples.length / rate < OWN_VOICE_MIN_S) return "ownVoiceShort";
  let sum = 0;
  for (const value of samples) sum += value * value;
  return Math.sqrt(sum / samples.length) < 0.005 ? "ownVoiceSilence" : null;
}

/** 16-bit mono WAV, cut to under 15 seconds. */
export function encodeWav(samples: Float32Array, rate: number): Uint8Array<ArrayBuffer> {
  const count = Math.min(samples.length, Math.floor(MAX_S * rate));
  const bytes = new Uint8Array(44 + count * 2);
  const view = new DataView(bytes.buffer);
  const word = (at: number, text: string) => [...text].forEach((c, i) => view.setUint8(at + i, c.charCodeAt(0)));
  word(0, "RIFF");
  view.setUint32(4, 36 + count * 2, true);
  word(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  word(36, "data");
  view.setUint32(40, count * 2, true);
  for (let i = 0; i < count; i++) {
    view.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, samples[i])) * 32767), true);
  }
  return bytes;
}

export function toBase64(bytes: Uint8Array): string {
  let text = "";
  for (let i = 0; i < bytes.length; i += 8192) text += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return btoa(text);
}

export function fromBase64(text: string): Uint8Array<ArrayBuffer> {
  return Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
}

/** Decodes what the browser recorded and resamples it to one channel. */
export async function decodeClip(blob: Blob): Promise<Float32Array> {
  // An offline context decodes straight to its own rate, and needs no tap from the person.
  const context = new OfflineAudioContext(1, 1, OWN_VOICE_RATE);
  const sound = await context.decodeAudioData(await blob.arrayBuffer());
  const mix = new Float32Array(sound.length);
  for (let channel = 0; channel < sound.numberOfChannels; channel++) {
    sound.getChannelData(channel).forEach((value, i) => (mix[i] += value / sound.numberOfChannels));
  }
  return mix;
}

/** The recorder's own words for this feature. Every `voice…` message has an `ownVoice…` twin. */
export function ownVoiceKey(key: string): string {
  return key.startsWith("voice") ? `ownV${key.slice(1)}` : key;
}

/** The message for a reminder that came back without sound. */
export function ownVoiceErrorKey(code: string | null | undefined): string {
  if (code === "SPEND_CAP_REACHED") return "ownVoiceDayLimit";
  if (code === "RATE_LIMITED") return "ownVoiceTooMany";
  if (code === "CONSENT_REQUIRED") return "ownVoiceNeedConsent";
  return "ownVoiceNoSound";
}
