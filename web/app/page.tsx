"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Shell, useLang } from "@/components/Shell";
import { api } from "@/lib/api";
import { formatLongDate, formatWeekday } from "@/lib/calendar";
import { t } from "@/lib/copy";
import type { AccountSession } from "@/lib/account";
import type { DemoSession } from "@/lib/contracts";
import { nativeLogout, nativeSetSession } from "@/lib/native";
import { setSession } from "@/lib/session";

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

  useEffect(() => {
    if (sessionStorage.getItem("bachatbol.sessionExpired") === "1") {
      sessionStorage.removeItem("bachatbol.sessionExpired");
      setExpired(true);
    }
  }, []);

  async function tryDemo() {
    setBusy(true);
    setError(null);
    setExpired(false);
    try {
      nativeLogout();
      const session = await api<DemoSession>("/demo/session", { method: "POST", lang });
      setSession(session.token, session.is_demo);
      nativeSetSession(session.token, true, null);
      router.push("/home/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  async function useOwnNumbers() {
    setBusy(true);
    setError(null);
    setExpired(false);
    try {
      const session = await api<AccountSession>("/account", {
        method: "POST",
        lang,
      });
      setSession(session.token, false, session.account_id);
      nativeSetSession(session.token, false, session.account_id);
      router.push("/setup/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <div className="cal">
        <div className="under" />
        <div className="leaf">
          <div className="day">
            <span>{formatWeekday(lang)}</span>
            <span>{formatLongDate(lang)}</span>
          </div>
          <div className="today">
            <p className="tagline">{t(lang, "tagline")}</p>
            <button className="btn" type="button" onClick={tryDemo} disabled={busy}>
              {busy ? t(lang, "loading") : t(lang, "tryDemo")}
            </button>
            <button className="btn secondary" type="button" onClick={useOwnNumbers} disabled={busy}>
              {t(lang, "useOwnNumbers")}
            </button>
            {expired ? <p className="warn">{t(lang, "sessionExpired")}</p> : null}
            {error ? <p className="warn">{error}</p> : null}
          </div>
        </div>
      </div>
    </>
  );
}
