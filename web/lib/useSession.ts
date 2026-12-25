"use client";

import { useEffect, useState } from "react";
import { getToken, isDemo } from "./session";
import { homeShouldReload } from "./sessionReload";

/** Null until the browser has read the session. The version changes when another account opens. */
export function useSession(): { demo: boolean; version: number } | null {
  const [session, setSession] = useState<{ demo: boolean; version: number } | null>(null);
  useEffect(() => {
    const sync = () => {
      if (!homeShouldReload(getToken())) return;
      setSession((old) => ({ demo: isDemo(), version: (old?.version ?? 0) + 1 }));
    };
    sync();
    window.addEventListener("bachatbol:session", sync);
    return () => window.removeEventListener("bachatbol:session", sync);
  }, []);
  return session;
}
