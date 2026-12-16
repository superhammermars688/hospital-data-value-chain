"use client";

import { useEffect } from "react";

/**
 * Deep-dive panels are closed <details>. A link to one of them (#step1, or an element inside
 * it) opens it and scrolls to it, on arrival and on every in-page link.
 */
export default function OpenOnHash() {
  useEffect(() => {
    const open = () => {
      const id = decodeURIComponent(window.location.hash.slice(1));
      if (!id) return;
      const el = document.getElementById(id);
      const panel = el?.closest("details");
      if (!el || !panel || panel.open) return;
      panel.open = true;
      requestAnimationFrame(() => el.scrollIntoView({ block: "start" }));
    };
    // A click on a link to the hash already in the address bar fires no hashchange.
    const onClick = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.("a[href^='#']");
      if (a) setTimeout(open, 0);
    };
    open();
    window.addEventListener("hashchange", open);
    document.addEventListener("click", onClick);
    return () => {
      window.removeEventListener("hashchange", open);
      document.removeEventListener("click", onClick);
    };
  }, []);
  return null;
}
