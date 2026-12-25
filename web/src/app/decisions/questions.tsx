import type { ReactNode } from "react";
import Link from "next/link";
import { BarChart, DotWhisker, FlowGraph, GroupedBars, LineChart, type FlowEdge, type FlowNode } from "@/components/charts/Charts";
import { ForecastExplorer, ParetoExplorer, ScenarioExplorer, UnitBeds, type BacktestRow, type BedRow, type EvalRow,
  type FrontRow, type ScenarioRow, type Setting } from "@/components/DecisionExplorers";
import { Callout, ChartCard, DataTable, Legend, Sparkline, StatGrid, StatTile, Verdict } from "@/components/ui";
import { C } from "@/lib/chart";
import { elapsed } from "@/lib/cohort";
import { FORECAST, LAST_FORECAST, MODEL_GAP, OVERTIME, WAIT_OPTIONS } from "@/lib/decisions";
import { date, fmt, month, words } from "@/lib/format";
import { DEPARTMENTS, SPECIALTIES } from "@/lib/labels";
import { MEASURES } from "@/lib/scenarios";
import { dashboard } from "@/lib/dashboards";
import { RepoLink } from "@/components/Repo";
import { CODE_PUBLIC, repoFile } from "@/lib/site";
import cost from "@data/cost.json";
import data from "@data/decisions.json";
import site from "@data/site.json";
import { ForecastPicture, RemindersPicture, WaitPicture } from "./pictures";

type Indicator = { indicator: string; indicator_name: string; unit: string; value: number; cases: number };
/** What the count behind each key figure counts (marts.mart_kpi_month); "cases" where not listed. */
const COUNTED: Record<string, string> = {
  inpatient_discharges: "discharges", average_length_of_stay: "discharges", bed_occupancy: "patient days",
  emergency_visits: "visits", case_mix_index: "coded cases", readmission_rate_30d: "discharges",
  median_wait_days: "elective admissions", outpatient_no_show_rate: "appointments",
  theatre_minutes_per_case: "operations", theatre_utilisation: "planned operations", cost_per_drg_case: "DRG cases",
};
type Monthly = { period: string; indicator: string; value: number | null };

function show(unit: string, x: number): string {
  switch (unit) {
    case "share": return fmt.pct(x, 1);
    case "days": return `${fmt.num(x, 1)} days`;
    case "cost weight per case": return fmt.num(x, 3);
    case "euro per case": return fmt.eur(x);
    case "minutes": return `${fmt.int(x)} min`;
    default: return fmt.int(x);
  }
}

// Positions of the activities on the process map (left to right through a stay).
const POS: Record<string, [number, number]> = {
  "ED arrival": [0, 80], Triage: [90, 80], Admission: [190, 160], "Day care": [190, 281], "Delivery suite": [300, 20],
  Theatre: [320, 100], "Cath lab": [320, 221], Endoscopy: [320, 291], ICU: [440, 60], Ward: [470, 160], Imaging: [560, 241],
  Discharge: [650, 160], "Letter signed": [750, 160], Coded: [840, 100], "Claim submitted": [920, 160],
  "Claim paid": [1010, 120], "Claim refused": [1010, 221],
};

const PATHWAY: Record<string, string> = { birth: "Birth", "day case": "Day case", "elective admission": "Elective admission", "emergency admission": "Emergency admission" };

// ----------------------------------------------------------------------------- data shared by the questions

const d1 = data.d1, d2 = data.d2, d3 = data.d3, d4 = data.d4, d5 = data.d5, d6 = data.d6, d7 = data.d7, d8 = data.d8;
const indicators = d1.indicators as Indicator[];
const L5 = site.layers.L5;
const monthly = d1.monthly as Monthly[];

// D2
const b = d2.budget;
const bridge = [
  { name: "More care than planned", value: b.volume, note: "activity above plan, at planned cost (volume variance)" },
  { name: "Higher spending", value: b.spending, note: "personnel, materials and services against the budget for the care really given (spending variance)" },
  { name: "Total", value: b.total, note: "actual minus budget", color: C.ink },
];

// D4
const unitNames = Object.fromEntries((cost.capacity as { cost_centre_code: string; cost_centre_name: string }[])
  .map((c) => [c.cost_centre_code, c.cost_centre_name]));
const days = ["Mon", "Tue", "Wed", "Thu", "Fri"];
const sched = d4.schedule as { specialty: string; weekday: string; current_sessions: number; optimised_sessions: number }[];
const specs = d4.specialties as string[];

const unitPeaks = d4.units_result as unknown as { unit: string; beds: number; occupancy_peak_current: number; occupancy_peak_optimised: number }[];

const same30 = (d5.shortest_wait_by_sessions as unknown as FrontRow[]).find((r) => r.sessions === d5.current.sessions);

// D6
const m6 = d6.monthly as { group: string; period: string; appointments: number; missed: number; missed_rate: number }[];
const clinicNames = (d6.programme.clinics as string[]).map((c) => DEPARTMENTS[c].toLowerCase());
type Check = { indicator: string; unit: string; effect: number; ci_low: number; ci_high: number; treated_pre_mean: number };
const CHECKS: Record<string, string> = {
  days_from_booking_to_appointment: "Days from booking to appointment",
  missed_rate_older_patients: `Appointments missed, patients from ${d6.older_from_age} years`,
  missed_rate_younger_patients: `Appointments missed, patients under ${d6.older_from_age}`,
};
const es = (d6.event_study as { rel_month: number; month: string; effect: number; ci_low: number | null; ci_high: number | null; reference: boolean }[]);
/** Months before the start whose own interval leaves out zero. */
const standOut = es.filter((r) => r.rel_month < 0 && !r.reference && ((r.ci_low ?? 0) > 0 || (r.ci_high ?? 0) < 0));
const estimates = (d6.estimates as { method: string; effect: number; ci_low: number | null; ci_high: number | null }[])
  .map((e) => ({ name: e.method[0].toUpperCase() + e.method.slice(1), value: e.effect, lo: e.ci_low, hi: e.ci_high, muted: e.method.startsWith("planted") }));

// D7
const dfg = d7.dfg as FlowEdge[] & { stage: string }[];
const nodeCases = new Map<string, number>();
for (const e of dfg) nodeCases.set(e.target, (nodeCases.get(e.target) ?? 0) + e.cases);
const flowNodes: FlowNode[] = Object.entries(POS).map(([id, [x, y]]) => ({ id, x, y, cases: nodeCases.get(id) ?? d7.cases_by_pathway["emergency admission"] }));
const variants = (d7.variants as { pathway: string; variant: string; cases: number; share_of_pathway: number; rank: number }[]).filter((v) => v.rank <= 3);
const bottlenecks = (d7.bottlenecks as { source: string; target: string; median_hours: number; p90_hours: number; cases: number; stage: string }[])
  .filter((x) => x.median_hours >= 24)
  .map((x) => ({ name: `${x.source} → ${x.target}`.replace("Claim submitted", "Claim sent"), value: x.median_hours / 24, color: x.stage === "administration" ? C.s2 : C.s1,
    note: `one in ten takes over ${fmt.num(x.p90_hours / 24, 0)} days; ${fmt.int(x.cases)} cases` }));

// D8
const scen = d8.scenarios as { key: string; label: string }[];
const srows = d8.summary as ScenarioRow[];
// What the queueing formula predicts for the fuller booking, in days.
const fullerFormula = (d8.d5_check as { scenario: string; d5_predicted_wait_d: number | null }[]).find((r) => r.scenario === "booking_fill_95")!.d5_predicted_wait_d!;

/** One folded panel: its title, a line that says what is in it, and the detail. */
export type Panel = { id: string; title: string; summary: string; meta?: string; body: ReactNode };
/** One picture that shows the answer, and everything else folded below it. A wide picture stands above the method, not beside it. */
export type Question = { picture: ReactNode; wide?: boolean; more: Panel[] };

// D1
const DASHBOARD = dashboard("beds");
const MONTHS = monthly.filter((m) => m.indicator === "bed_occupancy").map((m) => m.period).sort();
const beds = d1.beds;
/** A share of beds that the dashboard colours: 85% or more, in whole percent as it is shown. */
const crowded = (x: number) => Math.round(100 * x) >= Math.round(100 * beds.tight);
const fullest = beds.by_department.find((r) => r.department === beds.fullest)!;
if (fullest.months.filter(crowded).length !== beds.tight_months) throw new Error("the table and the sentence of D1 disagree on the crowded months");

export function q1(): Question {
  return {
    wide: true,
    picture: <>
      {/* The part of the dashboard that answers the question; its title says what the page has just said, its forecast is D3. */}
      <div className="overflow-hidden rounded-2xl bg-white p-2 shadow-lg ring-1 ring-black/[0.06]">
        <div className="overflow-x-auto" tabIndex={0} role="group" aria-label="Picture of the dashboard">
          <Link href="/dashboards/#beds" prefetch={false} aria-label="Go to the Tableau dashboard about beds" className="block min-w-[54rem] lg:min-w-0">
            <img src={DASHBOARD.picture} width={2100} height={1500} decoding="async" className="h-auto w-full object-cover"
              style={{ aspectRatio: "2100 / 854", objectPosition: "0 18.9%" }}
              alt={`Tableau dashboard "Operations overview: when and where the beds run short". Five key figures; the share of beds in use by month, with ${beds.short_months.map((m) => m.month).join(" and ")} at 90% or more; and the same share by department and month, with ${beds.fullest.toLowerCase()} at 85% or more in ${words(beds.tight_months)} months. The numbers are in the first panel below.`} />
          </Link>
        </div>
      </div>
      <p className="mt-2 text-xs leading-relaxed text-muted sm:hidden">Swipe sideways to see the whole picture.</p>
      <p className="mt-2.5 text-sm leading-relaxed text-muted">
        Part of a Tableau dashboard. Open it on the page about
        the <Link className="text-accent underline" href="/dashboards/#beds">Tableau dashboards</Link> and click a department: the
        figures change to this department.
      </p>
    </>,
    more: [
      {
        id: "figures", title: "All figures, by department and by month", meta: "11 figures · 2 tables",
        summary: "The eleven key figures of the hospital, the same by department, and the beds in use by month.",
        body: <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {indicators.map((k) => {
              const series = monthly.filter((m) => m.indicator === k.indicator).sort((a, c) => a.period.localeCompare(c.period));
              const vals = series.map((m) => m.value).filter((v): v is number => v !== null);
              return (
                <div key={k.indicator} className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06]">
                  <p className="text-sm text-muted">{k.indicator_name}</p>
                  <div className="mt-1 flex flex-wrap items-end justify-between gap-x-3 gap-y-2">
                    <p className="whitespace-nowrap font-display text-3xl font-semibold text-ink tnum">{show(k.unit, k.value)}</p>
                    <Sparkline values={vals} width={88} height={30} label={`${k.indicator_name} by month in ${site.period.year}`} />
                  </div>
                  <p className="mt-1 text-xs text-muted">{site.period.year}, by month · {fmt.int(k.cases)} {COUNTED[k.indicator] ?? "cases"}</p>
                </div>
              );
            })}
          </div>
          <p className="mt-3 max-w-3xl text-xs leading-relaxed text-muted">
            The cost per DRG case follows the German handbook (InEK) and leaves out depreciation; with
            it, as on the page of <Link className="text-accent underline" href="/cost/">step 4</Link>, a case costs {fmt.eur(L5.cost_full / L5.drg_cases)}.
          </p>
          <div className="mt-6 rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable dense caption="Key figures by department" rows={d1.by_department as Record<string, number | string | null>[]} columns={[
              { key: "department", label: "Department", render: (r) => DEPARTMENTS[String(r.department)] ?? String(r.department) },
              { key: "inpatient_discharges", label: "Discharges", align: "right", render: (r) => (r.inpatient_discharges === null ? "–" : fmt.int(Number(r.inpatient_discharges))) },
              { key: "average_length_of_stay", label: "Stay", align: "right", render: (r) => (r.average_length_of_stay === null ? "–" : fmt.num(Number(r.average_length_of_stay), 1)) },
              { key: "bed_occupancy", label: "Occupancy", align: "right", render: (r) => (r.bed_occupancy === null ? "–" : fmt.pct(Number(r.bed_occupancy), 1)) },
              { key: "case_mix_index", label: "CMI", align: "right", render: (r) => (r.case_mix_index === null ? "–" : fmt.num(Number(r.case_mix_index), 3)) },
              { key: "readmission_rate_30d", label: "Readmission", align: "right", render: (r) => (r.readmission_rate_30d === null ? "–" : fmt.pct(Number(r.readmission_rate_30d), 1)) },
              { key: "cost_per_drg_case", label: "Cost per case", align: "right", render: (r) => (r.cost_per_drg_case === null ? "–" : fmt.eur(Number(r.cost_per_drg_case))) },
            ]} />
          </div>
          <div className="mt-6 rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable dense caption="Share of the beds in use at midnight, by department and month" rows={beds.by_department} columns={[
              { key: "department", label: "Beds in use" },
              ...MONTHS.map((m, i) => ({
                key: m, label: month(m).slice(0, 3), align: "right" as const,
                render: (r: (typeof beds.by_department)[number]) => <span className={crowded(r.months[i]) ? "font-semibold text-ink" : ""}>{fmt.pct(r.months[i], 0)}</span>,
              })),
              { key: "year", label: "Year", align: "right", render: (r) => fmt.pct(r.year, 0) },
            ]} />
            <p className="mt-3 text-xs text-muted">Bold: {fmt.pct(beds.tight, 0)} of the beds or more.</p>
          </div>
        </>,
      },
      {
        id: "method", title: "The method in detail",
        summary: "One metric dictionary, and no figure on fewer than 10 cases.",
        body: <>
          <p className="max-w-3xl text-sm leading-relaxed">
            The <RepoLink file="bi/metrics.yaml">metric dictionary</RepoLink> defines{" "}
            {d1.metrics} figures, each with its name, formula, source and unit. The website, the dashboards and the reports
            read the same tables of the data platform. {words(indicators.length, true)} of them are shown here, for the hospital and
            every department, by month and year. A cell with fewer than 10 cases would lose its value (statistical disclosure
            control); at this hospital’s size {d1.suppressed_cells} of {fmt.int(d1.cells)} cells are that small.
          </p>
          <p className="mt-4 max-w-3xl text-sm leading-relaxed">
            The levels of {fmt.pct(beds.tight, 0)} and {fmt.pct(beds.short, 0)} come from a simulation of 200 hospital beds for
            emergency patients (Bagust, Place and Posnett, 1999): the risk of having no free bed is small below an average
            of {fmt.pct(beds.tight, 0)}, and above {fmt.pct(beds.short, 0)} shortages come regularly. The study looked at the average
            over a long time. For one month or one department the levels are therefore a guide, not a limit.
          </p>
        </>,
      },
    ],
  };
}

export function q2(): Question {
  return {
    picture: <>
      <ChartCard title="From budget to actual"
        note={`Budget ${fmt.eurM(b.budget, 2)}, actual ${fmt.eurM(b.actual, 2)}. Positive: cost above plan.`}
        source="Budget and accounts of the hospital, by cost centre and account."
        table={<DataTable dense caption="Budget variance" rows={bridge} columns={[
          { key: "name", label: "Component" }, { key: "note", label: "Meaning", render: (r) => <span className="text-xs">{r.note}</span> },
          { key: "value", label: "EUR", align: "right", render: (r) => fmt.signedEur(r.value) },
        ]} />}>
        <BarChart data={bridge} v="eurK" label="Bar chart of the budget variance split into volume and spending." />
      </ChartCard>
    </>,
    more: [
      {
        id: "method", title: "The method in detail",
        summary: "A flexible budget separates more care from dearer care.",
        body: <>
          <p className="max-w-3xl text-sm leading-relaxed">
            The budget {d2.budget.version} was planned before the year with the hospital’s own model. Actual cost came
            in {fmt.eur(b.total)} above it ({fmt.signedPct(b.total / b.budget, 2)}). A flexible budget scales each variable
            line to the activity that really happened, which splits the variance into volume and spending (Horngren, Datar
            and Rajan, 2015).
          </p>
        </>,
      },
      {
        id: "variances", title: "The largest differences in spending", meta: "1 table",
        summary: "Where a controller would look first.",
        body: <>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">Negative: less spent than the activity justified.</p>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable dense caption="Largest spending variances" rows={d2.largest_spending_variances as Record<string, string | number>[]} columns={[
              { key: "cost_centre_name", label: "Cost centre" },
              { key: "account_label", label: "Account", render: (r) => <>{String(r.account_label)} <span className="font-mono text-xs text-muted">{String(r.account)}</span></> },
              { key: "cost_behaviour", label: "Behaviour" },
              { key: "budget", label: "Budget", align: "right", render: (r) => fmt.eur(Number(r.budget)) },
              { key: "actual", label: "Actual", align: "right", render: (r) => fmt.eur(Number(r.actual)) },
              { key: "spending", label: "Spending variance", align: "right", render: (r) => fmt.signedEur(Number(r.spending)) },
            ]} />
          </div>
        </>,
      },
    ],
  };
}

export function q3(): Question {
  return {
    picture: <>
      <ChartCard title="Emergency visits per day, forecast and actual"
        note={`A forecast for the four weeks from ${date(FORECAST.origin)}, made from the days before. It is the latest of ${FORECAST.tests} tests. The dates on the axis are Mondays.`}
        source="The expected range is the 95% interval of the forecast."
        table={<DataTable dense caption="Emergency visits by day" rows={LAST_FORECAST} columns={[
          { key: "date", label: "Day", render: (r) => date(r.date) },
          { key: "sarimax", label: "Forecast", align: "right", render: (r) => fmt.int(r.sarimax) },
          { key: "range", label: "Expected range", align: "right", render: (r) => `${fmt.int(r.sarimax_lo95)} to ${fmt.int(r.sarimax_hi95)}` },
          { key: "actual", label: "Really came", align: "right", render: (r) => fmt.int(r.actual) },
        ]} />}>
        <ForecastPicture />
      </ChartCard>
    </>,
    more: [
      {
        id: "method", title: "The method in detail",
        summary: "Three methods, tested on six forecasts of four weeks.",
        body: <>
          <p className="max-w-3xl text-sm leading-relaxed">
            Four weeks ahead, day by day: the horizon for staff rosters. Three methods, tested on six rolling origins, the first
            on {date(d3.origins[0])}, each with the days before it as data: the seasonal naive benchmark (next Monday as last Monday), SARIMAX with a weekly season, a
            yearly cycle and public holidays (Hyndman and Athanasopoulos, 2021), and a temporal convolutional network (Bai,
            Kolter and Koltun, 2018). The score is the mean absolute scaled error: below 1 beats the benchmark.
          </p>
        </>,
      },
      {
        id: "compare", title: "Every test, every method", meta: "1 chart",
        summary: "Choose the series and the first day of the forecast.",
        body: <>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <ForecastExplorer rows={d3.backtest as unknown as BacktestRow[]} evaluation={d3.evaluation as unknown as EvalRow[]} origins={d3.origins as string[]} />
          </div>
        </>,
      },
      {
        id: "accuracy", title: "Why the simpler method wins", meta: "1 table",
        summary: "SARIMAX beats the neural network on both series.",
        body: <>
          <div className="grid gap-6 lg:grid-cols-[1fr_24rem] lg:items-start">
            <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
              <DataTable caption="Forecast accuracy over six origins" rows={d3.summary as { series: string; model: string; mae: number; mase: number; bias: number; coverage_80: number | null; coverage_95: number | null }[]} columns={[
                { key: "series", label: "Series", render: (r) => (r.series === "ed_visits" ? "ED visits" : "Emergency admissions") },
                { key: "model", label: "Model", render: (r) => <span className={(d3.best_by_mase as Record<string, string>)[r.series] === r.model ? "font-semibold text-ink" : ""}>{r.model}</span> },
                { key: "mase", label: "MASE", align: "right", render: (r) => fmt.num(r.mase, 3) },
                { key: "mae", label: "MAE", align: "right", render: (r) => fmt.num(r.mae, 1) },
                { key: "bias", label: "Bias", align: "right", render: (r) => fmt.signed(r.bias, 1) },
                { key: "coverage_80", label: "80% / 95% coverage", align: "right", render: (r) => (r.coverage_80 === null ? "–" : `${fmt.pct(r.coverage_80, 0)} / ${fmt.pct(r.coverage_95 ?? 0, 0)}`) },
              ]} />
            </div>
            <Callout title="Why the network loses">
              SARIMAX wins on both series and its intervals cover what they promise. With about 400 days of history there are
              few independent training windows, and the series is close to what SARIMAX assumes: a weekly pattern, a smooth
              yearly cycle, Poisson-like noise. In the M4 competition, too, pure machine-learning methods did not beat the
              statistical benchmarks (Makridakis et al., 2018). For staffing, the useful output is the upper 95% bound.
            </Callout>
          </div>
        </>,
      },
    ],
  };
}

export function q4(): Question {
  return {
    picture: <>
      <ChartCard title="Beds in use on the busiest weekday, per unit"
        note="As a share of the unit’s beds. The two bars of a unit are almost the same: the schedule is not what fills the beds."
        source="Patients at midnight, mean of the busiest weekday, calculated for each schedule."
        table={<DataTable dense caption="Beds in use on the busiest weekday" rows={unitPeaks} columns={[
          { key: "unit", label: "Unit", render: (r) => unitNames[r.unit] ?? r.unit },
          { key: "beds", label: "Beds", align: "right" },
          { key: "now", label: "Today’s schedule", align: "right", render: (r) => fmt.pct(r.occupancy_peak_current, 1) },
          { key: "best", label: "Best schedule", align: "right", render: (r) => fmt.pct(r.occupancy_peak_optimised, 1) },
        ]} />}>
        <Legend items={[{ label: "Today’s schedule", color: C.s1 }, { label: "Best schedule", color: C.s2 }]} />
        <div className="mt-2">
          <GroupedBars horizontal v="pct0" height={460} categories={unitPeaks.map((u) => unitNames[u.unit] ?? u.unit)}
            series={[
              { name: "Today’s schedule", color: C.s1, values: unitPeaks.map((u) => u.occupancy_peak_current) },
              { name: "Best schedule", color: C.s2, values: unitPeaks.map((u) => u.occupancy_peak_optimised) },
            ]}
            label="Grouped bar chart of the share of beds in use on the busiest weekday for each unit, with today’s and the best theatre schedule." />
        </div>
      </ChartCard>
    </>,
    more: [
      {
        id: "method", title: "The method in detail",
        summary: "An optimiser finds the weekly plan that no other plan can beat.",
        body: <>
          <p className="max-w-3xl text-sm leading-relaxed">
            A specialty that operates late in the week fills its ward over the weekend. An integer program places each
            specialty’s sessions on Monday to Friday so that the peak of every unit, relative to its beds, is as low as
            possible (Beliën and Demeulemeester, 2007), solved with HiGHS to a proven optimum. Booked demand needs{" "}
            {Object.values(d4.sessions_needed).reduce((a, x) => a + x, 0)} sessions a week at {fmt.pct(d4.target_fill, 0)} fill;{" "}
            {d4.sessions_staffed} are staffed. The bed model reproduces the recorded census within {fmt.num(d4.model_check_mae_beds, 2)} beds.
          </p>
        </>,
      },
      {
        id: "schedule", title: "The best schedule, day by day", meta: "1 table",
        summary: "Theatre sessions per specialty and weekday, today and at the optimum.",
        body: <>
          <div className="grid gap-6 lg:grid-cols-[1fr_24rem] lg:items-start">
            <div className="overflow-x-auto rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
              <table className="w-full text-sm">
                <caption className="sr-only">Theatre sessions per weekday, current and optimised</caption>
                <thead><tr className="border-b border-line text-left">
                  <th scope="col" className="py-2 pr-3 font-semibold text-ink">Specialty</th>
                  {days.map((x) => <th key={x} scope="col" className="py-2 text-right font-semibold text-ink">{x}</th>)}
                </tr></thead>
                <tbody>
                  {specs.map((s) => (
                    <tr key={s} className="border-b border-line/60">
                      <th scope="row" className="py-1.5 pr-3 text-left font-normal">{SPECIALTIES[s] ?? s}</th>
                      {days.map((x) => {
                        const c = sched.find((r) => r.specialty === s && r.weekday === x);
                        return <td key={x} className="tnum py-1.5 text-right"><span className="text-muted">{fmt.num(c?.current_sessions ?? 0, 1)}</span> → <span className="font-semibold text-ink">{c?.optimised_sessions ?? 0}</span></td>;
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="mt-2 text-xs text-muted">Grey: the sessions the booked operations need today, spread over the weekdays as they are used now. Bold: the optimal schedule.</p>
            </div>
            <Callout title="What the schedule can and cannot do">
              The optimum lowers the peak of most surgical wards a little, raises that of general surgery by about a point and leaves the medical wards unchanged. Their load comes from
              emergencies, which no theatre schedule moves: they need beds, not a different week (see <Link className="text-accent underline" href="/decisions/d8/">D8</Link>).
            </Callout>
          </div>
        </>,
      },
      {
        id: "census", title: "Beds in use through the week, unit by unit", meta: "1 chart",
        summary: "The model against the recorded number of patients at midnight.",
        body: <>
          <ChartCard title="Midnight census by weekday"
            note="The model’s census for today’s schedule lies on the recorded one. The optimised schedule changes the week of the surgical wards only a little."
            source="Bed model of D4 against the census recorded by the platform."
            table={<DataTable dense caption="Peak occupancy by unit" rows={d4.units_result as Record<string, number | string>[]} columns={[
              { key: "unit", label: "Unit" },
              { key: "beds", label: "Beds", align: "right" },
              { key: "peak_current", label: "Peak today", align: "right", render: (r) => fmt.num(Number(r.peak_current), 1) },
              { key: "peak_optimised", label: "Peak optimised", align: "right", render: (r) => fmt.num(Number(r.peak_optimised), 1) },
              { key: "beds_for_target_current", label: "Beds for 85% at peak", align: "right" },
            ]} />}>
            <UnitBeds rows={d4.beds as unknown as BedRow[]} names={unitNames} />
          </ChartCard>
        </>,
      },
    ],
  };
}

export function q5(): Question {
  return {
    picture: <>
      <ChartCard title="Mean wait for surgery by the number of theatre sessions a week"
        note={`Sessions booked to about 95%. Below 28 a week the queue builds up; above 33 each further session buys little.`}
        source="Queueing model of D5, calibrated on the platform’s data. Days from booking to surgery."
        table={<DataTable dense caption="Mean wait by number of sessions" rows={d5.shortest_wait_by_sessions as unknown as FrontRow[]} columns={[
          { key: "sessions", label: "Sessions a week", align: "right" },
          { key: "wait", label: "Mean wait", align: "right", render: (r) => `${fmt.num(r.wait, 1)} days` },
          { key: "cost", label: "Cost per week", align: "right", render: (r) => fmt.eur(r.cost) },
        ]} />}>
        <Legend items={[{ label: "Sessions booked fuller", color: C.s1, kind: "line" }, { label: `Today: ${d5.current.sessions} sessions, booked to ${fmt.pct(d5.current.booking_fill, 0)}`, color: C.ink }]} />
        <div className="mt-2">
          <LineChart x="category" y="d1" height={320} showSymbols
            series={[
              { name: "Sessions booked fuller", color: C.s1, data: (d5.shortest_wait_by_sessions as unknown as FrontRow[]).map((r) => [String(r.sessions), r.wait]) },
              { name: "Today", color: C.ink, mark: true, data: [[String(d5.current.sessions), d5.current.wait]] },
            ]}
            label={`Line chart of the mean wait for surgery by the number of weekly theatre sessions, from 27 to 39, with today’s ${d5.current.sessions} sessions marked.`} />
        </div>
      </ChartCard>
    </>,
    more: [
      {
        id: "method", title: "The method in detail",
        summary: "A formula for queues, and a search for the settings no other setting beats.",
        body: <>
          <p className="max-w-3xl text-sm leading-relaxed">
            Two choices set the elective theatre capacity: how many sessions each specialty gets, and how full a session is
            booked. More sessions cost money; fuller sessions shorten the queue but run late more often. A queueing
            approximation (Kingman, 1961) calibrated on the platform’s data gives wait, overtime and cost for any
            setting, and NSGA-II (Deb et al., 2002) finds the {d5.front_size} settings that no other beats on all three.
          </p>
        </>,
      },
      {
        id: "settings", title: "Every good setting: cost against waiting time", meta: "1 chart",
        summary: "Choose a setting and compare it with today.",
        body: <>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <ParetoExplorer front={d5.front as unknown as FrontRow[]} current={d5.current as unknown as Setting} />
          </div>
        </>,
      },
      {
        id: "sessions", title: "Fuller booking first, then more sessions", meta: "1 table",
        summary: "The shortest wait for each number of sessions, with cost and overtime.",
        body: <>
          <div className="grid gap-6 lg:grid-cols-[1fr_24rem] lg:items-start">
            <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
              <DataTable caption="Shortest wait for each number of sessions" rows={d5.shortest_wait_by_sessions as unknown as FrontRow[]} columns={[
                { key: "sessions", label: "Sessions a week", align: "right" },
                { key: "booking_fill", label: "Booking fill", align: "right", render: (r) => fmt.pct(r.booking_fill, 0) },
                { key: "cost", label: "Cost per week", align: "right", render: (r) => fmt.eur(r.cost) },
                { key: "wait", label: "Mean wait", align: "right", render: (r) => `${fmt.num(r.wait, 1)} days` },
                { key: "overtime_hours", label: "Overtime", align: "right", render: (r) => `${fmt.num(r.overtime_hours, 1)} h` },
                { key: "rho_max", label: "Load, busiest specialty", align: "right", render: (r) => fmt.pct(r.rho_max, 0) },
              ]} />
            </div>
            <Callout title="Fuller booking first">
              Booking today’s {d5.current.sessions} sessions to 95% instead of {fmt.pct(d5.current.booking_fill, 0)} shortens the
              predicted mean wait from {fmt.num(d5.current.wait, 1)} to {fmt.num(same30?.wait ?? 0, 1)} days without a session more,
              for about one hour more overtime a week. Below 28 sessions the queue is close to full and the wait rises
              steeply; above 33, each extra session buys little. A session saved is a capacity cost, not cash: it is saved
              only if its staff and room are used elsewhere. <Link className="text-accent underline" href="/decisions/d8/">D8</Link> checks the approximation against the simulation.
            </Callout>
          </div>
        </>,
      },
    ],
  };
}

export function q6(): Question {
  return {
    picture: <>
      <ChartCard title="Share of appointments missed, by month"
        note="The four clinics that send a text message from July against the six other clinics. Before July the two groups lie close together."
        source="Outpatient appointments of the year with their outcome."
        table={<DataTable dense caption="Missed appointments by month" rows={m6} columns={[
          { key: "period", label: "Month", render: (r) => month(r.period) },
          { key: "group", label: "Clinics", render: (r) => (r.group === "reminders" ? "With reminders" : "Others") },
          { key: "appointments", label: "Appointments", align: "right", render: (r) => fmt.int(r.appointments) },
          { key: "missed", label: "Missed", align: "right", render: (r) => fmt.int(r.missed) },
          { key: "missed_rate", label: "Share missed", align: "right", render: (r) => fmt.pct(r.missed_rate, 1) },
        ]} />}>
        <RemindersPicture />
      </ChartCard>
    </>,
    more: [
      {
        id: "method", title: "The method in detail",
        summary: "Compare the change in the four clinics with the change in the six others.",
        body: <>
          <p className="max-w-3xl text-sm leading-relaxed">
            From {date(d6.programme.start)} four clinics ({clinicNames.slice(0, -1).join(", ")} and {clinicNames.at(-1)}) send a text
            message before the appointment. The other clinics show what would have happened without it: what changed in the
            four clinics beyond the change in the others is the effect of the message (difference-in-differences; Angrist
            and Pischke, 2009). It covers {fmt.int(d6.did.appointments)} appointments of the year.
          </p>
          <p className="mt-4 max-w-3xl text-sm leading-relaxed">
            The evaluation knows only which clinics send the message, and since when. The effect planted in the simulation is
            hidden from it and used only to score the answer (success criterion S6). It is set with care: trials found about a
            third fewer missed appointments, on evidence of low to moderate quality (Gurol-Urganci et al., 2013); the
            simulation plants {fmt.pct(-d6.s6.true_relative_effect, 0)}.
          </p>
        </>,
      },
      {
        id: "patients", title: "Did older patients gain too, and did anyone wait longer?", meta: "1 table",
        summary: "The same comparison by age, and for the time from booking to appointment.",
        body: <>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable dense caption="Checks for patients" rows={d6.checks as Check[]} columns={[
              { key: "indicator", label: "What was checked", render: (r) => CHECKS[r.indicator] ?? r.indicator },
              { key: "treated_pre_mean", label: "Before", align: "right", render: (r) => (r.unit === "days" ? `${fmt.num(r.treated_pre_mean, 1)} days` : fmt.pct(r.treated_pre_mean, 1)) },
              { key: "effect", label: "Effect", align: "right", render: (r) => (r.unit === "days" ? `${fmt.signed(r.effect, 1)} days` : fmt.pp(r.effect, 1)) },
              { key: "ci", label: "95% interval", align: "right", render: (r) => (r.unit === "days" ? `${fmt.signed(r.ci_low, 1)} to ${fmt.signed(r.ci_high, 1)}` : `${fmt.pp(r.ci_low, 1)} to ${fmt.pp(r.ci_high, 1)}`) },
              { key: "found", label: "Found", render: (r) => (r.ci_high < 0 ? (r.unit === "days" ? "Shorter" : "Fewer missed") : r.ci_low > 0 ? (r.unit === "days" ? "Longer" : "More missed") : "No clear change") },
            ]} />
          </div>
          <p className="mt-4 max-w-3xl text-sm text-muted">
            The message gives only the time and the place of the appointment, never the clinic’s specialty or a reason, and it
            goes only to patients who agreed to it. The effect is the average over all appointments of the four clinics, with
            or without a message. The larger gain of older patients is chance: the simulation gives every age the same gain.
            A real hospital could not know that, so it should read such partial results with care.
          </p>
        </>,
      },
      {
        id: "truth", title: "The estimate against the hidden truth", meta: "1 chart",
        summary: "Two methods, and the effect that was planted in the simulation.",
        body: <>
          <ChartCard title="The estimate against the truth, in percentage points"
            note={<>Difference-in-differences over {d6.did.observations} clinic-months with {d6.did.clusters} clusters; with so few clusters the interval comes from a wild cluster bootstrap with Webb weights. Dashed line and grey dot: the planted effect. S6: <Verdict pass={d6.s6.pass} /></>}
            source="Decision report, D6."
            table={<DataTable dense caption="Estimates" rows={estimates} columns={[
              { key: "name", label: "Method" },
              { key: "value", label: "Effect", align: "right", render: (r) => fmt.pp(r.value, 2) },
              { key: "lo", label: "95% interval", align: "right", render: (r) => (r.lo === null ? "–" : `${fmt.pp(r.lo, 2)} to ${fmt.pp(r.hi ?? 0, 2)}`) },
            ]} />}>
            <DotWhisker items={estimates} v="pp1" refs={[{ value: d6.s6.true_effect, label: "" }]}
              label="Dot plot of the effect of the reminders by difference-in-differences and synthetic control, against the planted effect." />
          </ChartCard>
          <p className="mt-4 max-w-3xl text-sm text-muted">
            The synthetic control (Abadie, Diamond and Hainmueller, 2010) sets the four clinics against a weighted mix of the
            others. Of all {fmt.int(d6.synthetic_control.choices)} ways to pick four of the ten clinics,
            {" "}{fmt.pct(d6.synthetic_control.p_value, 1)} show an effect as large as the one found.
          </p>
        </>,
      },
      {
        id: "months", title: "The effect month by month", meta: "1 chart",
        summary: "Fewer missed appointments in every month after the start.",
        body: <>
          <ChartCard title="Event study: the effect month by month, in percentage points"
            note={<>Relative to June, the month before the start. {standOut.length > 0 && <>On their own, some earlier months differ from it ({standOut.map((r) => month(r.month).split(" ")[0]).join(", ")}). </>}Taken
              together, the {d6.parallel_trends.pre_coefficients} earlier months show no clear difference (p = {fmt.num(d6.parallel_trends.p_value_bootstrap, 2)}), and no trend.</>}
            source="Two-way fixed-effects regression with one coefficient per month; cluster-robust 95% intervals."
            table={<DataTable dense caption="Event study" rows={es} columns={[
              { key: "month", label: "Month", render: (r) => month(r.month) },
              { key: "effect", label: "Effect", align: "right", render: (r) => (r.reference ? "reference" : fmt.pp(r.effect, 1)) },
              { key: "ci", label: "95% interval", align: "right", render: (r) => (r.reference || r.ci_low === null ? "–" : `${fmt.pp(r.ci_low, 1)} to ${fmt.pp(r.ci_high ?? 0, 1)}`) },
            ]} />}>
            <DotWhisker horizontal={false} v="pp1" height={280}
              items={es.map((r) => ({ name: month(r.month).split(" ")[0], value: r.effect, lo: r.ci_low, hi: r.ci_high, muted: r.reference }))}
              label="Dot plot of the monthly effect of the reminders relative to June, with 95% intervals." />
          </ChartCard>
        </>,
      },
    ],
  };
}

export function q7(): Question {
  return {
    picture: <>
      <ChartCard title="The slowest steps, in paperwork and in care"
        note={`Median days, the slowest steps of each kind that take a day or longer. From a signed letter to finished coding: ${elapsed(d7.bottlenecks[0].median_hours)}.`}
        source="Event log of the platform: median time from one step to the next."
        table={<DataTable dense caption="The slowest common steps" rows={bottlenecks} columns={[
          { key: "name", label: "Step" }, { key: "value", label: "Median", align: "right", render: (r) => `${fmt.num(r.value, 1)} days` },
          { key: "note", label: "Detail", render: (r) => <span className="text-xs">{r.note}</span> },
        ]} />}>
        <Legend items={[{ label: "Paperwork", color: C.s2 }, { label: "Care", color: C.s1 }]} />
        <div className="mt-2">
          <BarChart data={bottlenecks} v="d1" label="Bar chart of the median days of the slowest steps, paperwork and care." />
        </div>
      </ChartCard>
    </>,
    more: [
      {
        id: "method", title: "The method in detail",
        summary: "Process mining: the steps are read from the records, not from a drawing.",
        body: <>
          <p className="max-w-3xl text-sm leading-relaxed">
            Process mining reads the event log the platform builds: {fmt.int(d7.cases)} stays and day cases,{" "}
            {fmt.int(d7.events)} events, {d7.activities} activities, in the case-activity-timestamp form of the XES standard.
            The map below is the directly-follows graph: how often one step follows another, and how long it takes (van der
            Aalst, 2016). It is computed in pandas; the event log opens in any process-mining tool.
          </p>
        </>,
      },
      {
        id: "map", title: "The map of all pathways", meta: "1 chart",
        summary: "How often one step follows another, and how long it takes.",
        body: <>
          <ChartCard title="Process map of all pathways"
            note={`Line width: cases. Hover a line for its number and median time. Clinical steps on the left, administration on the right; steps taken by fewer than ${d7.min_cases} cases are left out.`}
            source="Event log of the platform."
            table={<DataTable dense caption="Directly-follows steps" rows={dfg as unknown as Record<string, string | number>[]} columns={[
              { key: "source", label: "From" }, { key: "target", label: "To" },
              { key: "cases", label: "Cases", align: "right", render: (r) => fmt.int(Number(r.cases)) },
              { key: "median_hours", label: "Median", align: "right", render: (r) => `${fmt.num(Number(r.median_hours), 1)} h` },
            ]} />}>
            <FlowGraph nodes={flowNodes} edges={dfg} height={420} label={`Process map with ${flowNodes.length} activities and ${dfg.length} directly-follows steps.`} />
          </ChartCard>
        </>,
      },
      {
        id: "targets", title: "Times against targets", meta: "4 figures",
        summary: "Hip fractures, emergency admissions, coding and day cases.",
        body: <>
          <StatGrid>
            <StatTile label="Hip fracture to theatre within 36 h" value={fmt.pct(d7.hip_fracture.within_target, 1)} note={`Median ${fmt.num(d7.hip_fracture.median_hours, 1)} h from arrival, ${fmt.int(d7.hip_fracture.operated)} operated`} />
            <StatTile label="Admitted within 4 h of arrival" value={fmt.pct(d7.ed_to_admission.within_target, 1)} note={`Emergency admissions; median ${fmt.num(d7.ed_to_admission.median_hours, 1)} h`} />
            <StatTile label="Letter signed to coding done" value={`${fmt.int(d7.bottlenecks[0].median_hours)} h`} note="Median; the slowest common step" />
            <StatTile label="Day cases on the designed pathway" value={fmt.pct((d7.conformance as { pathway: string; fitness: number }[]).find((c) => c.pathway === "day case")?.fitness ?? 0, 1)} note="The rest mostly stayed overnight on a ward" />
          </StatGrid>
        </>,
      },
      {
        id: "pathways", title: "Planned and real pathways", meta: "1 table",
        summary: "How many cases follow the pathway they were designed for.",
        body: <>
          <div className="max-w-3xl rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <div>
              <DataTable dense caption="Conformance" rows={d7.conformance as { pathway: string; cases: number; fitting_cases: number; fitness: number; step_fitness: number }[]} columns={[
                { key: "pathway", label: "Pathway", render: (r) => PATHWAY[r.pathway] ?? r.pathway },
                { key: "cases", label: "Complete cases", align: "right", render: (r) => fmt.int(r.cases) },
                { key: "fitness", label: "Fitting", align: "right", render: (r) => fmt.pct(r.fitness, 1) },
                { key: "step_fitness", label: "Steps fitting", align: "right", render: (r) => fmt.pct(r.step_fitness, 1) },
              ]} />
            </div>
            <h3 className="mt-6 font-semibold text-ink">Most frequent paths</h3>
            <ul className="mt-2 space-y-2 text-sm">
              {variants.filter((v) => v.rank === 1).map((v) => (
                <li key={v.pathway}><span className="font-medium text-ink">{PATHWAY[v.pathway]}</span> <span className="text-muted">({fmt.pct(v.share_of_pathway, 1)} of {fmt.int(Math.round(v.cases / v.share_of_pathway))})</span><br /><span className="text-xs">{v.variant}</span></li>
              ))}
            </ul>
          </div>
        </>,
      },
    ],
  };
}

export function q8(): Question {
  return {
    picture: <>
      <ChartCard title="Mean wait for surgery under four plans"
        note={`The hospital’s year, simulated three times for each plan. Days from booking to surgery.`}
        source="Simulation of scenarios, surgical specialties."
        table={<DataTable dense caption="Mean wait for surgery by plan" rows={WAIT_OPTIONS} columns={[
          { key: "label", label: "Plan" },
          { key: "mean", label: "Mean wait", align: "right", render: (r) => `${fmt.num(r.mean, 1)} days` },
          { key: "difference", label: "Against today", align: "right", render: (r) => (r.key === "baseline" ? "–" : fmt.signed(r.difference, 1)) },
          { key: "ci", label: "95% interval", align: "right", render: (r) => (r.key === "baseline" ? "–" : `${fmt.signed(r.ci_low, 1)} to ${fmt.signed(r.ci_high, 1)}`) },
        ]} />}>
        <WaitPicture />
      </ChartCard>
    </>,
    more: [
      {
        id: "method", title: "The method in detail",
        summary: "The year is simulated again for each plan, with the same random numbers.",
        body: <>
          <p className="max-w-3xl text-sm leading-relaxed">
            Each scenario changes the hospital and re-runs the simulation of the year {d8.replications} times, with the
            baseline’s seeds (common random numbers; Law, 2015). The difference to the baseline is taken run by run, with
            a 95% interval; with three pairs only clear effects show. The baseline here is the mean of its own three runs,
            so it differs slightly from the figures of the other questions.
          </p>
        </>,
      },
      {
        id: "measures", title: "What else would change", meta: "1 chart · 1 table",
        summary: "Beds, emergency department and overtime, with shorter stays as a fifth plan.",
        body: <>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Theatre overtime is the time after the end of the planned sessions, over all theatres. With fuller booking it comes
            to {fmt.num(OVERTIME.fuller.mean, 1)} hours a week against {fmt.num(OVERTIME.today, 1)} (95% interval of the
            difference {fmt.signed(OVERTIME.fuller.ci_low, 1)} to {fmt.signed(OVERTIME.fuller.ci_high, 1)} hours). It stays low
            because a planned operation that has not started by 15:30 moves to the next working day. The formula
            of <Link className="text-accent underline" href="/decisions/d5/">D5</Link> does not know this rule and expects about
            one hour more.
          </p>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            The simulation keeps the staff of the hospital unchanged, so it says nothing about what a plan costs. The cost of a
            theatre session is part of <Link className="text-accent underline" href="/decisions/d5/">D5</Link>.
          </p>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <ScenarioExplorer rows={srows} scenarios={scen} />
          </div>
          <div className="mt-6 rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable caption="Scenarios, mean of three runs" rows={MEASURES.map((m) => ({ m }))} columns={[
              { key: "m", label: "Measure", render: (r) => r.m.label },
              ...scen.map((s) => ({ key: s.key, label: s.key === "baseline" ? "Baseline" : s.label, align: "right" as const,
                render: (r: { m: (typeof MEASURES)[number] }) => {
                  const x = srows.find((q) => q.scenario === s.key && q.measure === r.m.key);
                  if (!x) return "–";
                  const val = r.m.f === "pp1" ? fmt.pct(x.mean, 1) : r.m.f === "int" ? fmt.int(x.mean) : fmt.num(x.mean, 1);
                  return s.key === "baseline" ? val : <>{val}<br /><span className="text-xs text-muted">{r.m.f === "pp1" ? fmt.pp(x.difference, 1) : fmt.signed(x.difference, r.m.f === "int" ? 0 : 1)}</span></>;
                } })),
            ]} />
          </div>
          <div className="mt-6">
            <Callout title="Reading the scenarios">
              Theatre capacity shortens the queue; it does not add volume, because the demand is the same. One room fewer has
              no steady state: the booked demand exceeds what 25 sessions hold, and the queue grows all year. Fuller booking
              works, as D5 recommends. Shorter stays relieve the emergency side: fewer days with full units, fewer admitted
              patients waiting for a bed. This agrees with <Link className="text-accent underline" href="/decisions/d4/">D4</Link>: the medical wards are limited by beds, not by theatre time.{" "}
              {CODE_PUBLIC && <>Method: <a className="text-accent underline" href={repoFile("docs/methods/L6_decisions.md")}>L6 decisions</a>. </>}The{" "}
              <Link className="text-accent underline" href={CODE_PUBLIC ? "/methods/" : "/methods/#l6"}>methods page</Link> lists every source.
            </Callout>
          </div>
        </>,
      },
      {
        id: "formula", title: "The quick formula against the simulation", meta: "1 table",
        summary: `Where the theatres can keep up, the two differ by at most ${fmt.num(MODEL_GAP, 1)} days.`,
        body: <>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            The queueing formula of <Link className="text-accent underline" href="/decisions/d5/">D5</Link> was not calibrated on the fuller
            booking and is the more cautious of the two there: it expects {fmt.num(fullerFormula, 1)} days, the
            simulation {fmt.num(WAIT_OPTIONS.find((o) => o.key === "booking_fill_95")!.mean, 1)}. Beyond capacity it has no answer, and says so.
            The load is that of today’s split of the sessions over the specialties; the plans of D5 may split them differently.
          </p>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable dense caption="D5 against the simulation" rows={d8.d5_check as { scenario: string; sessions_per_week: number; booking_fill: number; load: number; d5_predicted_wait_d: number | null; simulated_wait_d: number }[]} columns={[
              { key: "scenario", label: "Scenario", render: (r) => (r.scenario === "baseline" ? "Baseline" : scen.find((s) => s.key === r.scenario)?.label ?? r.scenario) },
              { key: "load", label: "Load, busiest specialty", align: "right", render: (r) => fmt.pct(r.load, 0) },
              { key: "d5_predicted_wait_d", label: "Wait, D5", align: "right", render: (r) => (r.d5_predicted_wait_d === null ? "no steady state" : fmt.num(r.d5_predicted_wait_d, 1)) },
              { key: "simulated_wait_d", label: "Wait, simulated", align: "right", render: (r) => fmt.num(r.simulated_wait_d, 1) },
            ]} />
          </div>
        </>,
      },
    ],
  };
}
