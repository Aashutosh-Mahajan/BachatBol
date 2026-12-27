"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { istYmd } from "@/lib/calendar";
import type { AccountExport } from "@/lib/contracts";
import { t, type Lang } from "@/lib/copy";
import { paymentsCsv } from "@/lib/exportData";

function save(name: string, type: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function ExportData({ lang }: { lang: Lang }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function download(kind: "csv" | "json") {
    setBusy(true);
    setError(null);
    try {
      const data = await api<AccountExport>("/export", { lang });
      const name = `bachatbol-${istYmd()}.${kind}`;
      if (kind === "csv") save(name, "text/csv;charset=utf-8", paymentsCsv(data));
      else save(name, "application/json", JSON.stringify(data, null, 2));
    } catch (err) {
      setError(err instanceof Error ? err.message : "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="tile">
      <h2>{t(lang, "exportTitle")}</h2>
      <p className="muted">{t(lang, "exportHint")}</p>
      {error ? <p className="warn" role="alert">{error}</p> : null}
      <div className="card-actions">
        <button className="btn secondary" type="button" disabled={busy} onClick={() => void download("csv")}>
          {t(lang, "exportSheet")}
        </button>
        <button className="btn secondary" type="button" disabled={busy} onClick={() => void download("json")}>
          {t(lang, "exportAll")}
        </button>
      </div>
    </section>
  );
}
