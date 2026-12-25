"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { t, type Lang } from "@/lib/copy";
import { getLang, getToken, isDemo, setLang } from "@/lib/session";
import { usingMock } from "@/lib/api";

export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [lang, setLangState] = useState<Lang>("en-IN");
  const [offline, setOffline] = useState(false);
  const [demo, setDemo] = useState(false);

  useEffect(() => {
    setLangState(getLang());
    setDemo(isDemo());
    const sync = () => setOffline(!navigator.onLine);
    sync();
    window.addEventListener("online", sync);
    window.addEventListener("offline", sync);
    if (!getToken() && pathname !== "/") router.replace("/");
    return () => {
      window.removeEventListener("online", sync);
      window.removeEventListener("offline", sync);
    };
  }, [pathname, router]);

  function changeLang(next: Lang) {
    setLang(next);
    setLangState(next);
    window.dispatchEvent(new Event("bachatbol:lang"));
  }

  const nav = [
    ["/home/", "home"],
    ["/add/", "add"],
    ["/review/", "review"],
    ["/buy/", "buy"],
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
          <button className={lang === "hi-IN" ? "on" : ""} onClick={() => changeLang("hi-IN")} type="button">
            {t(lang, "hindi")}
          </button>
        </div>
      </div>
      {demo ? <div className="banner">{t(lang, "demoBanner")}</div> : null}
      {offline ? <div className="banner">{t(lang, "offline")}</div> : null}
      {children}
      {pathname !== "/" ? (
        <nav className="nav">
          {nav.map(([href, key]) => (
            <Link key={href} href={href} className={pathname === href ? "active" : ""}>
              {t(lang, key)}
            </Link>
          ))}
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
