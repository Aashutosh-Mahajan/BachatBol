import type { AssistKey } from "./assist";
import type { CaptureStatus } from "./contracts";

export const MAX_FILE_BYTES = 10 * 1024 * 1024;
export type ScanKind = "image" | "statement";

/** What the person chose, or null when it is neither a photo nor a PDF. */
export function scanKind(file: { type: string; name: string }): ScanKind | null {
  if (file.type === "application/pdf" || /\.pdf$/i.test(file.name)) return "statement";
  if (file.type.startsWith("image/") || /\.(jpe?g|png|heic|heif|webp)$/i.test(file.name)) return "image";
  return null;
}

export function scanErrorKey(err: { status?: number; message?: string; offline?: boolean; retryAfter?: number | null; maxPages?: number | null }): AssistKey {
  if (err.offline) return "scanOffline";
  if (err.message === "SPEND_CAP_REACHED") return "scanDayLimit";
  // The reader being busy passes in seconds. The hourly limit does not.
  if (err.status === 429) return err.retryAfter != null && err.retryAfter <= 60 ? "scanBusy" : "scanTooMany";
  if (err.status === 413) return "scanTooLarge";
  if (err.status === 415) return "scanType";
  if (err.status === 422) return err.maxPages ? "scanPages" : "scanLocked";
  return "scanUnavailable";
}

/** How many payments wait in Review, or the message to show when there are none. */
export function scanOutcome(status: CaptureStatus): { found: number; message: AssistKey | null } {
  const found = status.results.filter((item) => item.draft).length;
  if (found) return { found, message: null };
  if (status.results.some((item) => item.outcome === "ignored")) return { found, message: "scanRepeat" };
  if (status.state === "failed" || status.results.some((item) => item.outcome === "failed")) return { found, message: "scanUnreadable" };
  return { found, message: "scanNothing" };
}
