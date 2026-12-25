"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { t, type Lang } from "@/lib/copy";
import {
  getLang,
  getPrivateAccountId,
  getPrivateToken,
  getToken,
  hasPrivateAccount,
  isDemo,
  restorePrivateSession,
  setLang,
} from "@/lib/session";
import { nativeSetSession } from "@/lib/native";
import { usingMock } from "@/lib/api";

function Icon({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [lang, setLangState] = useState<Lang>("en-IN");
  const [offline, setOffline] = useState(false);
  const [demo, setDemo] = useState(false);
  const [canReturn, setCanReturn] = useState(false);

  useEffect(() => {
    setLangState(getLang());
    const syncSession = () => {
      setDemo(isDemo());
      setCanReturn(isDemo() && hasPrivateAccount());
    };
    syncSession();
    window.addEventListener("bachatbol:session", syncSession);
    const sync = () => setOffline(!navigator.onLine);
    sync();
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    if (!getToken() && pathname !== "/") router.replace("/");
    return () => {
      window.removeEventListener("online", sync);
      window.removeEventListener("offline", sync);
      window.removeEventListener("bachatbol:session", syncSession);
    };
  }, [pathname, router]);

  useEffect(() => {
    document.documentElement.lang = lang === "hi-IN" ? "hi" : "en";
  }, [lang]);

  function changeLang(next: Lang) {
    setLang(next);
    setLangState(next);
    window.dispatchEvent(new Event("bachatbol:lang"));
  }

  const nav = [
    ["/home/", "home", "M4 11 12 4l8 7v9h-5v-6H9v6H4z"],
    ["/add/", "add", "M12 5v14M5 12h14"],
    ["/review/", "review", "M4 4h11v13H4zM18.5 8v10a2 2 0 0 1-2 2H9"],
  ] as const;

  return (
    <div className="phone">
      <div className="brand">
        <div>
          <h1>{t(lang, "appName")}</h1>
          <small>{usingMock() ? t(lang, "mockApi") : t(lang, "liveApi")}</small>
        </div>
        <div className="lang" aria-label={t(lang, "language")}>
          <button className={lang === "en-IN" ? "on" : ""} onClick={() => changeLang("en-IN")} type="button">
            {t(lang, "english")}
          </button>
          <button className={lang === "hi-IN" ? "on" : ""} onClick={() => changeLang("hi-IN")} type="button" lang="hi">
            {t(lang, "hindi")}
          </button>
        </div>
        {pathname !== "/" ? (
          <Link href="/settings/" className="settings-link">
            {t(lang, "settings")}
          </Link>
        ) : null}
      </div>
      {demo ? <div className="banner">{t(lang, "demoBanner")}</div> : null}
      {canReturn ? (
        <button
          className="btn secondary"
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
        <div className="sheet offline">
          <p>{t(lang, "offline")}</p>
        </div>
      ) : null}
      {children}
      {pathname !== "/" ? (
        <nav className="nav">
          {nav.map(([href, key, d]) => (
            <Link key={href} href={href} className={pathname === href ? "active" : ""}>
              <Icon d={d} />
              {t(lang, key)}
            </Link>
          ))}
          <Link href="/buy/" className={`main${pathname === "/buy/" ? " active" : ""}`}>
            <Icon d="M3 12.5V4.5A1.5 1.5 0 0 1 4.5 3h8L21 11.5 12.5 21z" />
            {t(lang, "buy")}
          </Link>
        </nav>
      ) : null}
    </div>
  );
}

export function useLang(): Lang {
  const [lang, setLangState] = useState<Lang>("en-IN");
  useEffect(() => {
    const sync = () => setLangState(getLang());
    sync();
    window.addEventListener("bachatbol:lang", sync);
    return () => window.removeEventListener("bachatbol:lang", sync);
  }, []);
  return lang;
}
