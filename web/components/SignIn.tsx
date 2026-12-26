"use client";

import { useState, type FormEvent } from "react";
import type { AccountSession } from "@/lib/account";
import { api } from "@/lib/api";
import { t, type Lang } from "@/lib/copy";
import { loginError, lt, rememberLogin } from "@/lib/login";
import { nativeSetSession } from "@/lib/native";
import { setSession } from "@/lib/session";

export function SignIn({
  lang,
  disabled,
  replaces,
  panel,
  onPanel,
  onSignedIn,
}: {
  lang: Lang;
  disabled?: boolean;
  /** Another account is saved here and signing in would take its place. */
  replaces?: boolean;
  panel: "none" | "login" | "recovery";
  onPanel: (panel: "none" | "login" | "recovery") => void;
  onSignedIn: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setBusy(true);
    setError(null);
    try {
      const session = await api<AccountSession>("/account/login", {
        method: "POST",
        lang,
        token: null,
        body: { email: String(data.get("email")).trim(), password: String(data.get("password")) },
      });
      form.reset();
      setSession(session.token, false, session.account_id);
      nativeSetSession(session.token, false, session.account_id);
      rememberLogin(session.account_id);
      onSignedIn();
    } catch (err) {
      setError(lt(lang, loginError((err as { status?: number }).status)));
    } finally {
      setBusy(false);
    }
  }

  if (panel === "recovery") return null;
  if (panel !== "login") {
    return (
      <button className="btn secondary" type="button" disabled={disabled} onClick={() => onPanel("login")}>
        {lt(lang, "toggle")}
      </button>
    );
  }
  return (
    <form className="login" onSubmit={(event) => void submit(event)}>
      <strong>{lt(lang, "title")}</strong>
      {replaces ? <p className="warn">{t(lang, "replaceAccount")}</p> : null}
      <label>
        {lt(lang, "email")}
        <input name="email" type="email" autoComplete="username" autoCapitalize="none" required />
      </label>
      <label>
        {lt(lang, "password")}
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      {error ? <p className="warn" role="alert">{error}</p> : null}
      <button className="btn" type="submit" disabled={busy || disabled}>
        {busy ? t(lang, "loading") : lt(lang, "submit")}
      </button>
      <button className="btn secondary" type="button" disabled={busy} onClick={() => { setError(null); onPanel("none"); }}>
        {lt(lang, "cancel")}
      </button>
    </form>
  );
}
