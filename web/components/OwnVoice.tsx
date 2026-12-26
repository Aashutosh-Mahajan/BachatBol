"use client";

import { useEffect, useRef, useState } from "react";
import { VoiceControls } from "@/components/VoiceControls";
import { api, ApiError, apiForm } from "@/lib/api";
import { forgetGrant, forgetOwnVoice, forgetVoiceGrant } from "@/lib/consentGrants";
import type { ConsentRequest, SpeechResponse } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import type { GoalList } from "@/lib/insights";
import {
  decodeClip, encodeWav, fromBase64, loadOwnVoice, OWN_VOICE_MAX_MS, OWN_VOICE_RATE,
  ownVoiceErrorKey, ownVoiceKey, ownVoiceProblem, saveOwnVoice, toBase64,
} from "@/lib/ownVoice";
import { getAccountId, getDemoVoiceKey, getToken, isDemo } from "@/lib/session";
import { useVoiceClip, type Clip } from "@/lib/useVoiceClip";
import { voiceSessionId } from "@/lib/voiceSession";
import { beginWrite, finishWrite } from "@/lib/writeKey";

const PURPOSE = "sarvam_own_voice";
const sessionId = () => voiceSessionId(getToken(), getAccountId(), isDemo(), getDemoVoiceKey());

/** Hear a goal reminder in your own voice. The clip stays in this browser; the server writes the words. */
export function OwnVoice({ lang, goals }: { lang: Lang; goals: GoalList["items"] }) {
  const [clip, setClip] = useState<string | null>(null);
  const [mine, setMine] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [heard, setHeard] = useState<{ text: string; url: string | null } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const live = useRef(true);
  const text = (key: string) => t(lang, ownVoiceKey(key));
  const { phase, elapsed, error, start, stop, allowVoice, askAgain } = useVoiceClip({
    lang,
    text,
    send,
    purpose: PURPOSE,
    maxMs: OWN_VOICE_MAX_MS,
    onReset: (why) => {
      setHeard(null);
      setNote(null);
      if (why === "session") {
        setMine(false);
        setClip(loadOwnVoice(sessionId()));
      }
    },
  });

  useEffect(() => {
    live.current = true;
    setClip(loadOwnVoice(sessionId()));
    return () => {
      live.current = false;
    };
  }, []);

  async function send({ blob, allowed }: Clip): Promise<string | null> {
    const samples = await decodeClip(blob).catch(() => null);
    if (!allowed()) return null;
    if (!samples) return "voiceFailed";
    const problem = ownVoiceProblem(samples, OWN_VOICE_RATE);
    if (problem) return problem;
    const wav = toBase64(encodeWav(samples, OWN_VOICE_RATE));
    if (!saveOwnVoice(sessionId(), wav)) return "ownVoiceNoRoom";
    setClip(wav);
    return null;
  }

  async function speak(goalId: string) {
    if (!clip || busy) return;
    const token = getToken();
    const same = () => live.current && getToken() === token;
    setBusy(goalId);
    setHeard(null);
    setNote(null);
    const form = new FormData();
    form.append("language", lang);
    form.append("file", new Blob([fromBase64(clip)], { type: "audio/wav" }), "voice.wav");
    try {
      const key = beginWrite("own-voice", { goalId, at: Date.now() });
      const reply = await apiForm<SpeechResponse>(`/goals/${goalId}/own-voice`, { form, lang, idempotencyKey: key, token });
      finishWrite("own-voice");
      if (!same()) return;
      setHeard({ text: reply.text, url: reply.audio_url ?? null });
      if (reply.audio_error || !reply.audio_url) setNote(ownVoiceErrorKey(reply.audio_error));
      if (reply.audio_error === "CONSENT_REQUIRED") {
        setMine(false);
        askAgain();
      }
    } catch (err) {
      if (!same()) return;
      const gone = err instanceof ApiError && err.status === 404;
      setNote(!navigator.onLine ? "ownVoiceOffline" : gone ? "ownVoiceNoGoal" : "ownVoiceNoSound");
    } finally {
      if (live.current) setBusy(null);
    }
  }

  /** Deletes the clip here first, so nothing can be sent even if the server cannot be reached. */
  async function remove() {
    const token = getToken();
    forgetOwnVoice();
    forgetVoiceGrant(sessionId(), PURPOSE);
    forgetGrant(PURPOSE);
    setClip(null);
    setMine(false);
    setHeard(null);
    setNote("ownVoiceDeleted");
    const body: ConsentRequest = { purpose: PURPOSE, granted: false, policy_version: "1", language: lang };
    const key = beginWrite(`consents:${PURPOSE}`, body);
    try {
      await api("/consents", { method: "POST", body, lang, idempotent: true, idempotencyKey: key, token });
      finishWrite(`consents:${PURPOSE}`);
    } catch {
      // The clip is gone, and the next recording asks again.
    }
  }

  return (
    <section className="tile pale voice-panel">
      <h2>{t(lang, "ownVoiceTitle")}</h2>
      <p className="muted">{t(lang, clip ? "ownVoiceReady" : "ownVoiceHint")}</p>
      {phase === "consent" ? (
        <div className="ask-consent">
          <p>{t(lang, "ownVoiceConsent")}</p>
          <label className="check">
            <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />
            <span>{t(lang, "ownVoiceMine")}</span>
          </label>
          <button className="btn" type="button" disabled={!mine} onClick={() => void allowVoice()}>
            {t(lang, "ownVoiceAllow")}
          </button>
        </div>
      ) : clip ? (
        <div className="card-actions">
          {goals.map((goal) => (
            <button key={goal.id} className="btn secondary" type="button" disabled={busy !== null} onClick={() => void speak(goal.id)}>
              {busy === goal.id ? t(lang, "ownVoiceSending") : t(lang, "ownVoiceHear").replace("{goal}", () => goal.name)}
            </button>
          ))}
          <button className="btn secondary" type="button" onClick={() => void remove()}>
            {t(lang, "ownVoiceDelete")}
          </button>
        </div>
      ) : (
        <>
          <p className="say">{t(lang, "ownVoiceSentence")}</p>
          <VoiceControls
            lang={lang}
            phase={phase}
            elapsed={elapsed}
            maxMs={OWN_VOICE_MAX_MS}
            consent=""
            sending={t(lang, "ownVoiceSaving")}
            onAllow={allowVoice}
            onStart={start}
            onStop={stop}
          />
        </>
      )}
      <div aria-live="polite">
        {heard ? <p className="say">{heard.text}</p> : null}
        {note ? <p>{t(lang, note)}</p> : null}
        {error ? <p className="warn">{error}</p> : null}
      </div>
      {heard?.url ? <audio controls autoPlay src={heard.url} /> : null}
    </section>
  );
}
