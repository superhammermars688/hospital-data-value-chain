"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { NAV } from "@/lib/site";

// The five steps, numbered in the order of the chain.
export default function NavLinks() {
  const path = usePathname() ?? "/";
  return (
    <ul className="flex items-center gap-0.5 overflow-x-auto text-sm [scrollbar-width:none]">
      {NAV.filter((item) => item.step > 0).map((item) => {
        const active = path.startsWith(item.href);
        return (
          <li key={item.href} className="flex shrink-0 items-center">
            <Link
              href={item.href}
              prefetch={false}
              aria-current={active ? "page" : undefined}
              className={
                "flex items-center gap-1.5 whitespace-nowrap rounded-md px-2.5 py-1.5 transition-colors " +
                (active ? "bg-white/10 text-white" : "text-slate-300 hover:bg-white/5 hover:text-white")
              }
            >
              <span className={"text-xs font-semibold tnum " + (active ? "text-accent-dark" : "text-slate-400")}>{item.step}</span>
              {item.label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
