import type { Metadata } from "next";
import Link from "next/link";
import GroupPathway from "@/components/GroupPathway";
import { Container, DataTable, Section, Verdict } from "@/components/ui";
import { DeepDive, Insight, PlainMethods, Specialists, StepHero, StepPager } from "@/components/story";
import { SYSTEMS } from "@/lib/chain";
import { GROUPS, MIN_CELL, bandLabel, elapsed, group } from "@/lib/cohort";
import { fmt, million } from "@/lib/format";
import { SYSTEM_SHORT } from "@/lib/glossary";
import { DEFECTS } from "@/lib/labels";
import { STEP, hoursTo } from "@/lib/pathway";
import { RepoLink } from "@/components/Repo";
import { CODE_PUBLIC, repoFile } from "@/lib/site";
import decisions from "@data/decisions.json";
import data from "@data/journeys.json";
import site from "@data/site.json";

// The page reads in four parts: what the step does, its method in plain words, the result in one
// picture (a disease group from arrival to payment), and what a hospital can do with it. The
// calibration, the systems, the hidden errors and the messages are folded at the end.

export const metadata: Metadata = {
  title: "Patients and systems",
  description: "A simulated year of a synthetic 350-bed hospital, recorded in thirteen virtual systems: four disease groups from arrival to payment, never a single patient.",
};

type System = { id: string; label: string; tables: Record<string, number> };
type Defect = { kind: string; configured: number; count: number; denominator: number; achieved: number };
type Target = { target: string; value: number; low: number; high: number; unit: string; source: string; pass: boolean; definition: string };

// Short names for the calibration targets (docs/calibration_register.md).
const TARGET: Record<string, string> = {
  inpatient_cases: "Inpatient stays", day_cases: "Day cases", ed_visits: "Emergency visits", outpatient_visits: "Clinic visits",
  alos_days: "Mean length of stay", bed_occupancy: "Ward bed occupancy", emergency_share_inpatient: "Inpatients admitted as emergencies",
  ed_admission_rate: "Emergency visits admitted", ed_median_los_hours: "Median time in the emergency department",
  or_elective_utilisation: "Elective theatre utilisation", readmission_30d: "Emergency readmission within 30 days",
  inpatient_mortality: "Deaths in hospital", winter_summer_ratio: "Winter against summer admissions",
  personnel_cost_share: "Personnel share of cost", cost_per_inpatient_case: "Cost per inpatient case",
};

function value(t: Target, x: number): string {
  if (t.unit === "share") return fmt.pct(x, 1);
  if (t.unit === "EUR") return fmt.eur(x);
  if (t.unit === "days") return `${fmt.num(x, 1)} days`;
  if (t.unit === "hours") return `${fmt.num(x, 1)} h`;
  if (t.unit === "ratio") return fmt.num(x, 2);
  return fmt.int(x);
}

/** Each target as its published range with the simulated value on it, every row on its own scale. */
function Calibration({ targets }: { targets: Target[] }) {
  return (
    <ul className="divide-y divide-line">
      {targets.map((t) => {
        const pad = (t.high - t.low) * 0.6;
        const lo = Math.max(0, t.low - pad), hi = t.high + pad;
        const x = (v: number) => `${(100 * (v - lo)) / (hi - lo)}%`;
        return (
          <li key={t.target} className="grid grid-cols-1 items-center gap-x-6 gap-y-2 py-3 sm:grid-cols-[minmax(0,15rem)_1fr_9rem]">
            <span className="text-sm leading-snug text-ink">{TARGET[t.target] ?? t.target}</span>
            <span role="img" aria-label={`${TARGET[t.target] ?? t.target}: ${value(t, t.value)}, range ${value(t, t.low)} to ${value(t, t.high)}`} className="relative block h-6">
              <span className="absolute top-1/2 h-px w-full -translate-y-1/2 bg-line" />
              <span className="absolute top-1/2 h-3 -translate-y-1/2 rounded-[3px] bg-accent-soft ring-1 ring-accent-line" style={{ left: x(t.low), width: `calc(${x(t.high)} - ${x(t.low)})` }} />
              <span className={`absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white ${t.pass ? "bg-accent" : "bg-red-600"}`} style={{ left: x(t.value) }} />
            </span>
            <span className="text-sm tnum sm:text-right">
              <span className="font-semibold text-ink">{value(t, t.value)}</span>
              <span className="block text-xs text-muted">{value(t, t.low)} – {value(t, t.high)}</span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** A table with one column per disease group. */
function ByGroup({ caption, rows }: { caption: string; rows: { label: string; cells: string[] }[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[40rem] border-collapse text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line text-left">
            <th scope="col" className="py-2 pr-4 font-semibold text-ink"><span className="sr-only">Measure</span></th>
            {GROUPS.map((g) => <th key={g.key} scope="col" className="py-2 pr-4 text-right font-semibold text-ink">{g.title}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.label} className="border-b border-line/70 last:border-0">
              <th scope="row" className="py-2 pr-4 text-left font-normal">{r.label}</th>
              {r.cells.map((c, i) => <td key={i} className="py-2 pr-4 text-right align-top tnum">{c}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function JourneyPage() {
  const systems = data.systems as unknown as System[];
  const defects = data.defects as unknown as Defect[];
  const targets = data.calibration as unknown as Target[];
  const L1 = site.layers.L1, L2 = site.layers.L2;
  const inBand = targets.filter((t) => t.pass).length;

  // The title of the result stands only while it is true of every group.
  if (GROUPS.some((g) => hoursTo(g, "Claim paid") < 2 * hoursTo(g, "Discharge"))) throw new Error("the paperwork no longer takes longer than the stay in every group: rewrite the result of the patients page");
  if (inBand !== targets.length) throw new Error("an indicator is outside its range: rewrite the findings of the patients page");

  const hip = group("hip-fracture");
  const slowest = decisions.d7.bottlenecks[0];
  if (slowest.source !== "Letter signed" || slowest.target !== "Coded") throw new Error("coding a signed letter is no longer the slowest step");

  // The four groups side by side, and the systems that send messages about them.
  const step = (g: (typeof GROUPS)[number], a: string) => g.pathway.steps.find((s) => s.activity === a);
  const compare = [
    { label: "Cases", cells: GROUPS.map((g) => fmt.int(g.cases)) },
    { label: "Age bands", cells: GROUPS.map((g) => g.age_bands.map((a) => `${bandLabel(a.band)}: ${fmt.pct(a.share, 0)}`).join(", ")) },
    { label: "Nights in hospital, median (middle half)", cells: GROUPS.map((g) => `${fmt.num(g.los_days.median, 0)} (${fmt.num(g.los_days.q1, 0)}–${fmt.num(g.los_days.q3, 0)})`) },
    { label: "Theatre or cath lab", cells: GROUPS.map((g) => fmt.pct(g.operated.share, 0)) },
    { label: "Intensive care", cells: GROUPS.map((g) => (g.icu_share === null ? `under ${MIN_CELL} cases` : fmt.pct(g.icu_share, 0))) },
    { label: "Laboratory tests per case", cells: GROUPS.map((g) => fmt.num(g.lab_tests_mean, 1)) },
    { label: "Imaging examinations per case", cells: GROUPS.map((g) => fmt.num(g.imaging_mean, 2)) },
    { label: "Discharge, median time", cells: GROUPS.map((g) => elapsed(step(g, "Discharge")!.median_hours)) },
    { label: "Claim paid, median time", cells: GROUPS.map((g) => { const s = step(g, "Claim paid"); return s ? elapsed(s.median_hours) : "–"; }) },
  ];
  const senders = [...new Set(GROUPS.flatMap((g) => g.messages.by_system.map((m) => m.system)))];
  const sent = [
    ...senders.map((s) => ({ label: SYSTEM_SHORT[s] ?? s, cells: GROUPS.map((g) => { const m = g.messages.by_system.find((x) => x.system === s); return m ? fmt.num(m.per_case, 1) : "–"; }) })),
    { label: "All systems, median case", cells: GROUPS.map((g) => `${fmt.num(g.messages.per_case_median, 0)} from ${fmt.num(g.messages.systems_median, 0)} systems`) },
  ];
  const shown = new Set(GROUPS.flatMap((g) => g.pathway.steps.map((s) => s.activity)));
  const recorded = Object.entries(STEP).filter(([a]) => shown.has(a)).map(([activity, s]) => ({ activity, ...s }));

  return (
    <>
      <StepHero n={1} does={`One year in a ${site.hospital.beds}-bed hospital is simulated, from the first patient to the last bill. ${SYSTEMS} virtual systems record it, each in its own way.`} />

      <Container>
        <PlainMethods n={1} title="A year of hospital data without one real patient"
          items={[
            {
              text: <>The computer lets a year pass, one event after the other. Patients arrive, wait for a bed or an operating
                theatre, are treated and go home. When all beds are taken, the next patient has to wait, as in a real hospital.
                How many patients come and how long they stay follows published statistics where they exist. So no real
                record is needed, and the true answer to every later question is known.</>,
              figures: [
                { value: fmt.int(L1.persons), label: "invented people" },
                { value: million(L1.events), label: "events, from a blood test to a discharge" },
                { value: million(L2.records), label: `records in ${L2.systems} systems` },
              ],
              before: "Simulations of this kind are often used to study queues and waiting in hospitals (Günal and Pidd, 2010).",
              terms: "discrete-event simulation, calibration",
            },
          ]}
          practice={<>On perfect data every method looks good. So about {fmt.int(1000 * Math.round(L2.defects / 1000))} errors of {L2.defect_kinds} kinds
            are hidden here on purpose, such as a patient registered twice or a discharge typed in late. Step 3 has to find them.</>} />

        <Section id="result" eyebrow="The result" title="The paperwork takes longer than the stay" className="pt-6">
          <GroupPathway groups={GROUPS} minCell={MIN_CELL} />
        </Section>

        <Section id="matters" eyebrow="What it shows" title="What a hospital can do with it" className="pt-6">
          <div className="grid gap-10 md:grid-cols-3">
            <Insight value={elapsed(slowest.median_hours)} title="Win time after the discharge">
              Once the letter is signed, the median case waits this long for its coding. No other common step takes longer,
              and no patient has to leave earlier to shorten it.
            </Insight>
            <Insight value={`${fmt.num(hip.messages.systems_median, 0)} systems`} title="See the whole case">
              This many send messages about a median hip fracture, and none of them sees all of it. The <Link className="text-accent underline" href="/integration/">messages</Link> of
              step 2 and the <Link className="text-accent underline" href="/platform/">data platform</Link> of step 3 put the case together.
            </Insight>
            <Insight value={`${inBand} of ${targets.length}`} title="Try a change without risk">
              All key figures, such as length of stay and bed occupancy, lie in their expected range. The model behaves like
              a hospital, so a change can be <Link className="text-accent underline" href="/decisions/d8/">tried here first</Link>.
            </Insight>
          </div>
        </Section>
      </Container>

      <Specialists title="How it is built and checked"
        intro={CODE_PUBLIC
          ? <>The methods and their references are in the <a className="text-accent underline" href={repoFile("docs/methods/L1_simulation.md")}>L1 simulation</a> and{" "}
            <a className="text-accent underline" href={repoFile("docs/methods/L2_source_systems.md")}>L2 source systems</a> documents.</>
          : <>The methods and their references are on the methods page, in the parts <Link className="text-accent underline" href="/methods/#l1">L1</Link> and{" "}
            <Link className="text-accent underline" href="/methods/#l2">L2</Link>.</>}>
        <DeepDive id="calibration" title="Is the year realistic?" meta="1 chart · 1 table"
          summary={`${inBand} of ${targets.length} indicators lie inside their target range.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            The ranges are set from published statistics where they exist (the German Federal Statistical Office, Eurostat,
            NHS England, the OECD) and are documented with their sources and reasoning in
            the <RepoLink file="docs/calibration_register.md">calibration register</RepoLink>{CODE_PUBLIC ? "" : " of the project"}.
            The dot is the simulated hospital. These figures are measured in the simulation itself, before the systems record
            it, and each has its own definition, listed below. Some therefore differ a little from the figures on the other
            pages, which come from the records: counts are scaled to a year of 365.25 days, cancelled day cases are left out,
            and theatre time includes the changeover between two operations.
          </p>
          <div className="rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8">
            <Calibration targets={targets} />
            <p className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
              <Verdict pass={inBand === targets.length} /> <span className="text-muted">Success criterion S2: every target in its range.</span>
            </p>
            <details className="group mt-4 text-sm">
              <summary className="cursor-pointer select-none text-xs font-medium text-accent hover:underline">
                <span className="group-open:hidden">Show every definition and source</span>
                <span className="hidden group-open:inline">Hide the definitions</span>
              </summary>
              <div className="mt-3">
                <DataTable<Target & Record<string, unknown>> dense caption="Calibration targets"
                  rows={targets as (Target & Record<string, unknown>)[]}
                  columns={[
                    { key: "target", label: "Indicator", render: (r) => <span className="text-sm">{TARGET[r.target] ?? r.target}<br /><span className="text-xs text-muted">{r.definition}</span></span> },
                    { key: "value", label: "Simulated", align: "right", render: (r) => value(r, r.value) },
                    { key: "range", label: "Range", align: "right", render: (r) => `${value(r, r.low)} – ${value(r, r.high)}` },
                    { key: "source", label: "Register", align: "right", render: (r) => <span className="font-mono text-xs">{r.source}</span> },
                  ]} />
              </div>
            </details>
          </div>
        </DeepDive>

        <DeepDive id="defects" title="The errors hidden in the data" meta="1 table"
          summary={`${L2.defect_kinds} kinds, ${fmt.int(L2.defects)} errors, each at a configured rate.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Real systems make mistakes. The model plants them at the rates set in the configuration and logs every one, so
            that the data-quality checks of step 3 can be scored for what they find and what they miss.
          </p>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable<Defect & Record<string, unknown>> caption="Planted errors"
              rows={defects as (Defect & Record<string, unknown>)[]}
              columns={[
                { key: "kind", label: "Error", render: (r) => DEFECTS[r.kind]?.label ?? r.kind },
                { key: "system", label: "System", render: (r) => DEFECTS[r.kind]?.system ?? "" },
                { key: "category", label: "Category", render: (r) => DEFECTS[r.kind]?.category ?? "" },
                { key: "configured", label: "Rate set", align: "right", render: (r) => fmt.pct(r.configured, 1) },
                { key: "achieved", label: "Rate reached", align: "right", render: (r) => fmt.pct(r.achieved, 2) },
                { key: "count", label: "Errors", align: "right", render: (r) => fmt.int(r.count) },
              ]} />
            <p className="mt-3 text-xs text-muted">Categories after Kahn et al. (2016): conformance, completeness, plausibility.</p>
          </div>
        </DeepDive>

        <DeepDive id="systems" title={`The ${L2.systems} systems and their tables`} meta={`${L2.tables} tables`}
          summary={`${fmt.int(L2.records)} records from November 2024 to mid-January 2026.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            A hospital has no single database. Each system has its own identifiers, code lists and clocks; the records are
            linked only through the messages of step 2 and the data platform of step 3.
          </p>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {systems.map((s) => (
              <div key={s.id} className="rounded-xl bg-white p-4 ring-1 ring-black/[0.06]">
                <p className="font-medium text-ink">{s.label}</p>
                <ul className="mt-2 space-y-0.5 text-xs text-muted">
                  {Object.entries(s.tables).map(([t, n]) => (
                    <li key={t} className="flex justify-between gap-2"><span className="font-mono">{t}</span><span className="tnum">{fmt.int(n)}</span></li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </DeepDive>

        <DeepDive id="messages" title="Which system records a step, and what it sends" meta="2 tables"
          summary="The steps of a case with their HL7 or FHIR message, and the messages per case by sending system.">
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable dense caption="Steps, systems and messages" rows={recorded} columns={[
              { key: "plain", label: "Step" },
              { key: "systems", label: "Recorded in", render: (r) => r.systems.map((x) => SYSTEM_SHORT[x] ?? x).join(", ") },
              { key: "messages", label: "Message", render: (r) => (r.messages ? <span className="font-mono text-xs">{r.messages.join(", ")}</span> : "–") },
            ]} />
          </div>
          <div className="mt-6 rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <h3 className="mb-2 font-semibold text-ink">Messages per case, by sending system</h3>
            <ByGroup caption="Messages per case by sending system and disease group" rows={sent} />
            <p className="mt-3 text-xs text-muted">Over the stay and the emergency visit before it.</p>
          </div>
        </DeepDive>

        <DeepDive id="compare" title="The four groups side by side" meta="1 table"
          summary="Age, stay, procedures, tests and the time to payment.">
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <ByGroup caption="The four disease groups compared" rows={compare} />
            <p className="mt-3 text-xs text-muted">
              Times run from the first event of the case: arrival in the emergency department for the emergency groups,
              admission for the others. Theatre or cath lab counts any procedure room.
            </p>
          </div>
        </DeepDive>

        <DeepDive id="groups" title="How the groups and their pathways are built" meta="method"
          summary="Group definitions, the event log, medians and the rule of ten.">
          <div className="max-w-3xl space-y-3 text-sm leading-relaxed">
            <p>
              <span className="font-medium text-ink">Groups.</span> A group is the inpatient stays discharged in {site.period.year} with a
              coded principal diagnosis (ICD-10) and a kind of admission, as the data platform holds them after coding:
              {" "}{GROUPS.map((g) => `${g.title.toLowerCase()} (${g.definition.match(/ICD-10 \w+/)![0]})`).join(", ")}.
            </p>
            <p>
              <span className="font-medium text-ink">Pathway.</span> The steps come from the event log of process mining
              (<Link className="text-accent underline" href="/decisions/d7/">question D7</Link>), built from the platform’s tables: arrival and
              triage in the emergency department, admission, each move to a unit, procedures and imaging, discharge, the
              letter, coding and the claim. For each step the page shows the share of cases that had it and the median time
              from the first event of the case. A step of fewer than {MIN_CELL} cases is left out.
            </p>
            <p>
              <span className="font-medium text-ink">Systems and messages.</span> The messages counted are those the integration
              engine stored for the stay and for the emergency visit before it, by the system that sent them. Which system
              records a step follows the source-system design of layer L2; the messages, the interface design of layer L3.
            </p>
            <p>
              <span className="font-medium text-ink">Groups, not people.</span> The site shows no single patient: every count covers
              at least {MIN_CELL} cases, smaller categories are merged, and no record number, date of birth or time of a single
              stay leaves the platform{CODE_PUBLIC && <> (decision D-059 in <a className="text-accent underline" href={repoFile("docs/decisions.md")}>the design decisions</a>)</>}.
              A system that sent messages for fewer than {MIN_CELL} cases of a group is left out, like the rare steps.
            </p>
          </div>
        </DeepDive>
      </Specialists>

      <Container className="pt-16">
        <StepPager n={1} />
      </Container>
    </>
  );
}
