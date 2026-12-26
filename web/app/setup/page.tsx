"use client";

import { STATEMENTS, StatementPanel } from "@/components/StatementPanel";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ProfileForm } from "@/components/ProfileForm";
import { RecoveryCodeCard } from "@/components/RecoveryCodeCard";
import { SetupVoice } from "@/components/SetupVoice";
import { Shell, useLang } from "@/components/Shell";
import { BillsScreen } from "@/app/bills/screen";
import { GoalsScreen } from "@/app/goals/screen";
import { api } from "@/lib/api";
import { t } from "@/lib/copy";
import { billsStillUncounted, loadBills } from "@/lib/insights";
import { NEED_FRESH_RECOVERY_KEY, SHOW_INITIAL_RECOVERY_KEY, rt } from "@/lib/recovery";
import type { SpokenSetup } from "@/lib/spokenSetup";
import { useInsight } from "@/lib/useInsight";
import { useSession } from "@/lib/useSession";
import type { Profile } from "@/lib/contracts";

// Off until the server has POST /setup/voice switched on.
const VOICE_SETUP = process.env.NEXT_PUBLIC_VOICE_SETUP === "1";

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
  const session = useSession();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [billsRound, setBillsRound] = useState(0);
  const [statementBalance, setStatementBalance] = useState<{ paise: number }>();
  const [spokenIncome, setSpokenIncome] = useState<SpokenSetup["income"]>(null);
  const [spokenRound, setSpokenRound] = useState(0);
  const [showRecovery, setShowRecovery] = useState(false);
  const [recovered, setRecovered] = useState(false);
  const bills = useInsight(() => loadBills(lang), `${lang}:${session?.version ?? 0}:${billsRound}`);

  useEffect(() => {
    const needFresh = sessionStorage.getItem(NEED_FRESH_RECOVERY_KEY) === "1";
    const showInit = sessionStorage.getItem(SHOW_INITIAL_RECOVERY_KEY) === "1";
    if (needFresh) {
      sessionStorage.removeItem(NEED_FRESH_RECOVERY_KEY);
      setRecovered(true);
      setShowRecovery(true);
    } else if (showInit) {
      sessionStorage.removeItem(SHOW_INITIAL_RECOVERY_KEY);
      setRecovered(false);
      setShowRecovery(true);
    }
  }, []);

  useEffect(() => {
    void api<Profile>("/profile", { lang })
      .then(setProfile)
      .catch((err) => setError(err instanceof Error ? err.message : "error"));
  }, [lang]);

  return (
    <div className="page side">
      {showRecovery && session?.demo === false ? (
        <RecoveryCodeCard
          lang={lang}
          autoFetch
          title={recovered ? rt(lang, "recoveredTitle") : undefined}
          hint={recovered ? rt(lang, "recoveredHint") : undefined}
          onSaved={() => {
            setShowRecovery(false);
            if (recovered) router.push("/home/");
          }}
        />
      ) : null}
      {STATEMENTS && profile && <StatementPanel setup lang={lang}
        onBalance={paise => setStatementBalance({ paise })}
        onIncome={(next_income_paise, next_income_date) => setSpokenIncome({ next_income_paise, next_income_date })}
        onSaved={() => { setSpokenRound(n => n + 1); setBillsRound(n => n + 1); }} />}
      <div className="tile pale">
        <h2 className="q">
          {t(lang, "setupTitle")}
        </h2>
        <p>{t(lang, "accountLocal")}</p>
        {session?.demo === false && billsStillUncounted(bills.row) ? <p>{t(lang, "billsNotCounted")}</p> : null}
      </div>
      {error ? <p className="warn">{error}</p> : null}
      {VOICE_SETUP && profile ? (
        <SetupVoice
          lang={lang}
          onIncome={setSpokenIncome}
          onSaved={() => {
            setSpokenRound((n) => n + 1);
            setBillsRound((n) => n + 1);
          }}
        />
      ) : null}
      {profile ? (
        <ProfileForm
          lang={lang}
          initial={{ ...EMPTY, ...profile, language: lang }}
          spokenIncome={spokenIncome}
          statementBalance={statementBalance}
          submitLabel={t(lang, "saveSetup")}
          onSave={async (next) => {
            await api<Profile>("/profile", { method: "PUT", body: next, lang });
            router.push("/home/");
          }}
        />
      ) : (
        <p className="muted">{t(lang, "loading")}</p>
      )}
      <BillsScreen compact refresh={spokenRound} onChanged={() => setBillsRound((n) => n + 1)} />
      <GoalsScreen compact refresh={spokenRound} />
      <button className="btn secondary" type="button" onClick={() => router.push("/home/")}>
        {t(lang, "skipBills")}
      </button>
    </div>
  );
}
