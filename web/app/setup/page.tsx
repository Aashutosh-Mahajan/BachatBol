"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ProfileForm } from "@/components/ProfileForm";
import { Shell, useLang } from "@/components/Shell";
import { api } from "@/lib/api";
import { t } from "@/lib/copy";
import { isDemo } from "@/lib/session";
import type { Profile } from "@/lib/contracts";

const EMPTY: Profile = {
  language: "en-IN",
  balance_paise: null,
  balance_as_of: null,
  next_income_date: null,
  next_income_paise: null,
  income_confirmed: false,
  buffer_paise: 0,
  daily_essentials_paise: null,
};

export default function SetupPage() {
  return (
    <Shell>
      <Setup />
    </Shell>
  );
}

function Setup() {
  const lang = useLang();
  const router = useRouter();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void api<Profile>("/profile", { lang })
      .then(setProfile)
      .catch((err) => setError(err instanceof Error ? err.message : "error"));
  }, [lang]);

  return (
    <>
      <div className="sheet">
        <h2 className="q" style={{ color: "var(--ink)" }}>
          {t(lang, "setupTitle")}
        </h2>
        <p>{t(lang, "accountLocal")}</p>
        {isDemo() ? null : <p>{t(lang, "billsNotCounted")}</p>}
      </div>
      {error ? <p className="warn">{error}</p> : null}
      {profile ? (
        <ProfileForm
          lang={lang}
          initial={{ ...EMPTY, ...profile, language: lang }}
          submitLabel={t(lang, "saveSetup")}
          onSave={async (next) => {
            await api<Profile>("/profile", { method: "PUT", body: next, lang });
            router.push("/home/");
          }}
        />
      ) : (
        <p className="muted">{t(lang, "loading")}</p>
      )}
    </>
  );
}
