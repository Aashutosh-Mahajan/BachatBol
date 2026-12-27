"use client";

import { useState } from "react";
import { TileState } from "@/components/Tiles";
import { api, usingMock } from "@/lib/api";
import type { SpeechResponse } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import { loadRecap } from "@/lib/insights";
import { getToken } from "@/lib/session";
import { useInsight } from "@/lib/useInsight";
import { beginWrite, finishWrite } from "@/lib/writeKey";

/** The last seven days, to read or to hear. The spoken words are the ones on screen. */
export function RecapTile({ lang, version }: { lang: Lang; version: number }) {
  const state = useInsight(() => loadRecap(lang), `${lang}:${version}`);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const data = state.row?.data;

  async function speak() {
    const token = getToken();
    setBusy(true);
    setNote(null);
    try {
      const body = { lang, lines: data?.lines };
      const speech = await api<SpeechResponse>(`/recap/speech?language=${lang}`, {
        method: "POST",
        lang,
        idempotent: true,
        idempotencyKey: beginWrite("recap:speech", body),
      });
      finishWrite("recap:speech");
      if (token !== getToken()) return;
      if (speech.audio_url) await new Audio(speech.audio_url).play();
      else setNote(t(lang, speech.audio_error === "CONSENT_REQUIRED" ? "consentSpeech" : "voiceDown"));
    } catch {
      if (token === getToken()) setNote(t(lang, "voiceDown"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="tile pale">
      <h2>{t(lang, "recapTitle")}</h2>
      {data ? (
        <>
          {data.lines.map((line) => (
            <p key={line}>{line}</p>
          ))}
          {usingMock() ? null : (
            <button className="speak" type="button" disabled={busy} onClick={() => void speak()}>
              {t(lang, busy ? "loading" : "speak")}
            </button>
          )}
          <div aria-live="polite">{note ? <p className="muted">{note}</p> : null}</div>
        </>
      ) : (
        <TileState state={state} lang={lang} />
      )}
    </section>
  );
}
