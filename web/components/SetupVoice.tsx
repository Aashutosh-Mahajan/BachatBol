"use client";

import { useState } from "react";
import { BillForm } from "@/app/bills/screen";
import { GoalForm } from "@/app/goals/screen";
import { VoiceControls } from "@/components/VoiceControls";
import { ApiError, apiForm } from "@/lib/api";
import { t, type Lang } from "@/lib/copy";
import { heardIncome, heardNothing, setupVoiceKey, type SpokenBill, type SpokenGoal, type SpokenSetup } from "@/lib/spokenSetup";
import { useVoiceClip, type Clip } from "@/lib/useVoiceClip";
import { beginWrite, finishWrite } from "@/lib/writeKey";

type Suggested<T> = { id: string; value: T };

const withId = <T,>(value: T): Suggested<T> => ({ id: crypto.randomUUID(), value });

/** Speak income, bills and goals. This only fills in forms: each one is saved with its own button. */
export function SetupVoice({
  lang,
  onIncome,
  onSaved,
}: {
  lang: Lang;
  onIncome: (income: SpokenSetup["income"]) => void;
  onSaved: () => void;
}) {
  const [bills, setBills] = useState<Suggested<SpokenBill>[]>([]);
  const [goals, setGoals] = useState<Suggested<SpokenGoal>[]>([]);
  const [filledIncome, setFilledIncome] = useState(false);
  const text = (key: string) => t(lang, setupVoiceKey(key));
  const { phase, elapsed, error, start, stop, allowVoice } = useVoiceClip({
    lang,
    text,
    send,
    onReset: (why) => {
      setFilledIncome(false);
      // A second recording adds to forms that are not saved yet.
      if (why === "start") return;
      setBills([]);
      setGoals([]);
      onIncome(null);
    },
  });

  async function send({ blob, fileType, duration, token, allowed }: Clip): Promise<string | null> {
    const form = new FormData();
    form.append("file", blob, `setup.${fileType}`);
    const key = beginWrite("setup/voice", { duration, size: blob.size, at: Date.now() });
    let heard: SpokenSetup;
    try {
      heard = await apiForm<SpokenSetup>("/setup/voice", { form, lang, idempotencyKey: key, token });
    } catch (err) {
      if (err instanceof ApiError && (err.status === 409 || err.status === 422)) return "voiceFailed";
      throw err;
    }
    if (!allowed()) return null;
    finishWrite("setup/voice");
    if (heardNothing(heard)) return "voiceNoAmount";
    if (heardIncome(heard)) onIncome(heard.income);
    setFilledIncome(heardIncome(heard));
    setBills((old) => [...old, ...heard.bills.map(withId)]);
    setGoals((old) => [...old, ...heard.goals.map(withId)]);
    return null;
  }

  const dropBill = (id: string) => setBills((old) => old.filter((item) => item.id !== id));
  const dropGoal = (id: string) => setGoals((old) => old.filter((item) => item.id !== id));

  return (
    <>
      <section className="tile pale voice-panel">
        <h2>{t(lang, "setupVoiceTitle")}</h2>
        <p className="muted">{t(lang, "setupVoiceHint")}</p>
        <VoiceControls
          lang={lang}
          phase={phase}
          elapsed={elapsed}
          consent={t(lang, "setupVoiceConsent")}
          sending={t(lang, "setupVoiceSending")}
          onAllow={allowVoice}
          onStart={start}
          onStop={stop}
        />
        <div aria-live="polite">
          {error ? <p className="warn">{error}</p> : null}
          {filledIncome ? <p>{t(lang, "setupVoiceIncome")}</p> : null}
          {bills.length + goals.length > 0 ? <p>{t(lang, "setupVoiceCheck")}</p> : null}
        </div>
      </section>
      {bills.map(({ id, value }) => (
        <BillForm
          key={id}
          lang={lang}
          spoken={value}
          onSaved={() => {
            dropBill(id);
            onSaved();
          }}
          onCancel={() => dropBill(id)}
        />
      ))}
      {goals.map(({ id, value }) => (
        <GoalForm
          key={id}
          lang={lang}
          spoken={value}
          onSaved={() => {
            dropGoal(id);
            onSaved();
          }}
          onCancel={() => dropGoal(id)}
        />
      ))}
    </>
  );
}
