import type { AffordabilityResponse, AgentStep } from "./contracts";
import type { Lang } from "./copy";

export interface AgentAnswer {
  type: "answer";
  answer_id: string;
  kind: "answer" | "clarify" | "refused";
  language: Lang;
  reply_text: string;
  coach_text: string | null;
  reduced_reason: "SARVAM_UNAVAILABLE" | "SPEND_CAP_REACHED" | "RATE_LIMITED" | "CONSENT_REQUIRED" | "TIMEOUT" | null;
  affordability: AffordabilityResponse | null;
  /** The question is paused until the person gives this. */
  waiting_for: "price" | null;
}

/** Splits a server event stream into its events. Returns the part of the text that is not complete yet. */
export function readEvents(text: string, onEvent: (event: AgentStep | AgentAnswer) => void): string {
  const frames = text.split("\n\n");
  const rest = frames.pop() ?? "";
  for (const frame of frames) {
    const data = frame
      .split("\n")
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trim())
      .join("\n");
    if (data) onEvent(JSON.parse(data) as AgentStep | AgentAnswer);
  }
  return rest;
}

/** Who did a step, as shown beside it. Product names stay the same in every language. */
export function engineName(engine: AgentStep["engine"]): string {
  if (engine === "code") return "BachatBol";
  if (engine === "sarvam-105b") return "Sarvam 105B";
  if (engine === "sarvam-prism") return "Sarvam Prism";
  if (engine === "mayura:v1" || engine === "sarvam-translate:v1") return "Sarvam Translate";
  return "Token Factory";
}

/** The steps that ended well, in order, for "How it got there". */
export function finishedSteps(steps: AgentStep[]): AgentStep[] {
  return steps.filter((step) => step.status === "done");
}
