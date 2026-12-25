"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Shell, useLang } from "@/components/Shell";
import { api } from "@/lib/api";
import { t } from "@/lib/copy";
import type { DemoSession } from "@/lib/contracts";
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

  async function tryDemo() {
    setBusy(true);
    setError(null);
    try {
      const session = await api<DemoSession>("/demo/session", { method: "POST", lang });
      setSession(session.token, session.is_demo);
      router.push("/home/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="hero">
      <p>{t(lang, "tagline")}</p>
      <button className="btn" type="button" onClick={tryDemo} disabled={busy}>
        {busy ? t(lang, "loading") : t(lang, "tryDemo")}
      </button>
      {error ? <p className="warn">{error}</p> : null}
    </section>
  );
}
