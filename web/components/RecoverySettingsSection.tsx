"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import type { Lang } from "@/lib/copy";
import { rt, type RecoveryCodeResponse } from "@/lib/recovery";
import { RecoveryCodeCard } from "./RecoveryCodeCard";

export function RecoverySettingsSection({ lang }: { lang: Lang }) {
  const [code, setCode] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState(false);

  async function generate() {
    setBusy(true);
    setError(null);
    setSavedMsg(false);
    try {
      const res = await api<RecoveryCodeResponse>("/account/recovery-code", {
        method: "POST",
        lang,
      });
      setCode(res.recovery_code);
    } catch {
      setError(rt(lang, "errorGeneric"));
    } finally {
      setBusy(false);
    }
  }

  if (code) {
    return (
      <RecoveryCodeCard
        lang={lang}
        initialCode={code}
        onSaved={() => {
          setCode(null);
          setSavedMsg(true);
        }}
      />
    );
  }

  return (
    <div className="tile">
      <strong>{rt(lang, "settingsTitle")}</strong>
      <p>{rt(lang, "settingsHint")}</p>
      <button
        className="btn secondary"
        type="button"
        disabled={busy}
        onClick={() => void generate()}
      >
        {busy ? rt(lang, "loading") : rt(lang, "settingsBtn")}
      </button>
      {savedMsg ? <p className="muted">{rt(lang, "settingsSaved")}</p> : null}
      {error ? <p className="warn">{error}</p> : null}
    </div>
  );
}
