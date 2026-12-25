"use client";

// The interactive parts of the decisions page. Each takes plain exported data.

import { Fragment, useMemo, useState } from "react";
import { DotWhisker, LineChart, ScatterChart, type Point } from "./charts/Charts";
import { Legend } from "./ui";
import { C } from "@/lib/chart";
import { date, fmt } from "@/lib/format";
import { MEASURES } from "@/lib/scenarios";

const SEG = "rounded-md border px-2.5 py-1 text-sm transition-colors";
const on = (x: boolean) => (x ? "border-accent bg-accent text-white" : "border-line bg-white text-ink hover:border-accent");

// ---------------------------------------------------------------- D3 forecasts

export type BacktestRow = { series: string; fold: number; date: string; actual: number; seasonal_naive: number;
  sarimax: number; sarimax_lo80: number; sarimax_hi80: number; sarimax_lo95: number; sarimax_hi95: number; tcn: number };
export type EvalRow = { series: string; origin: string; fold: number; model: string; mae: number; mase: number };

const SERIES: Record<string, string> = { ed_visits: "Emergency department visits", emergency_admissions: "Emergency admissions" };

export function ForecastExplorer({ rows, evaluation, origins }: { rows: BacktestRow[]; evaluation: EvalRow[]; origins: string[] }) {
  const [series, setSeries] = useState("ed_visits");
  const [fold, setFold] = useState(origins.length);
  const r = useMemo(() => rows.filter((x) => x.series === series && x.fold === fold), [rows, series, fold]);
  const ev = evaluation.filter((e) => e.series === series && e.fold === fold);
  const lines = useMemo(() => [
    { name: "Actual", color: C.ink, data: r.map((x) => [x.date, x.actual] as [string, number]), width: 2.5 },
    { name: "SARIMAX", color: C.s1, data: r.map((x) => [x.date, x.sarimax] as [string, number]) },
    { name: "Network (TCN)", color: C.s2, data: r.map((x) => [x.date, x.tcn] as [string, number]) },
    { name: "Seasonal naive", color: C.muted, dashed: true, data: r.map((x) => [x.date, x.seasonal_naive] as [string, number]) },
  ], [r]);
  const bands = useMemo(() => [
    { name: "SARIMAX 95% interval", color: "rgba(37,125,224,0.10)", lower: r.map((x) => [x.date, x.sarimax_lo95] as [string, number]), upper: r.map((x) => [x.date, x.sarimax_hi95] as [string, number]) },
    { name: "SARIMAX 80% interval", color: "rgba(37,125,224,0.16)", lower: r.map((x) => [x.date, x.sarimax_lo80] as [string, number]), upper: r.map((x) => [x.date, x.sarimax_hi80] as [string, number]) },
  ], [r]);
  return (
    <div>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
        <div role="radiogroup" aria-label="Series" className="flex gap-1.5">
          {Object.entries(SERIES).map(([k, v]) => (
            <button key={k} role="radio" aria-checked={series === k} onClick={() => setSeries(k)} className={`${SEG} ${on(series === k)}`}>{v}</button>
          ))}
        </div>
        <label className="text-sm text-muted">
          Four weeks from{" "}
          <select value={fold} onChange={(e) => setFold(Number(e.target.value))} className="ml-1 rounded border border-line bg-white px-2 py-1 text-sm text-ink">
            {origins.map((o, i) => <option key={o} value={i + 1}>{date(o)}</option>)}
          </select>
        </label>
      </div>
      <div className="mt-3">
        <Legend items={[
          { label: "Actual", color: C.ink, kind: "line" }, { label: "SARIMAX", color: C.s1, kind: "line" },
          { label: "80% and 95% interval", color: "rgba(37,125,224,0.25)", kind: "box" },
          { label: "Network (TCN)", color: C.s2, kind: "line" }, { label: "Seasonal naive", color: C.muted, kind: "dash" },
        ]} />
      </div>
      <div className="mt-2">
        <LineChart series={lines} bands={bands} y="int" height={320} showSymbols
          label={`Line chart of daily ${SERIES[series].toLowerCase()} over 28 days from ${date(origins[fold - 1])} with the forecasts of three methods.`} />
      </div>
      <table className="mt-3 w-full max-w-lg text-sm">
        <caption className="sr-only">Errors of this forecast</caption>
        <thead><tr className="border-b border-line text-left text-xs text-muted">
          <th scope="col" className="py-1 font-medium">This forecast</th>
          <th scope="col" className="py-1 text-right font-medium">Mean absolute error</th>
          <th scope="col" className="py-1 text-right font-medium">MASE</th>
        </tr></thead>
        <tbody>
          {ev.map((e) => (
            <tr key={e.model} className="border-b border-line/60">
              <td className="py-1">{e.model}</td>
              <td className="tnum py-1 text-right">{fmt.num(e.mae, 1)}</td>
              <td className="tnum py-1 text-right">{fmt.num(e.mase, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------------------------------------------------------------- D4 beds by unit

export type BedRow = { unit: string; weekday: string; weekday_no: number; beds: number; baseline: number;
  observed: number; current_model: number; optimised: number };

export function UnitBeds({ rows, names }: { rows: BedRow[]; names: Record<string, string> }) {
  const units = [...new Set(rows.map((r) => r.unit))];
  const [u, setU] = useState(units.includes("W4B") ? "W4B" : units[0]);
  const r = rows.filter((x) => x.unit === u).sort((a, b) => a.weekday_no - b.weekday_no);
  const xy = (k: keyof BedRow) => r.map((x) => [x.weekday, x[k] as number] as [string, number]);
  const beds = r[0]?.beds ?? 0;
  return (
    <div>
      <label className="text-sm text-muted">
        Unit{" "}
        <select value={u} onChange={(e) => setU(e.target.value)} className="ml-1 rounded border border-line bg-white px-2 py-1 text-sm text-ink">
          {units.map((x) => <option key={x} value={x}>{names[x] ?? x}</option>)}
        </select>
      </label>
      <div className="mt-3">
        <Legend items={[
          { label: "Recorded census", color: C.ink, kind: "line" }, { label: "Model, current schedule", color: C.s1, kind: "line" },
          { label: "Model, optimised schedule", color: C.s2, kind: "line" }, { label: "Other patients (baseline)", color: C.muted, kind: "dash" },
        ]} />
      </div>
      <div className="mt-2">
        <LineChart x="category" y="num1" height={280} showSymbols yMin={0} refs={[{ value: beds, label: `${beds} beds` }]}
          series={[
            { name: "Recorded census", color: C.ink, data: xy("observed") },
            { name: "Model, current schedule", color: C.s1, data: xy("current_model") },
            { name: "Model, optimised schedule", color: C.s2, data: xy("optimised") },
            { name: "Other patients (baseline)", color: C.muted, dashed: true, data: xy("baseline") },
          ]}
          label={`Line chart of the mean midnight census of ${names[u] ?? u} by weekday: recorded, modelled with the current and the optimised theatre schedule.`} />
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- D5 Pareto front

export type FrontRow = { sessions_OBG: number; sessions_ORT: number; sessions_SUR: number; sessions_URO: number; sessions: number;
  booking_fill: number; cost: number; wait: number; overtime_hours: number; utilisation: number; rho_max: number };
export type Setting = { sessions: number; booking_fill: number; cost: number; wait: number; overtime_hours: number; rho_max: number };

const SPEC: [keyof FrontRow, string][] = [["sessions_OBG", "Obstetrics and gynaecology"], ["sessions_ORT", "Orthopaedics"],
  ["sessions_SUR", "General surgery"], ["sessions_URO", "Urology"]];

/** Opens with today's number of sessions booked as full as possible: the change D5 points to and D8 tests. */
export function ParetoExplorer({ front, current }: { front: FrontRow[]; current: Setting }) {
  const sorted = useMemo(() => [...front].sort((a, b) => a.cost - b.cost), [front]);
  const start = useMemo(() => sorted.reduce((best, f, i) =>
    (f.sessions === current.sessions && (best < 0 || f.wait < sorted[best].wait) ? i : best), -1), [sorted, current]);
  const [pick, setPick] = useState(Math.max(start, 0));
  const points: Point[] = useMemo(() => [
    ...sorted.map((f, i) => ({
      x: f.cost, y: f.wait, name: i === start ? "fuller" : `${f.sessions} sessions`,
      detail: `${f.sessions} sessions booked to ${fmt.pct(f.booking_fill, 0)}; overtime ${fmt.num(f.overtime_hours, 1)} h a week`,
      highlight: (i === pick ? "pick" : i === start ? "knee" : undefined) as Point["highlight"],
    })),
    { x: current.cost, y: current.wait, name: "today", detail: `${current.sessions} sessions booked to ${fmt.pct(current.booking_fill, 0)}`, highlight: "current" as const },
  ], [sorted, start, pick, current]);
  const p = sorted[pick];
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
      <div>
        <ScatterChart points={points} xf="eur" yf="d1" xName="Cost per week" yName="Mean wait" height={380}
          onPick={(i) => { if (i < sorted.length) setPick(i); }}
          label={`Scatter plot of ${sorted.length} Pareto-optimal theatre settings by weekly cost and mean wait, with today’s setting.`} />
        <p className="mt-1 text-xs text-muted">Click a point, or choose a setting from the list, to see it. Dark: today. Orange: today’s sessions booked fuller, and the setting picked.</p>
      </div>
      <div className="rounded-lg border border-line p-4 text-sm" aria-live="polite">
        <label className="block text-xs text-muted">
          Setting on the front
          <select value={pick} onChange={(e) => setPick(Number(e.target.value))}
            className="mt-1 block w-full rounded border border-line bg-white px-2 py-1 text-sm text-ink">
            {sorted.map((f, i) => (
              <option key={i} value={i}>
                {fmt.eur(f.cost)} · {fmt.num(f.wait, 1)} days{i === start ? " · today’s sessions, fuller" : ""}
              </option>
            ))}
          </select>
        </label>
        <p className="mt-3 font-semibold text-ink">{pick === start ? "Today’s sessions, booked fuller" : "Picked setting"}</p>
        <dl className="mt-2 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1">
          {SPEC.map(([k, label]) => <Fragment key={k}><dt className="text-muted">{label}</dt><dd className="tnum text-right">{p[k] as number}</dd></Fragment>)}
          <dt className="font-medium text-ink">Sessions a week</dt><dd className="tnum text-right font-medium text-ink">{p.sessions} <span className="text-muted">(today {current.sessions})</span></dd>
          <dt className="text-muted">Booking fill</dt><dd className="tnum text-right">{fmt.pct(p.booking_fill, 0)} <span className="text-muted">({fmt.pct(current.booking_fill, 0)})</span></dd>
          <dt className="text-muted">Cost per week</dt><dd className="tnum text-right">{fmt.eur(p.cost)}</dd>
          <dt className="text-muted">Against today</dt><dd className="tnum text-right">{fmt.signedEur(p.cost - current.cost)}</dd>
          <dt className="text-muted">Mean wait</dt><dd className="tnum text-right">{fmt.num(p.wait, 1)} days <span className="text-muted">({fmt.num(current.wait, 1)})</span></dd>
          <dt className="text-muted">Overtime</dt><dd className="tnum text-right">{fmt.num(p.overtime_hours, 1)} h <span className="text-muted">({fmt.num(current.overtime_hours, 1)})</span></dd>
          <dt className="text-muted">Highest load</dt><dd className="tnum text-right">{fmt.pct(p.rho_max, 0)} <span className="text-muted">({fmt.pct(current.rho_max, 0)})</span></dd>
        </dl>
        <p className="mt-2 text-xs text-muted">In brackets: today.</p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- D8 scenarios

export type ScenarioRow = { scenario: string; label: string; measure: string; mean: number; sd: number; difference: number; ci_low: number; ci_high: number };



export function ScenarioExplorer({ rows, scenarios }: { rows: ScenarioRow[]; scenarios: { key: string; label: string }[] }) {
  const [m, setM] = useState(MEASURES[0].key);
  const meta = MEASURES.find((x) => x.key === m)!;
  const items = scenarios.filter((s) => s.key !== "baseline").map((s) => {
    const r = rows.find((x) => x.scenario === s.key && x.measure === m)!;
    return { name: s.label, value: r.difference, lo: r.ci_low, hi: r.ci_high };
  });
  const base = rows.find((x) => x.scenario === "baseline" && x.measure === m);
  return (
    <div>
      <label className="text-sm text-muted">
        Measure{" "}
        <select value={m} onChange={(e) => setM(e.target.value)} className="ml-1 max-w-full rounded border border-line bg-white px-2 py-1 text-sm text-ink">
          {MEASURES.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
        </select>
      </label>
      <p className="mt-2 text-sm text-muted">
        Difference to the baseline{base ? <> ({meta.f === "pp1" ? fmt.pct(base.mean, 1) : fmt.num(base.mean, meta.f === "int" ? 0 : 1)})</> : null},
        paired over three runs, with its 95% interval. An interval that crosses zero shows no clear effect.
      </p>
      <div className="mt-2">
        <DotWhisker items={items} v={meta.f === "pp1" ? "pp1" : meta.f === "int" ? "int" : "num1"}
          label={`Dot plot of the difference to the baseline in ${meta.label.toLowerCase()} for four scenarios, with 95% intervals.`} />
      </div>
    </div>
  );
}
