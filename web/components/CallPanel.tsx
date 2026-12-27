"use client";

import { useEffect, useRef, useState } from "react";
import { api, joinApiUrl, usingMock } from "@/lib/api";
import { assist, type AssistKey } from "@/lib/assist";
import { addLine, callProblem, quietKit, type CallLine } from "@/lib/call";
import { clearPendingOff } from "@/lib/captureOff";
import { rememberGrant, rememberVoiceGrant } from "@/lib/consentGrants";
import type { CallFacts, CallStart, CallTicket, ConsentRequest } from "@/lib/contracts";
import type { Lang } from "@/lib/copy";
import { formatPaise } from "@/lib/format";
import { getAccountId, getDemoVoiceKey, getToken, isDemo } from "@/lib/session";
import { voiceSessionId } from "@/lib/voiceSession";
import { beginWrite, finishWrite } from "@/lib/writeKey";

type Phase = "idle" | "connecting" | "on" | "ended";
type Line = { mute: () => void; unmute: () => void; stop: () => Promise<void> };

const CONNECT_MS = 20_000;

/** A spoken call with the coach. The voice goes straight to Sarvam; the amounts come from our server. */
export function CallPanel({ lang }: { lang: Lang }) {
  const [phase, setPhase] = useState<Phase>("idle");
  const [allowed, setAllowed] = useState(false);
  const [muted, setMuted] = useState(false);
  const [lines, setLines] = useState<CallLine[]>([]);
  const [facts, setFacts] = useState<CallFacts["items"]>([]);
  const [error, setError] = useState<AssistKey | null>(null);
  /** Ends the call that is running now. */
  const hangUp = useRef<((problem?: AssistKey) => void) | null>(null);
  const line = useRef<Line | null>(null);
  const say = (key: AssistKey, vars?: Record<string, string | number>) => assist(lang, key, vars);

  useEffect(() => {
    const stop = () => hangUp.current?.();
    const forget = () => {
      stop();
      setPhase("idle");
      setAllowed(false);
      setLines([]);
      setFacts([]);
      setError(null);
    };
    window.addEventListener("bachatbol:session", forget);
    window.addEventListener("pagehide", stop);
    return () => {
      stop();
      window.removeEventListener("bachatbol:session", forget);
      window.removeEventListener("pagehide", stop);
    };
  }, []);

  async function allow(token: string | null) {
    const session = voiceSessionId(token, getAccountId(), isDemo(), getDemoVoiceKey());
    for (const purpose of ["sarvam_voice", "sarvam_text"] as const) {
      const body: ConsentRequest = { purpose, granted: true, policy_version: "1", language: lang };
      const idempotencyKey = beginWrite(`consents:${purpose}`, body);
      await api("/consents", { method: "POST", body, lang, idempotent: true, idempotencyKey, token });
      finishWrite(`consents:${purpose}`);
      rememberGrant(purpose);
      clearPendingOff(purpose, getAccountId());
    }
    rememberVoiceGrant(session);
    setAllowed(true);
  }

  async function call() {
    if (hangUp.current) return;
    const token = getToken();
    let over = false;
    let ticket: CallTicket | null = null;
    let timer = 0;
    let restore = () => {};
    const readFacts = async () => {
      if (!ticket) return;
      const now = await api<CallFacts>(`/calls/${ticket.call_id}`, { lang, token }).catch(() => null);
      if (now && token === getToken()) setFacts(now.items);
    };
    const finish = (problem?: AssistKey) => {
      if (over) return;
      over = true;
      window.clearTimeout(timer);
      hangUp.current = null;
      const open = line.current;
      line.current = null;
      void open?.stop().catch(() => {}).finally(restore);
      if (!open) restore();
      setPhase(problem ? "idle" : "ended");
      setMuted(false);
      setError(problem ?? null);
      if (ticket && token === getToken()) {
        void readFacts();
        void api(`/calls/${ticket.call_id}/end`, { method: "POST", lang, token }).catch(() => {});
      }
    };
    hangUp.current = finish;
    setError(null);
    setLines([]);
    setFacts([]);
    setPhase("connecting");
    try {
      if (usingMock()) throw new Error("no server");
      // Ask for the microphone first, so a blocked one never starts a paid call.
      const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
      mic.getTracks().forEach((track) => track.stop());
      if (over) return;
      if (!allowed) await allow(token);
      if (over) return;
      const kit = await import("@sarvam/voice-agents-sdk/browser");
      if (over) return;
      const body: CallStart = { language: lang };
      const made = await api<CallTicket>("/calls", { method: "POST", body, lang, idempotent: true, idempotencyKey: crypto.randomUUID(), token });
      ticket = made;
      if (over) {
        // Hung up while the ticket was on its way.
        void api(`/calls/${made.call_id}/end`, { method: "POST", lang, token }).catch(() => {});
        return;
      }
      restore = quietKit();
      const agent = new kit.ConversationAgent({
        apiKey: "", // the server adds the real key
        baseUrl: joinApiUrl(process.env.NEXT_PUBLIC_API_BASE ?? "", `/calls/${made.call_id}/`),
        customHeaders: { Authorization: `Bearer ${token}` },
        platform: "browser",
        audioInterface: new kit.BrowserAudioInterface(),
        config: {
          org_id: made.org_id,
          workspace_id: made.workspace_id,
          app_id: made.app_id,
          version: made.version,
          user_identifier_type: "custom",
          user_identifier: made.call_id,
          interaction_type: kit.InteractionType.CALL,
          input_sample_rate: 16000,
          output_sample_rate: 16000,
          initial_language_name: made.language_name as never,
          agent_variables: { call_pass: made.call_pass },
        },
        stateCallback: (state) => {
          if (over) return;
          if (state === kit.AgentState.LISTENING || state === kit.AgentState.SPEAKING) setPhase("on");
          if (state === kit.AgentState.ERROR) finish("callFailed");
        },
        transcriptCallback: async (message) => {
          if (over) return;
          setLines((now) => addLine(now, message.role, message.content));
          void readFacts();
        },
        telemetryCallback: (event) => {
          if (event.name === "ws_disconnected") finish();
        },
        endCallback: async () => finish(),
      });
      line.current = agent;
      timer = window.setTimeout(() => finish("callFailed"), CONNECT_MS);
      await agent.start();
      const connected = await agent.waitForConnect(CONNECT_MS / 1000);
      if (over) return;
      if (!connected) return finish("callFailed");
      window.clearTimeout(timer);
      timer = window.setTimeout(() => finish(), made.max_seconds * 1000);
    } catch (err) {
      finish(callProblem(err));
    }
  }

  function toggleMute() {
    if (muted) line.current?.unmute();
    else line.current?.mute();
    setMuted(!muted);
  }

  const live = phase === "connecting" || phase === "on";
  return (
    <section className="tile coach-panel call-panel" aria-labelledby="call-title">
      <h2 id="call-title">{say("callTitle")}</h2>
      <p className="muted">{say("callHint")}</p>
      <p className="muted">{say("callWarn")}</p>
      {!allowed && !live ? <p>{say("callConsent")}</p> : null}
      <div className="call-actions">
        {live ? (
          <>
            {phase === "on" ? (
              <button className="btn secondary" type="button" aria-pressed={muted} onClick={toggleMute}>
                {say(muted ? "callUnmute" : "callMute")}
              </button>
            ) : null}
            <button className="btn" type="button" onClick={() => hangUp.current?.()}>
              {say("callEnd")}
            </button>
          </>
        ) : (
          <button className="btn" type="button" onClick={() => void call()}>
            {say(allowed ? "callStart" : "callAllow")}
          </button>
        )}
      </div>
      <p role="status">{phase === "idle" ? "" : say(phase === "connecting" ? "callConnecting" : phase === "on" ? "callOn" : "callEnded")}</p>
      {error ? <p className="warn" role="alert">{say(error)}</p> : null}
      {facts.length ? (
        <div className="call-facts">
          <p className="muted">{say("callFacts")}</p>
          <ul>
            {facts.map((fact, i) => (
              <li key={i}>
                {fact.text}
                {fact.price_paise ? <span className="muted"> {say("callPrice", { n: formatPaise(fact.price_paise, lang) })}</span> : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {lines.length ? (
        <ul className="call-lines">
          {lines.map((item, i) => (
            <li key={i}>
              <strong>{say(item.who === "you" ? "callYou" : "callCoach")}:</strong> {item.text}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
