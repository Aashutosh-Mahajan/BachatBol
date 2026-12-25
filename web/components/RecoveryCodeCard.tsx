"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Lang } from "@/lib/copy";
import { formatRecoveryCode, rt, type RecoveryCodeResponse } from "@/lib/recovery";

export function RecoveryCodeCard({
  lang,
  autoFetch = false,
  initialCode = null,
  title,
  hint,
  onSaved,
}: {
  lang: Lang;
  autoFetch?: boolean;
  initialCode?: string | null;
  title?: string;
  hint?: string;
  onSaved: () => void;
}) {
  const [code, setCode] = useState<string | null>(initialCode);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copyState, setCopyState] = useState<"idle" | "ok" | "fail">("idle");
  const fetchedRef = useRef(false);
  const langRef = useRef(lang);
  langRef.current = lang;

  useEffect(() => {
    if (initialCode) {
      setCode(initialCode);
      return;
    }
    if (!autoFetch || fetchedRef.current) return;
    fetchedRef.current = true;
    let active = true;
    setBusy(true);
    setError(null);
    void api<RecoveryCodeResponse>("/account/recovery-code", {
      method: "POST",
      lang: langRef.current,
    })
      .then((res) => {
        if (active) setCode(res.recovery_code);
      })
      .catch(() => {
        if (active) setError(rt(langRef.current, "errorGeneric"));
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [autoFetch, initialCode]);

  async function copyCode() {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      setCopyState("ok");
    } catch {
      setCopyState("fail");
    }
  }

  function confirmSaved() {
    // Wipe the code from memory as soon as the user acknowledges saving it.
    setCode(null);
    setCopyState("idle");
    onSaved();
  }

  return (
    <section className="tile pale" aria-live="polite">
      <strong>{title ?? rt(lang, "cardTitle")}</strong>
      <p>{hint ?? rt(lang, "cardHint")}</p>
      {busy ? <p className="muted">{rt(lang, "loading")}</p> : null}
      {error ? <p className="warn">{error}</p> : null}
      {code ? (
        <>
          <code
            style={{
              display: "block",
              padding: "12px",
              marginTop: 8,
              marginBottom: 8,
              background: "#fff",
              border: "1px solid currentColor",
              borderRadius: 6,
              fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
              fontSize: 13,
              lineHeight: 1.5,
              wordBreak: "break-all",
              userSelect: "all",
            }}
          >
            {formatRecoveryCode(code)}
          </code>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn secondary" type="button" onClick={() => void copyCode()}>
              {copyState === "ok" ? rt(lang, "copied") : rt(lang, "copyBtn")}
            </button>
            <button className="btn" type="button" onClick={confirmSaved}>
              {rt(lang, "savedBtn")}
            </button>
          </div>
          {copyState === "fail" ? <p className="warn">{rt(lang, "copyFailed")}</p> : null}
        </>
      ) : null}
    </section>
  );
}
