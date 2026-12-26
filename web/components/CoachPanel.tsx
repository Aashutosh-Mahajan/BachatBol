"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { api, apiStream } from "@/lib/api";
import { assist, type AssistKey } from "@/lib/assist";
import { engineName, finishedSteps, readEvents, type AgentAnswer } from "@/lib/coach";
import { rememberGrant } from "@/lib/consentGrants";
import type { AgentStep, ConsentRequest, SpeechResponse } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import { getToken } from "@/lib/session";
import { beginWrite, finishWrite } from "@/lib/writeKey";

/** A typed question to the coach. Code states every amount; Sarvam's part is shown apart and has no numbers. */
export function CoachPanel({ lang }: { lang: Lang }) {
  const [question, setQuestion] = useState("");
  const [steps, setSteps] = useState<AgentStep[]>([]);
  const [answer, setAnswer] = useState<AgentAnswer | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [speechNote, setSpeechNote] = useState<string | null>(null);
  const running = useRef<AbortController | null>(null);
  /** The answer on screen now. A reply that arrives for an older one is dropped. */
  const latest = useRef<AgentAnswer | null>(null);

  function reset() {
    running.current?.abort();
    running.current = null;
    setSteps([]);
    latest.current = null;
    setAnswer(null);
    setBusy(false);
    setError(null);
    setSpeechNote(null);
  }

  useEffect(() => {
    const forget = () => {
      reset();
      setQuestion("");
    };
    window.addEventListener("bachatbol:session", forget);
    return () => {
      running.current?.abort();
      latest.current = null;
      window.removeEventListener("bachatbol:session", forget);
    };
  }, []);

  useEffect(reset, [lang]);

  const say = (key: AssistKey) => assist(lang, key);

  async function ask(event?: FormEvent) {
    event?.preventDefault();
    const text = question.trim();
    reset();
    if (!text) return setError(say("coachEmpty"));
    const mine = new AbortController();
    running.current = mine;
    setBusy(true);
    let last: AgentAnswer | null = null;
    let waiting = "";
    try {
      await apiStream(
        "/agents/ask",
        { body: { question: text, language: lang }, lang, idempotencyKey: crypto.randomUUID(), signal: mine.signal },
        (part) => {
          waiting = readEvents(waiting + part, (item) => {
            if (item.type === "answer") last = item;
            else if (running.current === mine) setSteps((prev) => [...prev, item]);
          });
        },
      );
      if (running.current !== mine) return;
      latest.current = last;
      setAnswer(last);
      if (!last) setError(say("coachFailed"));
    } catch {
      if (running.current === mine) setError(navigator.onLine ? say("coachFailed") : say("scanOffline"));
    } finally {
      if (running.current === mine) setBusy(false);
    }
  }

  async function allow() {
    if (busy) return;
    const token = getToken();
    const shown = answer;
    setBusy(true);
    const body: ConsentRequest = { purpose: "sarvam_text", granted: true, policy_version: "1", language: lang };
    try {
      await api("/consents", { method: "POST", body, lang, idempotent: true, idempotencyKey: beginWrite("consents", body), token });
      finishWrite("consents");
      if (token !== getToken()) return;
      rememberGrant("sarvam_text");
      if (shown !== latest.current) return;
      await ask();
    } catch {
      if (token !== getToken() || shown !== latest.current) return;
      setBusy(false);
      setError(say("coachFailed"));
    }
  }

  async function speak() {
    if (!answer) return;
    const token = getToken();
    const same = () => token === getToken() && latest.current === answer;
    const scope = `speech:${answer.answer_id}`;
    try {
      const speech = await api<SpeechResponse>(`/agents/answers/${answer.answer_id}/speech`, {
        method: "POST",
        lang,
        idempotent: true,
        idempotencyKey: beginWrite(scope, { id: answer.answer_id }),
      });
      finishWrite(scope);
      if (!same()) return;
      if (speech.audio_url) await new Audio(speech.audio_url).play();
      else setSpeechNote(t(lang, speech.audio_error === "CONSENT_REQUIRED" ? "consentSpeech" : "voiceDown"));
    } catch {
      if (same()) setSpeechNote(t(lang, "voiceDown"));
    }
  }

  const done = finishedSteps(steps);
  const needsConsent = answer?.reduced_reason === "CONSENT_REQUIRED";

  return (
    <section className="tile coach-panel" data-coach-panel="1">
      <form onSubmit={(event) => void ask(event)}>
        <h2>{say("coachTitle")}</h2>
        <p className="muted">{say("coachHint")}</p>
        <label htmlFor="question">{say("coachLabel")}</label>
        <input id="question" maxLength={500} autoComplete="off" value={question} onChange={(e) => setQuestion(e.target.value)} />
        <p className="muted">{say("coachWarn")}</p>
        <button className="btn" type="submit" disabled={busy}>
          {say(busy ? "coachWorking" : "coachAsk")}
        </button>
      </form>
      <div aria-live="polite">
        {error ? <p className="warn">{error}</p> : null}
        {answer ? (
          <div className="why">
            {answer.affordability ? <strong className="amt">{t(lang, `verdict_${answer.affordability.verdict}`)}</strong> : null}
            <p>{answer.reply_text}</p>
            {answer.coach_text ? (
              <>
                <p>{answer.coach_text}</p>
                <p className="muted">{say("coachNote")}</p>
              </>
            ) : null}
            {needsConsent ? (
              <div className="ask-consent">
                <p className="muted">{say("coachConsent")}</p>
                <button className="btn secondary" type="button" disabled={busy} onClick={() => void allow()}>
                  {say("coachAllow")}
                </button>
              </div>
            ) : (
              <button className="speak" type="button" onClick={() => void speak()}>
                {t(lang, "speak")}
              </button>
            )}
            {answer.reduced_reason && !needsConsent ? <p className="muted">{say("coachReduced")}</p> : null}
            {speechNote ? <p className="muted">{speechNote}</p> : null}
          </div>
        ) : null}
      </div>
      {done.length ? (
        <details>
          <summary>{say("coachSteps")}</summary>
          <ol>
            {done.map((step) => (
              <li key={step.seq}>
                {step.did_text} <span className="muted">({engineName(step.engine)})</span>
              </li>
            ))}
          </ol>
        </details>
      ) : null}
    </section>
  );
}
