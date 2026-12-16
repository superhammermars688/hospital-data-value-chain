import Link from "next/link";
import type { ReactNode } from "react";
import { Container, Section } from "@/components/ui";
import { STEPS, step, type Source } from "@/lib/chain";

// The building blocks of the story pages: the five steps side by side, the dark page band of a
// step, its methods in plain words, findings, deep-dive panels and the way to the next step.
// Every step page reads the same way: what the step does, the method, the result, what a hospital
// can do with it, then the detail.

/** Line icons for the five steps (24 × 24, drawn in the current colour). */
export function StepIcon({ n, className = "h-6 w-6" }: { n: number; className?: string }) {
  const p = { fill: "none", stroke: "currentColor", strokeWidth: 1.6, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" className={className}>
      {n === 1 && (<><circle cx="12" cy="8" r="3.4" {...p} /><path d="M5 20c1.2-3.6 3.9-5.4 7-5.4s5.8 1.8 7 5.4" {...p} /></>)}
      {n === 2 && <path d="M4 8.5h14M14.5 5 18 8.5 14.5 12M20 15.5H6M9.5 12 6 15.5 9.5 19" {...p} />}
      {n === 3 && (<><ellipse cx="12" cy="6" rx="7" ry="2.8" {...p} /><path d="M5 6v12c0 1.55 3.13 2.8 7 2.8s7-1.25 7-2.8V6M5 12c0 1.55 3.13 2.8 7 2.8s7-1.25 7-2.8" {...p} /></>)}
      {n === 4 && <path d="M16.6 7.25a6.2 6.2 0 1 0 0 9.5M5 10.3h8.5M5 13.7h8.5" {...p} />}
      {n === 5 && <path d="M4 20h16M7 20v-5M12 20v-8.5M17 20V8M14.5 6.5 17 4l2.5 2.5" {...p} />}
    </svg>
  );
}

/** Small capitals above a title. */
export function Eyebrow({ children, dark = false, className = "" }: { children: ReactNode; dark?: boolean; className?: string }) {
  return (
    <p className={`text-xs font-semibold uppercase tracking-[0.16em] ${dark ? "text-accent-dark" : "text-accent"} ${className}`}>
      {children}
    </p>
  );
}

/** Where a method comes from: a filled mark for the MSc at Leiden, an open one for published work. */
export function SourceMark({ leiden }: { leiden: boolean }) {
  return <span aria-hidden="true" className={`mr-1.5 inline-block h-2 w-2 rounded-full align-[0.08em] ${leiden ? "bg-accent" : "ring-[1.5px] ring-inset ring-slate-400"}`} />;
}

/** What the two marks mean. */
export function SourceKey({ className = "" }: { className?: string }) {
  return (
    <span className={`flex flex-wrap gap-x-5 gap-y-1 text-sm ${className}`}>
      <span><SourceMark leiden />MSc at Leiden University</span>
      <span><SourceMark leiden={false} />Published work</span>
    </span>
  );
}

/** The five steps side by side (one below the other on a phone). Read down for one step: what happens
 *  there, its methods with their sources, the lesson from practice. Read across for one of the three. */
export function StepMap() {
  const lane = "hidden rounded-2xl lg:col-span-5 lg:col-start-1 lg:block";
  const laneLabel = "hidden px-6 pt-5 text-xs font-semibold uppercase tracking-[0.16em] lg:col-span-5 lg:col-start-1 lg:flex lg:items-baseline lg:justify-between";
  const runIn = "text-muted lg:sr-only"; // the lane names, said again in each step where the lanes are not drawn
  return (
    <div className="lg:grid lg:grid-cols-5 lg:grid-rows-[auto_auto_auto_1rem_auto_auto]">
      <div aria-hidden="true" className="relative hidden lg:col-span-5 lg:col-start-1 lg:row-start-1 lg:block">
        <div className="absolute left-[10%] right-[10%] top-6 h-px bg-ink/15">
          <span className="chain-dot absolute -top-[3px] h-[7px] w-[7px] -translate-x-1/2 rounded-full bg-accent" />
        </div>
      </div>
      <div aria-hidden="true" className={`${lane} bg-white ring-1 ring-black/[0.06] lg:row-span-2 lg:row-start-2`} />
      <div aria-hidden="true" className={`${lane} bg-plane lg:row-span-2 lg:row-start-5`} />
      <div aria-hidden="true" className={`${laneLabel} text-accent lg:row-start-2`}>
        The method, and where it comes from
        <SourceKey className="font-normal normal-case tracking-normal text-body" />
      </div>
      <div aria-hidden="true" className={`${laneLabel} text-ink lg:row-start-5`}>Learned in practice</div>

      <ol className="space-y-7 lg:col-span-5 lg:col-start-1 lg:row-span-6 lg:row-start-1 lg:grid lg:grid-cols-subgrid lg:grid-rows-subgrid lg:space-y-0">
        {STEPS.map((s, i) => (
          <li key={s.n} className="relative pl-[4.25rem] lg:row-span-6 lg:grid lg:grid-rows-subgrid lg:pl-0 lg:text-center">
            {i < STEPS.length - 1 && <span aria-hidden="true" className="absolute -bottom-7 left-6 top-12 w-px bg-ink/15 lg:hidden" />}
            <Link href={s.href} prefetch={false} className="group block lg:row-start-1 lg:px-4 lg:pb-6">
              <span className="absolute left-0 top-0 z-10 grid h-12 w-12 place-items-center rounded-full bg-white text-accent ring-1 ring-ink/15 transition-colors group-hover:ring-accent lg:relative lg:mx-auto">
                <StepIcon n={s.n} />
              </span>
              <span className="block font-display text-xl font-semibold text-ink transition-colors group-hover:text-accent lg:mt-4">
                <span className="sr-only">Step {s.n}: </span>{s.name}
              </span>
              <span className="mt-1 block leading-snug text-body lg:text-balance">{s.plain}</span>
            </Link>
            <div className="mt-2.5 lg:row-start-3 lg:mt-0 lg:px-4 lg:pb-6 lg:pt-4">
              <ul className="space-y-2 lg:space-y-3">
                {s.methods.map((m, k) => (
                  <li key={m.name}>
                    <span className="block leading-snug lg:text-balance">
                      {k === 0 && <span className={runIn}>{s.methods.length > 1 ? "Methods: " : "Method: "}</span>}
                      <span className="font-semibold text-ink">{m.name}</span>
                    </span>
                    <span className={`mt-0.5 block text-sm leading-snug lg:text-balance ${m.source.leiden ? "font-medium text-accent" : "text-muted"}`}>
                      <SourceMark leiden={m.source.leiden} />{m.source.leiden && <span className="sr-only">Leiden University: </span>}{m.source.label}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
            <p className="mt-2.5 leading-snug lg:row-start-6 lg:mt-0 lg:text-balance lg:px-4 lg:pb-6 lg:pt-3">
              <span className={runIn}>Learned in practice: </span>{s.practice}
            </p>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Five bars at the top of a step page: where this step sits in the chain. */
export function StepProgress({ current }: { current: number }) {
  return (
    <nav aria-label="The five steps of the chain">
      <ol className="grid grid-cols-5 gap-1.5 sm:gap-3">
        {STEPS.map((s) => {
          const here = s.n === current;
          return (
            <li key={s.n}>
              <Link href={s.href} prefetch={false} aria-current={here ? "step" : undefined} className="group block py-2">
                <span className={`block h-1 rounded-full transition-colors ${here ? "bg-accent-dark" : s.n < current ? "bg-accent-dark/45 group-hover:bg-accent-dark" : "bg-white/15 group-hover:bg-white/40"}`} />
                <span className={`mt-2.5 hidden text-xs sm:block ${here ? "font-medium text-white" : "text-slate-400 group-hover:text-slate-200"}`}>
                  <span className="tnum">{s.n}</span> · {s.name}
                </span>
                <span className="sr-only sm:hidden">Step {s.n}: {s.name}</span>
              </Link>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

/** The navy band of a step page: the step, its question as the title, then what the step does. */
export function StepHero({ n, does }: { n: number; does: string }) {
  const s = step(n);
  return (
    <div className="band text-white">
      <Container className="pb-14 pt-6 sm:pb-20">
        <StepProgress current={n} />
        <Eyebrow dark className="mt-10 sm:mt-14">Step {n} of {STEPS.length} · {s.name}</Eyebrow>
        <h1 className="mt-4 max-w-4xl font-display text-4xl font-semibold leading-[1.1] sm:text-6xl">{s.question}</h1>
        <p className="mt-6 max-w-3xl text-lg leading-relaxed text-slate-300 sm:text-xl">
          <strong className="font-semibold text-white">What this step does.</strong> {does}
        </p>
      </Container>
    </div>
  );
}

export type PlainMethod = {
  /** What it is and how it is used here, without technical terms. */
  text: ReactNode;
  /** What it does with the data of this hospital, in figures read from left to right. */
  figures: { value: string; label: string }[];
  /** More about where it comes from, such as what the same idea did where it was learned. */
  before?: ReactNode;
  /** The names a specialist looks for. */
  terms: string;
};

/** Where a method comes from, in a sentence, and its technical terms. */
export function MethodSource({ source, before, terms }: { source: Source; before?: ReactNode; terms: string }) {
  return (
    <>
      <p>
        <span className={`font-semibold ${source.leiden ? "text-accent" : "text-ink"}`}>
          <SourceMark leiden={source.leiden} />{source.leiden ? "Learned at Leiden University: " : ""}{source.label}.
        </span>{before && <> {before}</>}
      </p>
      <p className="mt-1 text-muted">Technical terms: {terms}.</p>
    </>
  );
}

/** The opening of every step page: its methods in plain words, where each one comes from, and the lesson from practice.
 *  The methods are those the home page names for the step, in the same order. */
export function PlainMethods({ n, title, items, practice }: { n: number; title: string; items: PlainMethod[]; practice: ReactNode }) {
  const methods = step(n).methods;
  if (items.length !== methods.length) throw new Error(`step ${n} has ${methods.length} methods, its page explains ${items.length}`);
  // Two methods stand side by side, each with its figures below the text; a single one has them beside it.
  const one = items.length === 1;
  return (
    <Section id="method" eyebrow="The method, in plain words" title={title} className="pt-14">
      <div className={`grid gap-6 ${one ? "" : "lg:grid-cols-2"}`}>
        {items.map((m, k) => (
          <article key={methods[k].name} className={`flex flex-col rounded-2xl bg-white p-6 ring-1 ring-black/[0.06] sm:p-8 ${one ? "lg:grid lg:grid-cols-[1.45fr_1fr] lg:gap-x-12 lg:gap-y-7" : ""}`}>
            <div>
              <h3 className="font-display text-2xl font-semibold text-ink">{methods[k].name}</h3>
              <p className="mt-3 leading-relaxed">{m.text}</p>
            </div>
            <ol className={`mb-7 mt-6 grid gap-x-10 gap-y-3 sm:grid-cols-3 lg:grid-cols-1 ${one ? "lg:my-0 lg:content-center lg:gap-y-5 lg:border-l lg:border-line lg:pl-12" : "xl:grid-cols-3"}`}>
              {m.figures.map((f, i) => (
                <li key={f.label} className={`relative grid grid-cols-[7.25rem_1fr] items-baseline gap-x-3 sm:block lg:grid lg:grid-cols-[9rem_1fr] ${one ? "" : "xl:block"}`}>
                  {i > 0 && <span aria-hidden="true" className={`absolute -left-8 top-1 hidden text-lg text-muted sm:block lg:hidden ${one ? "" : "xl:block"}`}>→</span>}
                  <span className="block whitespace-nowrap font-display text-xl font-semibold text-ink tnum sm:text-2xl">{f.value}</span>
                  <span className={`block text-sm leading-snug text-muted sm:mt-1 lg:mt-0 ${one ? "" : "xl:mt-1"}`}>{f.label}</span>
                </li>
              ))}
            </ol>
            <div className={`mt-auto border-t border-line pt-4 text-sm leading-relaxed ${one ? "lg:col-span-2" : ""}`}>
              <MethodSource source={methods[k].source} before={m.before} terms={m.terms} />
            </div>
          </article>
        ))}
      </div>
      <div className="mt-6 gap-x-10 rounded-2xl bg-plane p-6 sm:px-8 lg:grid lg:grid-cols-[auto_1fr] lg:items-baseline">
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-ink">Learned in practice</p>
        <p className="mt-2 leading-relaxed lg:mt-0"><strong className="font-semibold text-ink">{step(n).practice}</strong> {practice}</p>
      </div>
    </Section>
  );
}

/** A finding: a large figure under a heavy rule, then a title and two or three sentences, or one sentence alone. */
export function Insight({ value, title, children }: { value: string; title?: string; children: ReactNode }) {
  return (
    <div className="border-t-2 border-ink pt-5">
      <p className="whitespace-nowrap font-display text-5xl font-semibold text-ink tnum md:text-4xl lg:text-5xl">{value}</p>
      {title && <h3 className="mt-4 text-lg font-semibold text-ink">{title}</h3>}
      <div className={`text-pretty leading-relaxed ${title ? "mt-2 text-[0.9375rem]" : "mt-3"}`}>{children}</div>
    </div>
  );
}

/** The last band of a page, "For specialists": closed panels with the method, the checks and the tables. */
export function Specialists({ title, intro, children }: { title: string; intro?: ReactNode; children: ReactNode }) {
  return (
    <div id="deep-dive" className="mt-12 scroll-mt-28 border-t border-line bg-plane">
      <Container className="py-16">
        <Eyebrow>For specialists</Eyebrow>
        <h2 className="mt-3 font-display text-3xl font-semibold text-ink sm:text-[2.125rem]">{title}</h2>
        {intro && <p className="mt-4 max-w-3xl text-[1.0625rem] leading-relaxed">{intro}</p>}
        <div className="mt-10">{children}</div>
      </Container>
    </div>
  );
}

/** One topic of the deep dive, closed until opened (or reached by its link). */
export function DeepDive({ id, title, summary, meta, children }: {
  id: string; title: string; summary: ReactNode; meta?: string; children: ReactNode;
}) {
  return (
    <details id={id} className="dd group/dd scroll-mt-28 border-t border-ink/15 last:border-b">
      <summary className="flex cursor-pointer select-none items-start gap-4 py-5 transition-colors hover:text-accent">
        <span aria-hidden="true" className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full bg-white text-accent ring-1 ring-line transition-transform group-open/dd:rotate-45">
          <svg viewBox="0 0 16 16" className="h-3.5 w-3.5"><path d="M8 3v10M3 8h10" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" /></svg>
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-lg font-semibold text-ink">{title}</span>
          <span className="mt-0.5 block text-sm leading-snug text-muted">{summary}</span>
        </span>
        {meta && <span className="mt-1.5 hidden shrink-0 text-xs text-muted sm:block">{meta}</span>}
      </summary>
      <div className="pb-12 pt-2">{children}</div>
    </details>
  );
}

/** A way on from the foot of a page. On a phone two cards stand side by side, without the note. */
export function PagerCard({ href, label, title, note, to, large = false, className = "" }: {
  href: string; label: string; title: string; note?: string; to: "back" | "up" | "on"; large?: boolean; className?: string;
}) {
  const align = to === "on" ? "items-end text-right" : to === "up" ? "items-center text-center" : "";
  return (
    <Link href={href} prefetch={false} className={`group flex flex-col rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] transition hover:ring-accent sm:p-6 ${align} ${className}`}>
      <span className="text-xs font-semibold uppercase tracking-[0.16em] text-muted">
        {to === "back" && <span aria-hidden="true">← </span>}{label}{to === "on" && <span aria-hidden="true"> →</span>}
      </span>
      <span className={`mt-1.5 font-display font-semibold leading-snug text-ink group-hover:text-accent sm:mt-2 ${large ? "text-lg sm:text-2xl" : "text-base sm:text-xl"}`}>{title}</span>
      {note && <span className="mt-1 hidden text-sm text-muted sm:block">{note}</span>}
    </Link>
  );
}

/** The previous and the next step, at the foot of a step page. */
export function StepPager({ n }: { n: number }) {
  const prev = n > 1 ? step(n - 1) : null;
  const next = n < STEPS.length ? step(n + 1) : null;
  return (
    <nav aria-label="Previous and next step" className="grid grid-cols-2 gap-3 sm:gap-4">
      {prev ? <PagerCard large to="back" href={prev.href} label={`Step ${prev.n}`} title={prev.name} note={prev.question} />
        : <PagerCard large to="back" href="/" label="Overview" title="The whole chain" />}
      {next ? <PagerCard large to="on" href={next.href} label={`Step ${next.n}`} title={next.name} note={next.question} />
        : <PagerCard large to="on" href="/methods/" label="Next" title="Methods and references" />}
    </nav>
  );
}
