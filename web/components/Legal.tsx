"use client";

import Link from "next/link";
import { useEffect, useLayoutEffect, useState } from "react";
import { DELETE_ACCOUNT, LEGAL_TEXT, PRIVACY, SUPPORT_EMAIL, UPDATED, legalLang, legalLinks } from "@/lib/legal";
import type { Lang } from "@/lib/copy";
import { getLang, setLang } from "@/lib/session";

const DOCS = { privacy: PRIVACY, "delete-account": DELETE_ACCOUNT };

/** Public page: no account, no API call and no redirect, so it does not use Shell. */
export function LegalPage({ doc }: { doc: keyof typeof DOCS }) {
  const [lang, setLangState] = useState<"en" | "hi">("en");
  const [langReady, setLangReady] = useState(false);
  useLayoutEffect(() => {
    setLangState(legalLang(getLang()));
    setLangReady(true);
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  if (!langReady) {
    return (
      <div className="app legal">
        <p className="muted">Loading...</p>
      </div>
    );
  }

  const page = DOCS[doc][lang];
  const text = LEGAL_TEXT[lang];
  const other = lang === "hi" ? "en" : "hi";

  return (
    <div className="app legal">
      <header className="top">
        <h1>
          <Link href="/">BachatBol</Link>
        </h1>
        <div className="tools">
          <button
            className="pill"
            type="button"
            lang={other}
            onClick={() => {
              setLang(other === "hi" ? "hi-IN" : "en-IN");
              setLangState(other);
            }}
          >
            {other === "hi" ? "हिन्दी" : "English"}
          </button>
        </div>
      </header>
      <main className="page">
        <section className="tile pale">
          <h2>{page.title}</h2>
          <p>{page.intro}</p>
          <p className="muted">{UPDATED[lang]}</p>
        </section>
        {page.sections.map((section) => (
          <section className="tile" key={section.title}>
            <h2>{section.title}</h2>
            {section.body.map((line) => (
              <p key={line}>{line}</p>
            ))}
          </section>
        ))}
        <section className="tile">
          <h2>{text.help}</h2>
          {SUPPORT_EMAIL ? (
            <p>
              {text.mail} <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>
            </p>
          ) : (
            <p>{text.noMail}</p>
          )}
          <p>{text.warn}</p>
          <p>
            <a href="https://www.sarvam.ai/privacy-policy" rel="noreferrer">
              {text.sarvam}
            </a>
          </p>
        </section>
        <LegalLinks lang={lang === "hi" ? "hi-IN" : "en-IN"} />
      </main>
    </div>
  );
}

export function LegalLinks({ lang }: { lang: Lang }) {
  const text = legalLinks(lang);
  return (
    <p className="legal-links">
      <Link href="/privacy/">{text.privacy}</Link>
      <Link href="/delete-account/">{text.remove}</Link>
    </p>
  );
}
