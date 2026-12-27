import type { AssistKey } from "./assist";

export interface CallLine {
  who: "you" | "coach";
  text: string;
}

/** Adds one transcript line. The kit can send the same sentence twice. */
export function addLine(lines: CallLine[], role: string, content: string): CallLine[] {
  const text = content.trim();
  const who: CallLine["who"] = role === "user" ? "you" : "coach";
  const last = lines[lines.length - 1];
  if (!text || (last?.who === who && last.text === text)) return lines;
  return [...lines, { who, text }].slice(-40);
}

/** Which words explain why a call did not start. */
export function callProblem(err: unknown): AssistKey {
  const { name, status } = (err ?? {}) as { name?: string; status?: number };
  if (name === "NotAllowedError" || name === "PermissionDeniedError") return "askVoiceBlocked";
  if (name === "NotFoundError" || name === "DevicesNotFoundError") return "askVoiceNoMic";
  return status === 429 ? "callLimit" : "callFailed";
}

const PRIVATE = /^(\[SDK\]|Raw message:)/;

/** Sarvam's kit prints the call's private address and unknown messages. Keep both out of the console. */
export function quietKit(target: Pick<Console, "log" | "warn" | "error"> = console): () => void {
  const names = ["log", "warn", "error"] as const;
  const before = names.map((name) => target[name]);
  names.forEach((name, i) => {
    target[name] = (...args: unknown[]) => {
      if (typeof args[0] !== "string" || !PRIVATE.test(args[0])) before[i].apply(target, args);
    };
  });
  return () => names.forEach((name, i) => (target[name] = before[i]));
}
