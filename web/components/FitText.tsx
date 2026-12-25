"use client";

import { useEffect, useRef } from "react";

export function FitText({
  text,
  max,
  className,
}: {
  text: string;
  max: number;
  className?: string;
}) {
  const ref = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;

    const fit = () => {
      const parent = el.parentElement;
      if (!parent) return;
      el.style.fontSize = "100px";
      const parentStyle = getComputedStyle(parent);
      const own = getComputedStyle(el);
      const room =
        parent.clientWidth -
        parseFloat(parentStyle.paddingLeft) -
        parseFloat(parentStyle.paddingRight) -
        parseFloat(own.paddingLeft) -
        parseFloat(own.paddingRight);
      const range = document.createRange();
      range.selectNodeContents(el);
      const width = range.getBoundingClientRect().width || 1;
      el.style.fontSize = `${Math.min(max, (100 * room) / width)}px`;
    };

    fit();
    window.addEventListener("resize", fit);
    void document.fonts?.ready.then(fit);
    document.fonts?.addEventListener("loadingdone", fit);
    return () => {
      window.removeEventListener("resize", fit);
      document.fonts?.removeEventListener("loadingdone", fit);
    };
  }, [text, max]);

  return (
    <span ref={ref} className={className}>
      {text}
    </span>
  );
}
