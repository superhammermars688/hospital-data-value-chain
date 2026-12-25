import Link from "next/link";
import NavLinks from "./NavLinks";
import { BASIS, CODE_PUBLIC, SITE, repoFile } from "@/lib/site";
import site from "@data/site.json";

/** Leads from every page to the two statements on the home page: all data is generated, the method is published. */
export function BasisButton({ className = "" }: { className?: string }) {
  return (
    <Link
      href={`/#${BASIS.id}`}
      prefetch={false}
      className={"items-center justify-center gap-1.5 whitespace-nowrap bg-amber-300 font-semibold text-navy transition-colors hover:bg-amber-200 " + className}
    >
      <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4 shrink-0 fill-current">
        <path d="M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13Zm0 3a.9.9 0 1 1 0 1.8.9.9 0 0 1 0-1.8ZM9.2 11.5H6.8v-1h.7V8.2h-.7v-1h1.7v3.3h.7v1Z" />
      </svg>
      {BASIS.label}
    </Link>
  );
}

export function SiteHeader() {
  return (
    <>
    <BasisButton className="flex px-5 py-2 text-sm sm:hidden" />
    <header className="sticky top-0 z-40 border-b border-white/10 bg-navy text-white">
      <div className="mx-auto flex max-w-7xl flex-col gap-2 px-5 py-3 sm:px-8 xl:flex-row xl:items-center xl:justify-between">
        <div className="flex items-center justify-between gap-3">
          <Link href="/" className="flex shrink-0 items-center gap-2.5 whitespace-nowrap">
            <svg aria-hidden="true" viewBox="0 0 24 24" className="h-7 w-7">
              <rect x="1" y="1" width="22" height="22" rx="6" fill="#5eead4" />
              <path d="M6.5 12h3.4l1.4-3.2 2.1 6.4 1.4-3.2h2.7" fill="none" stroke="#0b1b33" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            <span className="font-display text-base font-semibold tracking-tight text-white sm:text-lg">{SITE.title}</span>
          </Link>
          <BasisButton className="hidden rounded-full px-4 py-1.5 text-sm sm:inline-flex xl:hidden" />
        </div>
        <nav aria-label="Main" className="-mx-2 flex min-w-0 items-center gap-3 xl:mx-0">
          <NavLinks />
          <BasisButton className="hidden rounded-full px-4 py-1.5 text-sm xl:inline-flex" />
        </nav>
      </div>
    </header>
    </>
  );
}

export function SiteFooter() {
  return (
    <footer className="band mt-16 text-sm text-slate-400">
      <div className="mx-auto grid max-w-7xl gap-8 px-5 py-12 sm:px-8 md:grid-cols-3">
        <div className="space-y-2">
          <p className="font-display text-lg font-semibold text-white">{SITE.title}</p>
          <p>{site.notice}</p>
        </div>
        <div className="space-y-2">
          <p>
            Model design, parameter choices and validation by{" "}
            <a className="text-accent-dark hover:underline" href={SITE.authorUrl}>{SITE.author}</a>. Built with AI coding tools.
          </p>
          <p>
            {CODE_PUBLIC ? `Code ${SITE.licenceCode}; documents` : "Documents"} and data {SITE.licenceContent}. Model version {site.version},
            scale <span className="font-mono">{site.scale}</span>, run <span className="font-mono">{site.manifest}</span>.
          </p>
        </div>
        <ul className="space-y-2">
          {CODE_PUBLIC && <li><a className="text-accent-dark hover:underline" href={SITE.repo}>Source code and documents</a></li>}
          {CODE_PUBLIC && <li><a className="text-accent-dark hover:underline" href={repoFile("docs/project.md")}>About the project</a></li>}
          <li><Link className="text-accent-dark hover:underline" href="/privacy/">Data and privacy</Link></li>
          <li><Link className="text-accent-dark hover:underline" href="/methods/">Methods and references</Link></li>
        </ul>
      </div>
    </footer>
  );
}
