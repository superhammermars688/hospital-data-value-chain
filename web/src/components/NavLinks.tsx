"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { DASHBOARDS_ITEM, NAV } from "@/lib/site";

// The five steps, numbered in the order of the chain, then the Tableau dashboards behind a thin line.
export default function NavLinks() {
  const path = usePathname() ?? "/";
  return (
    <ul className="flex items-center gap-0.5 overflow-x-auto text-sm [scrollbar-width:none]">
      {NAV.filter((item) => item.step > 0).map((item) => {
        const active = path.startsWith(item.href);
        return (
          <li key={item.href} className={"flex shrink-0 items-center" + (item.step === DASHBOARDS_ITEM ? " ml-1.5 border-l border-white/20 pl-1.5" : "")}>
            <Link
              href={item.href}
              prefetch={false}
              aria-current={active ? "page" : undefined}
              className={
                "flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1.5 transition-colors " +
                (active ? "bg-white/10 text-white" : "text-slate-300 hover:bg-white/5 hover:text-white")
              }
            >
              {item.step === DASHBOARDS_ITEM
                ? <svg aria-hidden="true" viewBox="0 0 16 16" className={"h-3.5 w-3.5 " + (active ? "text-accent-dark" : "text-slate-400")}><path d="M3 13V8M8 13V3M13 13V6" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" /></svg>
                : <span className={"text-xs font-semibold tnum " + (active ? "text-accent-dark" : "text-slate-400")}>{item.step}</span>}
              {item.label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
