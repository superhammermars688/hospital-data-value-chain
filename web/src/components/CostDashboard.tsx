"use client";

import { useState, type ReactNode } from "react";
import { C } from "@/lib/chart";
import { fmt } from "@/lib/format";
import type { CaseBar, Disease, LevelDots } from "@/lib/cost";

// The DRG cost dashboard, drawn as plain HTML: three charts that answer three questions. The
// Tableau workbook (bi/dashboards/drg_cost_analysis/) shows the same views of the same data.
// Pointing at a disease highlights it in all three.

/** One colour per area of the hospital; neighbours in this order stay apart for colour-blind readers. */
export const AREA_COLOR: Record<string, string> = {
  Ward: C.s1, Theatre: C.s3, "Theatre and anaesthesia": C.s3, "Intensive care": C.s2, "Heart catheter lab": C.s7,
  "Delivery suite": C.s5, "Diagnostics and therapy": C.s6, "Emergency department": C.s4, Other: C.greyLight,
};
/** Light to dark: no, some, major complications. */
const LEVEL_COLOR: Record<string, string> = { None: "#9dc8f7", Some: "#338ced", Major: "#0f4a96" };
const LEVEL_LABEL: Record<string, string> = { None: "No complications", Some: "Some", Major: "Major" };

function Head({ n, title, sub, children }: { n: number; title: string; sub: string; children?: ReactNode }) {
  return (
    <div className="pb-4">
      <h3 className="flex items-baseline gap-2 font-semibold leading-snug text-ink">
        <span aria-hidden="true" className="text-accent tnum">{n}</span>{title}
      </h3>
      <p className="mt-0.5 text-sm leading-snug text-muted">{sub}</p>
      {children}
    </div>
  );
}

function Keys({ items }: { items: { label: string; color: string; round?: boolean }[] }) {
  return (
    <ul className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-body">
      {items.map((k) => (
        <li key={k.label} className="flex items-center gap-1.5">
          <span aria-hidden="true" className={`h-2.5 w-2.5 ${k.round ? "rounded-full" : "rounded-sm"}`} style={{ background: k.color }} />{k.label}
        </li>
      ))}
    </ul>
  );
}

function Axis({ min = 0, max, step }: { min?: number; max: number; step: number }) {
  const ticks = Array.from({ length: Math.floor((max - min) / step) + 1 }, (_, i) => min + i * step);
  return (
    <div aria-hidden="true" className="relative h-5 border-t border-line text-xs text-muted">
      {ticks.map((t, i) => (
        <span key={t} className={`absolute pt-1 tnum ${i % 2 ? "max-sm:hidden" : ""} ${t === min ? "" : t === max ? "-translate-x-full" : "-translate-x-1/2"}`} style={{ left: `${(100 * (t - min)) / (max - min)}%` }}>
          {t === 0 ? "€0" : `€${fmt.int(t / 1000)}k`}
        </span>
      ))}
    </div>
  );
}

const NAME = "line-clamp-2 text-sm leading-tight text-ink";

export default function CostDashboard({ diseases, cases, levels, half, groups, wide = false }: {
  diseases: Disease[]; cases: CaseBar[]; levels: LevelDots[]; half: number; groups: number;
  /** Three charts in one row (the overview) instead of two above one (the cost page). */
  wide?: boolean;
}) {
  const [active, setActive] = useState<string | null>(null);
  const row = (key: string) => ({
    onMouseEnter: () => setActive(key), onMouseLeave: () => setActive(null),
    "data-dim": active !== null && active !== key ? "" : undefined,
  });
  const dim = "transition-opacity data-[dim]:opacity-30";
  const n = diseases.length;
  const maxTotal = diseases[0].cost_full;
  const maxCase = Math.ceil(Math.max(...cases.map((c) => c.mean)) / 5000) * 5000;
  // The dots compare positions, not lengths, so their scale starts near the lowest mean.
  const means = levels.flatMap((d) => d.levels.map((l) => l.mean));
  const lo3 = Math.floor(Math.min(...means) / 2000) * 2000, hi3 = Math.ceil(Math.max(...means) / 2000) * 2000;
  const used = Object.keys(AREA_COLOR).filter((a) => cases.some((c) => c.parts.some((p) => p.area === a)));
  const x = (v: number) => `${(100 * v) / maxCase}%`;
  const x3 = (v: number) => `${(100 * (v - lo3)) / (hi3 - lo3)}%`;
  const line = wide ? "h-8" : "h-9";
  const names3 = wide ? "grid-cols-[11.25rem_1fr] xl:grid-cols-[12.5rem_1fr]" : "grid-cols-[9.5rem_1fr] sm:grid-cols-[15rem_1fr]";
  // From lg up the charts of a row share their lines, so a disease sits at the same height in each.
  const span = { gridRow: `span ${n + 2}` };
  const part = "lg:grid lg:grid-rows-subgrid";

  const spread = (
    <section aria-label="Why the same disease varies" className={wide ? `hidden ${part}` : ""} style={wide ? span : undefined}>
      <Head n={3} title="Why the same disease varies" sub={wide ? "Mean cost of one case, by complications" : "Mean cost of one case, by level of complications"}>
        <Keys items={Object.entries(LEVEL_COLOR).map(([k, color]) => ({ label: LEVEL_LABEL[k], color, round: true }))} />
      </Head>
      <ul className={wide ? "contents" : ""}>
        {levels.map((d) => {
          const lo = d.levels[0].mean, hi = d.levels[d.levels.length - 1].mean;
          return (
            <li key={d.key} {...row(d.key)} className={`grid ${line} ${names3} items-center gap-4 ${dim}`}>
              <span className={NAME} title={d.disease}>{d.disease}</span>
              <span className={`relative h-full ${wide ? "" : "sm:mx-16"}`} role="img"
                aria-label={d.levels.map((l) => `${LEVEL_LABEL[l.level]}: ${fmt.eur(l.mean)}, ${fmt.int(l.cases)} cases`).join("; ")}>
                <span className="absolute top-1/2 h-[3px] -translate-y-1/2 rounded bg-line" style={{ left: x3(lo), width: `calc(${x3(hi)} - ${x3(lo)})` }} />
                {d.levels.map((l) => (
                  <span key={l.level} title={`${d.disease}, complications: ${l.level.toLowerCase()}. ${fmt.eur(l.mean)} per case, ${fmt.int(l.cases)} cases, ${fmt.num(l.days, 1)} days`}
                    className="absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white"
                    style={{ left: x3(l.mean), background: LEVEL_COLOR[l.level] }} />
                ))}
                {!wide && (
                  <>
                    <span className="absolute top-1/2 hidden -translate-y-1/2 -translate-x-full pr-3 text-sm text-muted tnum sm:block" style={{ left: x3(lo) }}>{fmt.eur(lo)}</span>
                    <span className="absolute top-1/2 hidden -translate-y-1/2 pl-3 text-sm font-medium text-ink tnum sm:block" style={{ left: x3(hi) }}>{fmt.eur(hi)}</span>
                  </>
                )}
              </span>
            </li>
          );
        })}
      </ul>
      <div className={`grid ${names3} gap-4`}><span /><div className={wide ? "" : "sm:mx-16"}><Axis min={lo3} max={hi3} step={wide ? 4000 : 2000} /></div></div>
    </section>
  );

  return (
    <div className="text-left">
      <div className={`flex flex-col gap-10 lg:grid lg:gap-x-10 lg:gap-y-0 ${wide ? "lg:grid-cols-[1.1fr_0.9fr_1.15fr]" : "lg:grid-cols-[1.1fr_1fr]"}`}>
        <section aria-label="Where the cost goes" className={part} style={span}>
          <Head n={1} title="Where the cost goes"
            sub={n === half ? `Cost of the year. These ${half} of ${groups} disease groups make up half of it` : "Cost of the year, the largest disease groups"} />
          <ul className="lg:contents">
            {diseases.map((d) => (
              <li key={d.base_drg} {...row(d.base_drg)} title={`${d.disease}: ${fmt.int(d.cases)} cases, ${fmt.eur(d.mean_cost_full)} each on average, ${fmt.num(d.mean_los_days, 1)} days in hospital`}
                className={`grid ${line} grid-cols-[9.5rem_1fr] items-center gap-3 sm:grid-cols-[15rem_1fr] ${wide ? "lg:grid-cols-[9rem_1fr] xl:grid-cols-[11.75rem_1fr]" : ""} ${dim}`}>
                <span className={NAME}>{d.disease}</span>
                <span className="relative mr-14 block h-5">
                  <span className="absolute inset-y-0 left-0 rounded-r-[4px] bg-accent" style={{ width: `${(100 * d.cost_full) / maxTotal}%` }} />
                  <span className="absolute pl-2 text-sm font-medium text-ink tnum" style={{ left: `${(100 * d.cost_full) / maxTotal}%` }}>{fmt.eurM(d.cost_full)}</span>
                </span>
              </li>
            ))}
          </ul>
          <span aria-hidden="true" />
        </section>

        <section aria-label="What one case is made of" className={wide ? `hidden ${part}` : part} style={span}>
          <Head n={2} title="What one case is made of" sub={wide ? "Mean cost of one case" : "Mean cost of one case, by area of the hospital"}>
            <Keys items={used.map((a) => ({ label: a, color: AREA_COLOR[a] }))} />
          </Head>
          <ul className="lg:contents">
            {cases.map((c) => (
              <li key={c.key} {...row(c.key)} className={`grid ${line} grid-cols-[9.5rem_1fr] items-center gap-3 sm:grid-cols-[15rem_1fr] lg:block lg:content-center ${dim}`}>
                <span className={`${NAME} lg:sr-only`}>{c.disease}</span>
                <span className={`relative flex h-5 items-center gap-px ${wide ? "" : "mr-16"}`} role="img"
                  aria-label={`${fmt.eur(c.mean)} per case: ${c.parts.map((p) => `${p.area} ${fmt.pct(p.share, 0)}`).join(", ")}`}>
                  {c.parts.map((p) => (
                    <span key={p.area} title={`${c.disease}, ${p.area.toLowerCase()}: ${fmt.eur(p.mean)} of ${fmt.eur(c.mean)} per case (${fmt.pct(p.share, 0)})`}
                      className="h-full shrink-0 last:rounded-r-[4px]" style={{ width: x(p.mean), background: AREA_COLOR[p.area] }} />
                  ))}
                  {!wide && <span className="pl-2 text-sm font-medium text-ink tnum">{fmt.eur(c.mean)}</span>}
                </span>
              </li>
            ))}
          </ul>
          <div className="grid grid-cols-[9.5rem_1fr] gap-3 sm:grid-cols-[15rem_1fr] lg:block">
            <span className="lg:hidden" /><div className={wide ? "" : "mr-16"}><Axis max={maxCase} step={5000} /></div>
          </div>
        </section>
        {wide && spread}
      </div>
      {!wide && <div className="mt-12">{spread}</div>}
    </div>
  );
}
