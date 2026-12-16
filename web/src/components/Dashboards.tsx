import Link from "next/link";
import { DASHBOARDS, type Dashboard } from "@/lib/dashboards";

/** A link that opens the dashboard itself, on Tableau Public, in a new tab. Nothing of it is loaded before the click (D-061). */
export function OpenInTableau({ d, className, children }: { d: Dashboard; className: string; children: React.ReactNode }) {
  return (
    <a href={d.view} target="_blank" rel="noopener" className={className}>
      {children}<span className="sr-only"> (opens in a new tab)</span>
    </a>
  );
}

/** The two dashboards side by side, each with its question: the way from the home page to their own page.
 *  The one about beds stands first, because the charts above it on the home page are those about cost. */
export function DashboardCards() {
  return (
    <ul className="grid gap-6 lg:grid-cols-2">
      {[...DASHBOARDS].reverse().map((d) => (
        <li key={d.key}>
          <Link href={`/dashboards/#${d.key}`} prefetch={false}
            className="group flex h-full flex-col overflow-hidden rounded-2xl bg-white ring-1 ring-black/[0.06] transition hover:ring-accent">
            <span className="block border-b border-line bg-white p-3 sm:p-4">
              <img src={d.picture} width={2100} height={1500} loading="lazy" decoding="async" alt={d.alt} className="h-auto w-full" />
            </span>
            <span className="flex grow flex-col p-5 sm:p-7">
              <span className="font-display text-2xl font-semibold leading-snug text-ink group-hover:text-accent">{d.question}</span>
              <span className="mt-2 grow leading-relaxed">{d.answer}</span>
              <span className="mt-4 font-medium text-accent">See the dashboard<span aria-hidden="true"> →</span></span>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
