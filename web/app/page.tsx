"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { LegalLinks } from "@/components/Legal";
import { RecoveryStartForm } from "@/components/RecoveryStartForm";
import { Shell, useLang } from "@/components/Shell";
import { SignIn } from "@/components/SignIn";
import { SHOW_INITIAL_RECOVERY_KEY } from "@/lib/recovery";
import { api } from "@/lib/api";
import { t } from "@/lib/copy";
import type { AccountSession } from "@/lib/account";
import type { DemoSession } from "@/lib/contracts";
import { openedWithEmail } from "@/lib/login";
import { nativeSetSession } from "@/lib/native";
import {
  clearPrivateAccount,
  getPrivateAccountId,
  getPrivateToken,
  hasPrivateAccount,
  restorePrivateSession,
  setDemoSession,
  setSession,
} from "@/lib/session";

export default function LandingPage() {
  return (
    <Shell>
      <Landing />
    </Shell>
  );
}

function Landing() {
  const lang = useLang();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expired, setExpired] = useState(false);
  const [saved, setSaved] = useState(false);
  const [replaceAsk, setReplaceAsk] = useState(false);
  const [startPanel, setStartPanel] = useState<"none" | "login" | "recovery">("none");

  useEffect(() => {
    const ended = sessionStorage.getItem("bachatbol.sessionExpired") === "1";
    if (ended) {
      sessionStorage.removeItem("bachatbol.sessionExpired");
      setExpired(true);
    }
    const hasSaved = hasPrivateAccount();
    setSaved(hasSaved);
    if (hasSaved && !ended) {
      restorePrivateSession();
      nativeSetSession(getPrivateToken(), false, getPrivateAccountId());
      router.replace("/home/");
    }
  }, [router]);

  async function tryDemo() {
    setBusy(true);
    setError(null);
    setExpired(false);
    try {
      const session = await api<DemoSession>("/demo/session", { method: "POST", lang });
      setDemoSession(session.token);
      nativeSetSession(session.token, true, null);
      router.push("/home/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  function openSaved() {
    if (!restorePrivateSession()) return;
    nativeSetSession(getPrivateToken(), false, getPrivateAccountId());
    router.push("/home/");
  }

  async function useOwnNumbers() {
    if (hasPrivateAccount() && !expired) {
      openSaved();
      return;
    }
    if (hasPrivateAccount() && expired && !replaceAsk) {
      setReplaceAsk(true);
      return;
    }
    setBusy(true);
    setError(null);
    setExpired(false);
    try {
      if (hasPrivateAccount()) clearPrivateAccount();
      const session = await api<AccountSession>("/account", {
        method: "POST",
        lang,
      });
      setSession(session.token, false, session.account_id);
      nativeSetSession(session.token, false, session.account_id);
      setSaved(false);
      setReplaceAsk(false);
      sessionStorage.setItem(SHOW_INITIAL_RECOVERY_KEY, "1");
      router.push("/setup/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  if (saved && !expired) {
    return <p className="muted">{t(lang, "loading")}</p>;
  }

  return (
    <div className="start">
      <div className="start-main">
      <section className="tile pale">
            <p className="tagline">{t(lang, "tagline")}</p>
            {saved ? (
              <button className="btn" type="button" onClick={openSaved} disabled={busy}>
                {t(lang, "openAccount")}
              </button>
            ) : (
              <button className="btn" type="button" onClick={tryDemo} disabled={busy}>
                {busy ? t(lang, "loading") : t(lang, "tryDemo")}
              </button>
            )}
            {saved ? (
              <button className="btn secondary" type="button" onClick={tryDemo} disabled={busy}>
                {t(lang, "tryDemo")}
              </button>
            ) : (
              <button className="btn secondary" type="button" onClick={useOwnNumbers} disabled={busy}>
                {t(lang, "useOwnNumbers")}
              </button>
            )}
            {saved && expired ? (
              <button className="btn secondary" type="button" onClick={() => void useOwnNumbers()} disabled={busy}>
                {replaceAsk ? t(lang, "replaceAccountConfirm") : t(lang, "useOwnNumbers")}
              </button>
            ) : null}
            <SignIn
              lang={lang}
              disabled={busy}
              replaces={saved && !openedWithEmail(getPrivateAccountId())}
              panel={startPanel}
              onPanel={setStartPanel}
              onSignedIn={() => router.push("/home/")}
            />
            <RecoveryStartForm
              lang={lang}
              disabled={busy}
              panel={startPanel}
              onPanel={setStartPanel}
              onRecovered={() => router.push("/setup/")}
            />
            {replaceAsk ? <p className="warn">{t(lang, "replaceAccount")}</p> : null}
            {expired ? <p className="warn">{t(lang, saved ? "sessionExpiredSaved" : "sessionExpired")}</p> : null}
            {error ? <p className="warn">{error}</p> : null}
      </section>
      <LegalLinks lang={lang} />
      </div>
      <div className="start-bars" aria-hidden="true">
        {[100, 98, 96, 68, 66, 65, 64, 62, 61, 60].map((height, index) => (
          <i key={height} className={index > 2 ? "striped" : ""} style={{ height: `${height}%` }} />
        ))}
      </div>
    </div>
  );
}
