"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import type { AccountSession } from "@/lib/account";
import type { Lang } from "@/lib/copy";
import { nativeSetSession } from "@/lib/native";
import {
  NEED_FRESH_RECOVERY_KEY,
  isValidRecoveryCodeFormat,
  normalizeRecoveryCode,
  rt,
} from "@/lib/recovery";
import { setSession } from "@/lib/session";

export function RecoveryStartForm({
  lang,
  disabled,
  panel,
  onPanel,
  onRecovered,
}: {
  lang: Lang;
  disabled?: boolean;
  panel: "none" | "login" | "recovery";
  onPanel: (panel: "none" | "login" | "recovery") => void;
  onRecovered: () => void;
}) {
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const cleaned = normalizeRecoveryCode(value);
    if (!isValidRecoveryCodeFormat(cleaned)) {
      setError(rt(lang, "startInvalid"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const session = await api<AccountSession>("/account/recover", {
        method: "POST",
        body: { recovery_code: cleaned },
        lang,
        token: null,
      });
      // Wipe code immediately after use; never store or log it.
      setValue("");
      setSession(session.token, false, session.account_id);
      nativeSetSession(session.token, false, session.account_id);
      sessionStorage.setItem(NEED_FRESH_RECOVERY_KEY, "1");
      onRecovered();
    } catch {
      setError(rt(lang, "startFailed"));
    } finally {
      setBusy(false);
    }
  }

  if (panel === "login") return null;
  if (panel !== "recovery") {
    return (
      <button
        className="btn secondary"
        type="button"
        disabled={disabled}
        onClick={() => {
          setError(null);
          onPanel("recovery");
        }}
      >
        {rt(lang, "startToggle")}
      </button>
    );
  }

  return (
    <form onSubmit={(e) => void submit(e)} style={{ marginTop: 12 }}>
      <strong>{rt(lang, "startTitle")}</strong>
      <p>{rt(lang, "startHint")}</p>
      <input
        type="password"
        inputMode="text"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        aria-label={rt(lang, "startPlaceholder")}
        placeholder={rt(lang, "startPlaceholder")}
        value={value}
        onChange={(e) => setValue(e.target.value)}
        style={{
          width: "100%",
          boxSizing: "border-box",
          padding: "12px",
          marginTop: 8,
          marginBottom: 8,
          borderRadius: 6,
          border: "1px solid currentColor",
          fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
          fontSize: 14,
        }}
      />
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <button className="btn" type="submit" disabled={busy}>
          {rt(lang, "startSubmit")}
        </button>
        <button
          className="btn secondary"
          type="button"
          disabled={busy}
          onClick={() => {
            setValue("");
            setError(null);
            onPanel("none");
          }}
        >
          {rt(lang, "startCancel")}
        </button>
      </div>
      {error ? <p className="warn">{error}</p> : null}
    </form>
  );
}
