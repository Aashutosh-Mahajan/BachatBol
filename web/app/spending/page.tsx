"use client";

import Link from "next/link";
import { Payments } from "@/components/Payments";
import { RecapTile } from "@/components/RecapTile";
import { Shell, useLang } from "@/components/Shell";
import { SpendingBars, SpendingLegend, TileState } from "@/components/Tiles";
import { t } from "@/lib/copy";
import { formatPaise } from "@/lib/format";
import { loadSpending } from "@/lib/insights";
import { useInsight } from "@/lib/useInsight";
import { useSession } from "@/lib/useSession";

export default function SpendingPage() {
  return (
    <Shell>
      <SpendingScreen />
    </Shell>
  );
}

function SpendingScreen() {
  const lang = useLang();
  const session = useSession();
  const state = useInsight(() => loadSpending(lang), `${lang}:${session?.version ?? 0}`);
  const data = state.row?.data;
  return (
    <div className="page two">
      <div>
      <RecapTile lang={lang} version={session?.version ?? 0} />
      <section className="tile">
        {data ? (
          <>
            <p className="muted">{t(lang, "spentThisMonth")}</p>
            <p className="big small">{formatPaise(data.this_month_total_paise, lang)}</p>
            <h2>{data.finding_text}</h2>
            <SpendingBars data={data} lang={lang} max={11} />
            <SpendingLegend data={data} lang={lang} />
          </>
        ) : (
          <TileState state={state} lang={lang} />
        )}
      </section>
      </div>
      <section className="tile">
        <div className="row">
          <h2>{t(lang, "recent")}</h2>
          <Link className="pill" href="/add/">
            {t(lang, "add")}
          </Link>
        </div>
        {session ? <Payments lang={lang} version={session.version} onChanged={() => state.retry()} /> : null}
      </section>
    </div>
  );
}
