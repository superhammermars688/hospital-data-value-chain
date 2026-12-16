"use client";

import { useRef, useState, type KeyboardEvent } from "react";
import { C } from "@/lib/chart";
import { bandLabel, elapsed, type Group } from "@/lib/cohort";
import { fmt } from "@/lib/format";
import { SYSTEM_SHORT } from "@/lib/glossary";
import { STEP, hoursTo } from "@/lib/pathway";

// A disease group from arrival to payment: how long the stay and the paperwork take, then every
// step with its time and the system that records it. Groups only, never one patient (D-059).

/** Whole days, so that the stay and the paperwork add up to the total that is shown. */
const wholeDays = (hours: number) => Math.round(hours / 24);

/** The stay and the paperwork after it on one time line, from the first contact to the payment. */
function TimeBar({ stay, paid }: { stay: number; paid: number }) {
  return (
    <div role="img" aria-label={`${stay} days in hospital, then ${paid - stay} days of paperwork until the claim is paid.`}>
      <div className="flex h-9 gap-[2px]">
        <span className="rounded-l-[4px]" style={{ width: `${(100 * stay) / paid}%`, background: C.s1 }} />
        <span className="grow rounded-r-[4px]" style={{ background: C.s2 }} />
      </div>
      <div className="mt-2 flex justify-between gap-6 text-sm leading-snug">
        <p><span className="font-semibold text-ink tnum">{stay} days</span> in hospital</p>
        <p className="text-right"><span className="font-semibold text-ink tnum">{paid - stay} days</span> of paperwork</p>
      </div>
    </div>
  );
}

/** Every step on one line: the median time, the step, and the systems that record it. */
function Steps({ g }: { g: Group }) {
  const steps = g.pathway.steps;
  return (
    <ol className="mt-7">
      {steps.map((s, i) => {
        const info = STEP[s.activity];
        const head = i === 0 || STEP[steps[i - 1].activity].phase !== info.phase;
        const all = s.share >= 0.995;
        const colour = info.phase === "After discharge" ? C.s2 : C.s1;
        return (
          <li key={s.activity}>
            {head && <p className={`mb-1 ml-[6.75rem] text-xs font-semibold uppercase tracking-[0.14em] text-muted ${i ? "mt-3" : ""}`}>{info.phase}</p>}
            <div className="grid grid-cols-[4.75rem_1rem_1fr] gap-x-2 sm:grid-cols-[4.75rem_1rem_1fr_auto]">
              <span className="whitespace-nowrap py-1 text-right text-sm text-ink tnum">{i === 0 ? "Start" : `+${elapsed(s.median_hours)}`}</span>
              <span className="relative flex justify-center">
                {i < steps.length - 1 && <span aria-hidden="true" className="absolute bottom-[-0.75rem] top-3 w-px bg-line" />}
                <span aria-hidden="true" className="relative mt-2 h-3 w-3 rounded-full border-2 ring-2 ring-white" style={{ borderColor: colour, background: all ? colour : "#fff" }} />
              </span>
              <span className="py-1 leading-snug">
                <span className="font-medium text-ink">{info.plain}</span>
                {!all && <span className="ml-2 whitespace-nowrap text-sm text-muted tnum">{fmt.pct(s.share, 0)} of cases</span>}
                <span className="block text-sm text-muted sm:hidden">{info.systems.map((x) => SYSTEM_SHORT[x] ?? x).join(", ")}</span>
              </span>
              <span className="hidden py-1 text-right text-sm text-muted sm:block">{info.systems.map((x) => SYSTEM_SHORT[x] ?? x).join(", ")}</span>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export default function GroupPathway({ groups, minCell }: { groups: Group[]; minCell: number }) {
  const [k, setK] = useState(0);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const g = groups[k];
  const stay = wholeDays(hoursTo(g, "Discharge")), paid = wholeDays(hoursTo(g, "Claim paid"));
  const band = [...g.age_bands].sort((a, b) => b.cases - a.cases)[0];
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const n = (k + d + groups.length) % groups.length;
    setK(n);
    tabs.current[n]?.focus();
  };
  return (
    <div>
      <div role="tablist" aria-label="Disease groups" onKeyDown={onKey} className="flex flex-wrap gap-2">
        {groups.map((x, n) => (
          <button key={x.key} ref={(el) => { tabs.current[n] = el; }} role="tab" id={`tab-${x.key}`} aria-controls={`panel-${x.key}`}
            aria-selected={n === k} tabIndex={n === k ? 0 : -1} onClick={() => setK(n)}
            className={"rounded-full px-4 py-2 text-sm font-medium ring-1 transition-colors " +
              (n === k ? "bg-navy text-white ring-navy" : "bg-white text-ink ring-line hover:ring-accent")}>
            {x.title}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${g.key}`} aria-labelledby={`tab-${g.key}`}
        className="mt-5 grid gap-8 rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8 xl:grid-cols-[20rem_1fr] xl:gap-14">
        <div>
          <p className="font-display text-5xl font-semibold text-ink tnum">{paid} days</p>
          <p className="mt-3 leading-relaxed">
            pass from the first contact to the payment in the median case. The stay itself
            takes {stay} days. The rest is paperwork: the letter, the coding, the claim.
          </p>
          <p className="mt-4 leading-relaxed">
            {fmt.int(g.cases)} cases in the year, {fmt.pct(band.share, 0)} of them aged {bandLabel(band.band).toLowerCase()}.
          </p>
          <p className="mt-4 border-l-2 border-accent/30 pl-4 text-[0.9375rem] leading-relaxed">
            <span className="font-semibold text-ink">Why a group?</span> The site shows diseases, never one person. No figure
            covers fewer than {minCell} cases.
          </p>
        </div>
        <figure className="min-w-0">
          <figcaption>
            <p className="font-semibold text-ink">From the first contact to the payment</p>
            <p className="mb-4 mt-0.5 text-sm leading-snug text-muted">Median time since the first contact, and the systems that record each step.</p>
          </figcaption>
          <TimeBar stay={stay} paid={paid} />
          <Steps g={g} />
        </figure>
      </div>
    </div>
  );
}
