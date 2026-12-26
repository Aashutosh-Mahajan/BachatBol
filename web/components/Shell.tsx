"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useLayoutEffect, useState } from "react";
import { t, type Lang } from "@/lib/copy";
import { LANG_HTML, LANG_NATIVE, LANGS, fontHref, isBeta } from "@/lib/langs";
import {
  getLang,
  getPrivateAccountId,
  getPrivateToken,
  getToken,
  hasPrivateAccount,
  isDemo,
  restorePrivateSession,
  setLang,
  watchOtherTabs,
} from "@/lib/session";
import { nativeSetSession } from "@/lib/native";
import { billsMenuVisible } from "@/lib/insights";

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [lang, setLangState] = useState<Lang>("en-IN");
  const [langReady, setLangReady] = useState(false);
  const [offline, setOffline] = useState(false);
  const [demo, setDemo] = useState(false);
  const [canReturn, setCanReturn] = useState(false);
  const [showBills, setShowBills] = useState(true);

  useEffect(watchOtherTabs, []);

  useLayoutEffect(() => {
    setLangState(getLang());
    setLangReady(true);
  }, []);

  useEffect(() => {
    setLangState(getLang());
    const syncSession = () => {
      setDemo(isDemo());
      setCanReturn(isDemo() && hasPrivateAccount());
      if (getToken()) void billsMenuVisible(getLang()).then(setShowBills);
    };
    syncSession();
    window.addEventListener("bachatbol:session", syncSession);
    const sync = () => setOffline(!navigator.onLine);
    sync();
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    if (!getToken() && pathname !== "/") router.replace("/");
    if (getToken()) {
      void billsMenuVisible(getLang()).then(setShowBills);
    }
    return () => {
      window.removeEventListener("online", sync);
      window.removeEventListener("offline", sync);
      window.removeEventListener("bachatbol:session", syncSession);
    };
  }, [pathname, router]);

  useEffect(() => {
    document.documentElement.lang = LANG_HTML[lang];
    const href = fontHref(lang);
    const existing = document.getElementById("lang-font");
    if (!href) {
      existing?.remove();
      return;
    }
    const link = existing instanceof HTMLLinkElement ? existing : document.createElement("link");
    link.id = "lang-font";
    link.rel = "stylesheet";
    link.href = href;
    if (!existing) document.head.appendChild(link);
  }, [lang]);

  // In languages with long words the phone menu scrolls sideways; keep the open page in view.
  useEffect(() => {
    document.querySelector(".nav [aria-current]")?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [pathname, lang, showBills]);

  function changeLang(next: Lang) {
    setLang(next);
    setLangState(next);
    window.dispatchEvent(new Event("bachatbol:lang"));
  }

  const inside = pathname !== "/";
  const current = (href: string) => (pathname === href ? "page" : undefined);

  if (!langReady) {
    return (
      <div className="app">
        <p className="muted">{t("en-IN", "loading")}</p>
      </div>
    );
  }

  return (
    <div className="app">
      <header className="top">
        <h1>{inside ? <Link href="/home/">{t(lang, "appName")}</Link> : t(lang, "appName")}</h1>
        {inside ? (
          <nav className="nav" aria-label={t(lang, "mainMenu")}>
            {["overview", "spending", "leaks", "goals", ...(showBills ? ["bills"] : [])].map((key) => {
              const href = key === "overview" ? "/home/" : `/${key}/`;
              return (
                <Link key={key} href={href} className="pill" aria-current={current(href)}>
                  {t(lang, key)}
                </Link>
              );
            })}
          </nav>
        ) : null}
        <div className="tools">
          {demo && inside ? <span className="demo-label">{t(lang, "demoData")}</span> : null}
          {inside ? (
            <>
              <Link href="/add/" className="pill icon" aria-current={current("/add/")}>
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M12 5v14M5 12h14" />
                </svg>
                <span>{t(lang, "add")}</span>
              </Link>
              <Link href="/review/" className="pill icon" aria-current={current("/review/")}>
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="m5 12.5 4.5 4.5L19 7.5" />
                </svg>
                <span>{t(lang, "review")}</span>
              </Link>
              <Link href="/settings/" className="pill icon" aria-current={current("/settings/")}>
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M4 7h9m5 0h2M4 17h2m5 0h9" />
                  <circle cx="15.5" cy="7" r="2.5" />
                  <circle cx="8.5" cy="17" r="2.5" />
                </svg>
                <span>{t(lang, "settings")}</span>
              </Link>
            </>
          ) : null}
          <label className="pill lang-pick">
            <span aria-hidden="true">{LANG_NATIVE[lang]}</span>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="m7 10 5 5 5-5" />
            </svg>
            <select
              aria-label={t(lang, "chooseLanguage")}
              value={lang}
              onChange={(event) => changeLang(event.target.value as Lang)}
            >
              {LANGS.map((code) => (
                <option key={code} value={code} lang={LANG_HTML[code]}>
                  {LANG_NATIVE[code]}
                  {isBeta(code) ? ` (${t(lang, "langBeta")})` : ""}
                </option>
              ))}
            </select>
          </label>
        </div>
      </header>
      {demo && inside ? <p className="demo-line">{t(lang, "demoData")}</p> : null}
      {canReturn ? (
        <button
          className="btn secondary back"
          type="button"
          onClick={() => {
            if (!restorePrivateSession()) return;
            nativeSetSession(getPrivateToken(), false, getPrivateAccountId());
            setDemo(false);
            setCanReturn(false);
            router.push("/home/");
          }}
        >
          {t(lang, "backToAccount")}
        </button>
      ) : null}
      {offline ? (
        <p className="offline" role="status">
          {t(lang, "offline")}
        </p>
      ) : null}
      <main>{children}</main>
    </div>
  );
}

export function useLang(): Lang {
  const [lang, setLangState] = useState<Lang>(() => (typeof window === "undefined" ? "en-IN" : getLang()));
  useLayoutEffect(() => {
    const sync = () => setLangState(getLang());
    sync();
    window.addEventListener("bachatbol:lang", sync);
    return () => window.removeEventListener("bachatbol:lang", sync);
  }, []);
  return lang;
}
