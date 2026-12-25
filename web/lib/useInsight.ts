"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { Insight } from "./insights";

export type Loaded<T> = { row: Insight<T> | null; failed: boolean; retry: () => void };

/** Each tile loads on its own, so one failing route never empties the page. */
export function useInsight<T>(load: () => Promise<Insight<T>>, key: string): Loaded<T> {
  const [row, setRow] = useState<Insight<T> | null>(null);
  const [failed, setFailed] = useState(false);
  const [tries, setTries] = useState(0);
  const latest = useRef(load);
  latest.current = load;

  useEffect(() => {
    let live = true;
    setFailed(false);
    latest.current().then(
      (next) => live && setRow(next),
      () => {
        if (!live) return;
        setRow(null);
        setFailed(true);
      },
    );
    return () => {
      live = false;
    };
  }, [key, tries]);

  return { row, failed, retry: useCallback(() => setTries((n) => n + 1), []) };
}
