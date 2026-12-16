import type { Metadata } from "next";
import Link from "next/link";
import { Container } from "@/components/ui";
import { NAV } from "@/lib/site";

export const metadata: Metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <Container className="py-20">
      <p className="font-mono text-sm text-accent">404</p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight text-ink">This page does not exist</h1>
      <p className="mt-4 max-w-2xl text-lg leading-relaxed">
        The address may be mistyped, or the page may have moved. Start from the <Link className="text-accent underline" href="/">overview</Link>, or go to one of the layers:
      </p>
      <ul className="mt-6 grid max-w-2xl gap-2 sm:grid-cols-2">
        {NAV.map((n) => (
          <li key={n.href}>
            <Link href={n.href} className="flex items-baseline gap-2 rounded-md border border-line px-4 py-3 hover:border-accent-line">
              {n.layer && <span className="font-mono text-xs text-accent">{n.layer}</span>}
              <span className="font-medium text-ink">{n.label}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Container>
  );
}
