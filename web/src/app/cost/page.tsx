import type { Metadata } from "next";
import { BarChart, Heatmap, SankeyChart, ScatterChart, type Point } from "@/components/charts/Charts";
import CostDashboard from "@/components/CostDashboard";
import { Callout, ChartCard, Container, DataTable, Section, Verdict } from "@/components/ui";
import { DeepDive, Eyebrow, Insight, PlainMethods, Specialists, StepHero, StepPager } from "@/components/story";
import { C } from "@/lib/chart";
import { fmt } from "@/lib/format";
import { CENTRE_COLOR, MIN_CELL, group } from "@/lib/cohort";
import { DISEASES, GROUPS_ALL, GROUPS_HALF, areaShare, caseBars, disease, level, levelDots } from "@/lib/cost";
import { asset, repoFile } from "@/lib/site";
import data from "@data/cost.json";
import site from "@data/site.json";

// The page reads in four parts: what the step does, the costing method in plain words, the analysis
// in three charts (here and as a Tableau workbook), and what a hospital can do with it. The three
// moves of the costing, every check and every table are folded at the end.

export const metadata: Metadata = {
  title: "DRG cost analysis",
  description: "What hospital treatment costs and why: where the cost goes, what one case is made of, and why the same disease varies, by disease group (DRG) in a synthetic hospital.",
};

type Rec = { method: string; method_label: string; line_no: number; line: string; amount: number };
type Alloc = { cost_centre_code: string; name: string; full_cost_direct: number; full_cost_step_down: number; full_cost_reciprocal: number };
type Cell = { cost_centre_group: string; cost_type_group: string; in_inek_scope: boolean; amount: number; per_case: number; cost_centre_label: string };
type Drg = { drg: string; drg_label: string; disease: string; complications: string | null; partition: string; relative_weight: number;
  cases: number; mean_los_days: number; cost_inek: number; cost_full: number };
type Capacity = { cost_centre_code: string; cost_centre_name: string; capacity_kind: string; utilisation: number; capacity_cost: number; unused_capacity_cost: number };
type Phys = { cost_centre: string; booked: number; costing: number; truth: number };

// A picture, not an embedded view: an embedded one would load scripts from another server (D-061).
const TABLEAU_PICTURE = asset("/tableau/drg-cost-analysis.webp");

const METHODS = ["inek_direct", "inek_step_down", "inek_reciprocal", "tdabc"];
const CASE_TYPE: Record<string, string> = { inpatient: "Inpatient stays", "day case": "Day cases", emergency: "Emergency visits without admission", outpatient: "Outpatient clinic visits" };

/** The mean cost of a case in a group, by the departments that cared for it. */
function CaseBar({ groups, cost, label }: { groups: { label: string; value: number; color: string }[]; cost: number; label: string }) {
  return (
    <div>
      <div role="img" aria-label={label} className="flex h-10 gap-[2px]">
        {groups.map((g) => (
          <span key={g.label} className="h-full first:rounded-l-[4px] last:rounded-r-[4px]" style={{ width: `${(100 * g.value) / cost}%`, background: g.color }} />
        ))}
      </div>
      <ul className="mt-5 space-y-2 text-sm">
        {groups.map((g) => (
          <li key={g.label} className="flex items-center gap-2.5">
            <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: g.color }} />
            <span className="flex-1">{g.label}</span>
            <span className="font-medium text-ink tnum">{fmt.eur(g.value)}</span>
            <span className="w-12 text-right text-muted tnum">{fmt.pct(g.value / cost, 0)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Horizontal bars drawn as plain HTML: a label, a bar on a shared scale, the value. */
function MiniBars({ rows, max }: { rows: { label: string; value: number }[]; max: number }) {
  return (
    <ul className="space-y-2.5">
      {rows.map((r) => (
        <li key={r.label} className="grid grid-cols-[minmax(0,11rem)_1fr_3.5rem] items-center gap-3 text-sm">
          <span className="leading-tight">{r.label}</span>
          <span className="h-3 rounded-r-[3px]" style={{ width: `max(2px, ${(100 * r.value) / max}%)`, background: C.s1 }} />
          <span className="text-right font-medium text-ink tnum">{fmt.pct(r.value, 1)}</span>
        </li>
      ))}
    </ul>
  );
}

/** The spread of a cost over a group: the middle half as a box, 10th to 90th percentile as a line. */
function Spread({ q }: { q: { p10: number; q1: number; median: number; q3: number; p90: number } }) {
  const top = q.p90 * 1.08;
  const x = (v: number) => `${(100 * v) / top}%`;
  const ticks = [0, 5000, 10000, 15000, 20000, 25000, 30000].filter((t) => t <= top);
  return (
    <div className="mt-6">
      <div role="img" aria-label={`Full cost per case: 10th percentile ${fmt.eur(q.p10)}, quartiles ${fmt.eur(q.q1)} and ${fmt.eur(q.q3)}, median ${fmt.eur(q.median)}, 90th percentile ${fmt.eur(q.p90)}.`}
        className="relative h-12">
        <span className="absolute top-1/2 h-px -translate-y-1/2 bg-slate-500" style={{ left: x(q.p10), width: `calc(${x(q.p90)} - ${x(q.p10)})` }} />
        <span className="absolute top-1/2 h-8 -translate-y-1/2 rounded-[4px] border-2" style={{ left: x(q.q1), width: `calc(${x(q.q3)} - ${x(q.q1)})`, borderColor: C.s1, background: "rgba(37,125,224,0.12)" }} />
        <span className="absolute top-1/2 h-10 w-[3px] -translate-x-1/2 -translate-y-1/2 rounded bg-ink" style={{ left: x(q.median) }} />
      </div>
      <div className="relative mt-1 h-5 border-t border-line text-xs text-muted">
        {ticks.map((t) => (
          <span key={t} className="absolute -translate-x-1/2 pt-1 tnum" style={{ left: x(t) }}>{t === 0 ? "€0" : `€${t / 1000}k`}</span>
        ))}
      </div>
      <dl className="mt-6 grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
        <div><dt className="text-muted">Median case</dt><dd className="font-display text-2xl font-semibold text-ink tnum">{fmt.eur(q.median)}</dd></div>
        <div><dt className="text-muted">Middle half</dt><dd className="font-semibold text-ink tnum">{fmt.eur(q.q1)} – {fmt.eur(q.q3)}</dd></div>
        <div><dt className="text-muted">Most expensive tenth</dt><dd className="font-semibold text-ink tnum">over {fmt.eur(q.p90)}</dd></div>
      </dl>
    </div>
  );
}

export default function CostPage() {
  const rec = data.reconciliation as unknown as Rec[];
  const alloc = data.allocation.by_cost_centre as unknown as Alloc[];
  const matrix = data.matrix as unknown as Cell[];
  const drgs = data.drgs as unknown as Drg[];
  const capacity = data.capacity as unknown as Capacity[];
  const phys = data.physicians as unknown as Phys[];
  const d = data.drg;
  const L5 = site.layers.L5;
  const ledger = rec.find((r) => r.line_no === 1)!.amount;
  const unusedTdabc = rec.find((r) => r.method === "tdabc" && r.line_no === 6)!.amount;
  const partition = (p: string) => data.drg_partitions.find((x) => x.partition === p)!;
  const visits = data.cases.reduce((a, r) => a + r.cases, 0);
  if (!data.s5.pass || data.s5.max_abs_difference !== 0) throw new Error("the ledger no longer adds up to the cent: rewrite the opening of the cost page");

  // The three views of the analysis, and the groups its findings name.
  const top = DISEASES.slice(0, GROUPS_HALF);
  const hip = disease("S0811"), joint = disease("S0812");
  const sepsis = { none: level("S1821", "None"), major: level("S1821", "Major") };
  const jointGap = level("S0812", "Major").mean_cost_full / level("S0812", "None").mean_cost_full - 1;

  // One disease group in detail: every hip fracture, operated or not, as the other step pages count them.
  const g = group("hip-fracture");
  const gc = g.cost;
  const caseGroups = gc.by_centre.map((c) => ({ label: c.group, value: c.mean, color: CENTRE_COLOR[c.group] ?? C.grey }));

  // The whole hospital: the Sankey, and the two shares its title states.
  const sankeyNodes = data.sankey.nodes.map((n) => ({ id: n.name, label: n.name, stage: n.stage }));
  const into = (name: string) => data.sankey.links.filter((l) => l.target === name).reduce((a, l) => a + l.value, 0) / data.sankey.total;

  // Reconciliation: the ledger line by line for the reciprocal InEK method, then all methods in the deep dive.
  const recRecip = rec.filter((r) => r.method === "inek_reciprocal").sort((a, b) => a.line_no - b.line_no);
  const lines = [...new Map(rec.map((r) => [r.line_no, r.line])).entries()].sort((a, b) => a[0] - b[0]);
  const recRows = lines.map(([no, line]) => ({
    line: line.startsWith("Difference") ? "Difference" : line, bold: no === 1 || no === 8,
    ...Object.fromEntries(METHODS.map((m) => [m, rec.find((r) => r.method === m && r.line_no === no)?.amount ?? null])),
  }));
  const methodLabel = Object.fromEntries(rec.filter((r) => r.line_no === 1).map((r) => [r.method, r.method_label]));

  // Step 1 against the truth.
  const misplaced = (key: "booked" | "costing") =>
    phys.reduce((a, r) => a + Math.abs(r[key] - r.truth), 0) / 2 / phys.reduce((a, r) => a + r.truth, 0);
  const step1 = [
    { name: "Personnel as paid", value: data.personnel.misplaced_as_paid, note: "salaries left on the cost centre that pays them" },
    { name: "Personnel by roster", value: data.personnel.misplaced_hours_as_booked, note: "hours worked, as booked" },
    { name: "Roster, flags corrected", value: data.personnel.misplaced_hours_corrected, note: "bookings flagged by check Q10 moved back" },
    { name: "Energy by floor area", value: data.energy.misplaced_floor_area, note: "one key for the whole hospital" },
    { name: "Energy by zone meters", value: data.energy.misplaced_zone_meters, note: "then by floor area within a zone" },
  ];

  // Step 2: how much the direct and step-down methods differ from the reciprocal one.
  const allocDiff = alloc.map((a) => ({ name: a.name, value: a.full_cost_direct / a.full_cost_reciprocal - 1,
    note: `direct ${fmt.eur(a.full_cost_direct)}, reciprocal ${fmt.eur(a.full_cost_reciprocal)}` }))
    .sort((a, b) => Math.abs(b.value) - Math.abs(a.value));

  // Step 3: InEK cost matrix per DRG case.
  // Keys like "10" or "5" would come first in object order: sort them as codes ("01" < "02", "4a" < "5").
  const byCode = (a: string, b: string) => a.localeCompare(b, "en", { numeric: true });
  const cols = Object.keys(data.cost_type_groups).sort(byCode);
  const rows = Object.entries(data.cc_groups).sort((a, b) => byCode(a[0], b[0])).map(([k, v]) => ({ k, v }))
    .filter((r) => matrix.some((m) => m.cost_centre_group === r.k));
  const cells: [number, number, number | null][] = [];
  rows.forEach((r, i) => cols.forEach((c, j) => {
    const cell = matrix.find((m) => m.cost_centre_group === r.k && m.cost_type_group === c);
    cells.push([j, i, cell ? cell.per_case : null]);
  }));

  // DRGs with at least 30 cases: the cost of a case against the days in hospital.
  const drgs30 = drgs.filter((g) => g.cases >= 30);
  const points: Point[] = drgs30.map((g) => ({
    x: g.mean_los_days, y: g.cost_full / g.cases, name: g.complications ? `${g.disease}, complications: ${g.complications.toLowerCase()}` : g.disease,
    detail: `${g.drg}. ${fmt.int(g.cases)} cases.`,
  }));

  const cap = [...capacity].sort((a, b) => b.unused_capacity_cost - a.unused_capacity_cost)
    .map((c) => ({ name: c.cost_centre_name, value: c.unused_capacity_cost, note: `${fmt.pct(c.utilisation, 0)} of capacity used` }));
  const refs = (data.reference_unit_costs as { unit: string; reference: number; hospital: number; ratio: number }[]);

  return (
    <>
      <StepHero n={4} does={`Every euro the hospital spent in ${site.period.year} is traced to the patients it was spent on, disease by disease.`} />

      <Container>
        <PlainMethods n={4} title="From the accounts to the patients in three moves"
          items={[{
            text: <>The accounts say what the hospital paid, but not for whom. Three moves answer that. First, each cost goes to
              the department where the work was done: a surgeon’s pay follows the hours in theatre. Then shared services,
              such as cleaning and IT, are spread over the departments they work for. Last, the cost of a department is shared
              out over its patients by what they used: days, minutes, tests, implants.</>,
            figures: [
              { value: fmt.eurM(ledger), label: `in the accounts of ${site.period.year}` },
              { value: fmt.int(visits), label: "stays and visits it is traced to" },
              { value: fmt.eur(data.s5.max_abs_difference, 2), label: "left without an explanation" },
            ],
            before: "The German DRG system is built on cost data that hospitals collect this way.",
            terms: "full absorption costing, reciprocal allocation, InEK cost matrix",
          }]}
          practice={<>The accounts stop at the department. Only the next two levels show which work and which disease stand
            behind a cost.</>} />

        <Section id="result" eyebrow="The result" className="pt-6" title={`${GROUPS_HALF} of ${GROUPS_ALL} disease groups make up half of the cost of stays and day cases`}>
          <div className="rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8">
            <CostDashboard diseases={top} cases={caseBars(GROUPS_HALF)} levels={levelDots()} half={GROUPS_HALF} groups={GROUPS_ALL} />
            <p className="mt-6 border-t border-line pt-4 text-xs leading-relaxed text-muted">
              {fmt.int(d.cases)} inpatient and day cases of {site.period.year}, full cost {fmt.eurM(L5.cost_full)}. A disease group is a
              DRG (diagnosis-related group) without its split by complications. COPD is a chronic lung disease. No figure covers fewer than {MIN_CELL} cases;
              an area that fewer cases of a group used is left out of its bar. Synthetic data.
            </p>
            <details className="group mt-2 text-sm">
              <summary className="cursor-pointer select-none text-xs font-medium text-accent hover:underline">
                <span className="group-open:hidden">Show the numbers</span>
                <span className="hidden group-open:inline">Hide the numbers</span>
              </summary>
              <div className="mt-3">
                <DataTable dense caption="Cost by disease group" rows={top} columns={[
                  { key: "disease", label: "Disease group" },
                  { key: "cases", label: "Cases", align: "right", render: (r) => fmt.int(r.cases) },
                  { key: "cost_full", label: "Full cost", align: "right", render: (r) => fmt.eur(r.cost_full) },
                  { key: "cumulative_share", label: "Running share", align: "right", render: (r) => fmt.pct(r.cumulative_share, 1) },
                  { key: "mean_cost_full", label: "Cost per case", align: "right", render: (r) => fmt.eur(r.mean_cost_full) },
                  { key: "q", label: "Middle half of the cases", align: "right", render: (r) => `${fmt.eur(r.cost_q1)} – ${fmt.eur(r.cost_q3)}` },
                  { key: "mean_los_days", label: "Days", align: "right", render: (r) => fmt.num(r.mean_los_days, 1) },
                ]} />
              </div>
            </details>
          </div>
        </Section>

        <Section id="matters" eyebrow="What it shows" title="What a hospital can do with it" className="pt-6">
          <div className="grid gap-10 md:grid-cols-3">
            <Insight value={`${GROUPS_HALF} of ${GROUPS_ALL}`} title="Start with a few diseases">
              {DISEASES[0].disease}, {DISEASES[1].disease.toLowerCase()} and {DISEASES[2].disease.toLowerCase()} lead the list: they are
              common, and patients stay about a week or longer.
            </Insight>
            <Insight value={`${fmt.pct(areaShare(hip.base_drg, "Ward"), 0)} ward`} title="Know what drives each one">
              Surgery for a hip fracture costs {fmt.eur(hip.mean_cost_full)}, most of it on the ward. A planned hip replacement
              costs {fmt.eur(joint.mean_cost_full)}, {fmt.pct(areaShare(joint.base_drg, "Theatre and anaesthesia"), 0)} of it in theatre. One
              depends on beds, the other on theatre time.
            </Insight>
            <Insight value={`${fmt.num(sepsis.major.mean_cost_full / sepsis.none.mean_cost_full, 1)} times`} title="Look at complications">
              Sepsis with major complications costs {fmt.eur(sepsis.major.mean_cost_full)}, without
              complications {fmt.eur(sepsis.none.mean_cost_full)}. For a planned hip replacement the gap is only {fmt.pct(jointGap, 0)}.
            </Insight>
          </div>
        </Section>

        <section id="tableau" aria-labelledby="tableau-title" className="scroll-mt-28 pb-12 pt-6">
          <div className="grid items-center gap-x-14 gap-y-8 lg:grid-cols-[1fr_35rem]">
            <div>
              <Eyebrow>In Tableau</Eyebrow>
              <h2 id="tableau-title" className="mt-3 font-display text-3xl font-semibold leading-tight text-ink sm:text-[2.125rem]">The same analysis as a Tableau dashboard</h2>
              <p className="mt-4 text-[1.0625rem] leading-relaxed">
                The model writes this workbook itself, from the same figures. It opens in the free Tableau Public
                app: <a className="text-accent underline" href={repoFile("bi/dashboards/drg_cost_analysis/drg_cost_analysis.twbx")}>get the workbook</a>.
              </p>
              <p className="mt-3 text-sm text-muted">Click the picture to enlarge it. The workbook holds totals and means only, no single case.</p>
            </div>
            <a href={TABLEAU_PICTURE} aria-label="Open the picture of the Tableau dashboard in full size"
              className="block overflow-hidden rounded-2xl bg-white p-2 shadow-sm ring-1 ring-black/[0.06] transition-shadow hover:shadow-md">
              <img src={TABLEAU_PICTURE} width={2100} height={1500} loading="lazy" decoding="async" className="h-auto w-full"
                alt={`Tableau dashboard "DRG cost analysis: what treatment costs, and why" with three charts: the full cost of the ${GROUPS_HALF} largest disease groups, the mean cost of one case by area of the hospital, and the mean cost of one case by level of complications.`} />
            </a>
          </div>
        </section>
      </Container>

      <Specialists title="How the cost was calculated and checked"
        intro={<>The method is the one German hospitals use to report their costs (InEK), explained in
          the <a className="text-accent underline" href={repoFile("docs/methods/L5_costing.md")}>L5 method document</a>.</>}>
        <DeepDive id="check" title="Checked: not one cent lost" meta="2 checks"
          summary={`The ledger of ${fmt.eurM(ledger)} adds up to the cent, and the cost lands where the work was done.`}>
          <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
            <div className="rounded-2xl bg-white p-6 ring-1 ring-black/[0.06] sm:p-8">
              <h3 className="text-lg font-semibold text-ink">The ledger adds up to the cent</h3>
              <p className="mt-1 text-sm text-muted">{methodLabel.inek_reciprocal}. The same holds for all {L5.methods} methods.</p>
              <table className="mt-5 w-full border-collapse text-sm">
                <caption className="sr-only">Reconciliation of the ledger, {methodLabel.inek_reciprocal}</caption>
                <tbody>
                  {recRecip.map((r) => {
                    const first = r.line_no === 1, last = r.line_no === 8;
                    return (
                      <tr key={r.line_no} className={last ? "border-t-2 border-ink" : first ? "border-b border-line" : ""}>
                        <th scope="row" className={`py-1.5 pr-4 text-left align-top ${first || last ? "font-semibold text-ink" : "font-normal"}`}>
                          {last ? "Difference" : first ? `Ledger of ${site.period.year}` : <><span className="text-muted">less </span>{r.line}</>}
                        </th>
                        <td className={`whitespace-nowrap py-1.5 text-right align-top tnum ${first || last ? "font-semibold text-ink" : ""}`}>
                          {first || last ? fmt.eur(r.amount, 2) : `− ${fmt.eur(r.amount, 2)}`}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <p className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <Verdict pass={data.s5.pass} /> <span className="text-muted">Success criterion S5: largest difference {fmt.eur(data.s5.max_abs_difference, 2)} over {data.s5.methods} methods.</span>
              </p>
            </div>
            <div className="rounded-2xl bg-white p-6 ring-1 ring-black/[0.06] sm:p-8">
              <h3 className="text-lg font-semibold text-ink">Cost on the wrong cost centre, against the truth</h3>
              <p className="mt-1 text-sm text-muted">The simulation records where every hour was worked and every kilowatt-hour used.</p>
              <p className="mt-5 text-xs font-semibold uppercase tracking-[0.14em] text-muted">Personnel</p>
              <div className="mt-3">
                <MiniBars max={Math.max(data.personnel.misplaced_as_paid, data.energy.misplaced_floor_area)} rows={[
                  { label: "As paid by payroll", value: data.personnel.misplaced_as_paid },
                  { label: "Following the roster", value: data.personnel.misplaced_hours_as_booked },
                  { label: "Flagged bookings corrected", value: data.personnel.misplaced_hours_corrected },
                ]} />
              </div>
              <p className="mt-6 text-xs font-semibold uppercase tracking-[0.14em] text-muted">Energy</p>
              <div className="mt-3">
                <MiniBars max={Math.max(data.personnel.misplaced_as_paid, data.energy.misplaced_floor_area)} rows={[
                  { label: "By floor area alone", value: data.energy.misplaced_floor_area },
                  { label: "By zone meters, then floor area", value: data.energy.misplaced_zone_meters },
                ]} />
              </div>
              <p className="mt-5 text-sm leading-relaxed text-muted">
                The bookings were flagged by a data-quality check on the platform (step 3). Energy improves with meters but
                stays imperfect: the model meters zones, not rooms.
              </p>
            </div>
          </div>
        </DeepDive>

        <DeepDive id="step1" title="Move 1: cost to where it was used" meta="2 charts"
          summary={`As paid, ${fmt.pct(data.personnel.misplaced_as_paid, 1)} of the personnel cost sits with the wrong department; by hours worked, ${fmt.pct(data.personnel.misplaced_hours_as_booked, 1)}.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            The ledger books a salary on the cost centre that pays the employee. But surgeons paid by a ward operate in the
            theatres, internists cover the emergency department, ward physicians hold the clinics. InEK asks that clinical
            personnel cost follow the time worked; the model spreads each employee’s pay over the roster hours. Energy is
            booked centrally and spread by zone meters, then floor area.
          </p>
          <div className="grid gap-6 lg:grid-cols-2">
            <ChartCard title="Share of cost on the wrong cost centre, against the truth"
              note={`Following the roster cuts the error from ${fmt.pct(data.personnel.misplaced_as_paid, 0)} to ${fmt.pct(data.personnel.misplaced_hours_as_booked, 1)}; correcting the bookings the platform flagged, to ${fmt.pct(data.personnel.misplaced_hours_corrected, 1)}.`}
              source="Move 1 of the costing compared with the hours and consumption the simulation recorded."
              table={<DataTable dense caption="Share of cost on the wrong cost centre" rows={step1} columns={[
                { key: "name", label: "Cost and key" }, { key: "note", label: "How", render: (r) => <span className="text-xs">{r.note}</span> },
                { key: "value", label: "Misplaced", align: "right", render: (r) => fmt.pct(r.value, 2) },
              ]} />}>
              <BarChart data={step1} v="pct1" label="Bar chart of the share of cost on the wrong cost centre for five ways of booking personnel and energy cost." />
            </ChartCard>
            <ChartCard title="Physician cost by cost centre"
              note={<>Summed over cost centres, {fmt.pct(misplaced("booked"), 1)} of physician cost sits in the wrong place as paid, and {fmt.pct(misplaced("costing"), 1)} after move 1. Theatres, clinics and the catheter laboratory pay no physicians at all.</>}
              source="Payroll as booked, move 1 of the costing, and the truth of the simulation."
              table={<DataTable dense caption="Physician cost by cost centre" rows={phys} columns={[
                { key: "cost_centre", label: "Cost centre", render: (r) => <span className="font-mono text-xs">{r.cost_centre}</span> },
                { key: "booked", label: "As paid", align: "right", render: (r) => fmt.eur(r.booked) },
                { key: "costing", label: "After move 1", align: "right", render: (r) => fmt.eur(r.costing) },
                { key: "truth", label: "Truth", align: "right", render: (r) => fmt.eur(r.truth) },
              ]} />}>
              <BarChart data={phys.map((r) => ({ name: r.cost_centre, value: r.booked - r.truth, note: `as paid ${fmt.eur(r.booked)}, truth ${fmt.eur(r.truth)}` }))
                .sort((a, b) => b.value - a.value)} v="eurM" label="Bar chart of physician cost as paid minus the true cost, by cost centre." />
              <p className="mt-2 text-xs text-muted">Bars: cost as paid minus true cost. Right of zero, a cost centre pays for work done elsewhere.</p>
            </ChartCard>
          </div>
        </DeepDive>

        <DeepDive id="step2" title="Move 2: shared services, spread in three ways" meta="1 chart"
          summary={`Direct, step-down and reciprocal allocation: the simplest is off by up to ${fmt.pct(data.allocation.max_relative_spread, 1)} for one department.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Buildings, cleaning, administration, IT, the pharmacy and sterile supply serve the clinical cost centres, and each
            other. The direct method ignores the services between them; the step-down method counts them in one direction;
            the reciprocal method solves the system of equations and counts them all. Step-down and reciprocal differ by at
            most {fmt.pct(data.allocation.max_step_down_vs_reciprocal, 2)} per cost centre; the direct method by up to{" "}
            {fmt.pct(data.allocation.max_relative_spread, 1)}.
          </p>
          <ChartCard title="Full cost of each clinical cost centre: direct against reciprocal allocation"
            note="The day care unit gains most when services between overhead cost centres are counted: medical records and the pharmacy pass on what they receive."
            source="Cost allocation of the model, three methods."
            table={<DataTable dense caption="Full cost by allocation method" rows={alloc} columns={[
              { key: "name", label: "Cost centre" },
              { key: "full_cost_direct", label: "Direct", align: "right", render: (r) => fmt.eur(r.full_cost_direct) },
              { key: "full_cost_step_down", label: "Step-down", align: "right", render: (r) => fmt.eur(r.full_cost_step_down) },
              { key: "full_cost_reciprocal", label: "Reciprocal", align: "right", render: (r) => fmt.eur(r.full_cost_reciprocal) },
            ]} />}>
            <BarChart data={allocDiff} v="signedPct1" label="Bar chart of the relative difference between direct and reciprocal allocation for each clinical cost centre." />
          </ChartCard>
        </DeepDive>

        <DeepDive id="step3" title="Move 3: from the departments to the patients" meta="1 chart"
          summary={`${fmt.int(d.cases)} DRG cases, each split by department and by type of cost.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Clinical cost centres charge their cost to the visits by reference variables: days on the ward, nursing
            minutes of the nursing classification, minutes in theatre, points of the laboratory and imaging catalogues. The
            result, per case, is the matrix in which German calculation hospitals deliver their data: cost-centre groups by
            cost-type groups. Depreciation is kept apart, because InEK leaves investment cost out.
          </p>
          <ChartCard title="Mean cost per DRG case by cost-centre group and cost-type group"
            note="Darker cells cost more per case. Nursing on the normal wards and non-medical infrastructure are the largest cells. The columns are InEK’s cost-type groups, named under “Show the numbers”."
            source={`InEK cost matrix over ${fmt.int(d.cases)} DRG cases.`}
            table={<DataTable dense caption="Cost-type groups" rows={cols.map((k) => ({ k, v: (data.cost_type_groups as Record<string, string>)[k] }))} columns={[
              { key: "k", label: "Group", render: (r) => <span className="font-mono text-xs">{r.k}</span> }, { key: "v", label: "Cost type" },
            ]} />}>
            <Heatmap rows={rows.map((r) => r.v)} cols={cols} cells={cells} v="eur"
              label={`Heatmap of the mean cost per DRG case for ${rows.length} cost-centre groups and ${cols.length} cost-type groups.`} />
          </ChartCard>
        </DeepDive>

        <DeepDive id="reconciliation" title="The ledger, line by line, for all four methods" meta="1 table"
          summary="Three InEK allocation methods and time-driven ABC, each reconciled to the cent.">
          <p className="mb-4 max-w-3xl text-sm text-muted">
            InEK spreads all cost over the visits that came; time-driven ABC charges only the time used and
            leaves {fmt.eurM(unusedTdabc)} ({fmt.pct(unusedTdabc / ledger, 1)} of the ledger) as unused capacity. <Verdict pass={data.s5.pass} />
          </p>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable caption="Reconciliation of the ledger by method" rows={recRows} columns={[
              { key: "line", label: "Line", render: (r) => <span className={r.bold ? "font-semibold text-ink" : ""}>{r.line}</span> },
              ...METHODS.map((m) => ({ key: m, label: methodLabel[m] ?? m, align: "right" as const,
                render: (r: Record<string, unknown>) => <span className={r.bold ? "font-semibold text-ink" : ""}>{r[m] === null ? "–" : fmt.eur(Number(r[m]), 2)}</span> })),
            ]} />
          </div>
        </DeepDive>

        <DeepDive id="flow" title="What the money was spent on, and for whom" meta="1 chart"
          summary={`Cost type, department and kind of visit: ${fmt.pct(into("Normal wards"), 0)} of the cost passes through the wards.`}>
          <ChartCard title={`Full cost of ${fmt.eurM(data.sankey.total)}: cost type → department → visit`}
            note="Hover a band for its amount. Reciprocal allocation."
            source={<>Case costing of the model. {fmt.eur(rec.find((r) => r.method === "inek_reciprocal" && r.line_no === 7)!.amount, 2)} of laboratory work could not be linked to a visit.</>}
            table={<DataTable dense caption="Cost flows" rows={data.sankey.links} columns={[
              { key: "source", label: "From" }, { key: "target", label: "To" },
              { key: "value", label: "Amount", align: "right", render: (r) => fmt.eur(r.value) },
            ]} />}>
            <SankeyChart nodes={sankeyNodes} links={data.sankey.links} height={560} v="eurM"
              label="Sankey diagram of the full cost from cost types through clinical cost-centre groups to the kinds of visit." />
          </ChartCard>
        </DeepDive>

        <DeepDive id="group" title="One disease group in detail: hip fracture" meta="2 charts · 1 table"
          summary={`${fmt.int(gc.cases)} cases, ${fmt.eur(gc.mean_full)} each on average: the parts, the spread and the DRGs.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Every emergency stay for a hip fracture that was {gc.scope}, operated or not. These are {fmt.int(gc.cases)} of
            the {fmt.int(g.cases)} stays that step 1 counts; the others began in {Number(site.period.year) - 1} or have no claim yet.
            The chart above holds the operated cases only, so its mean is higher.
          </p>
          <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
            <div className="rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8">
              <h3 className="text-lg font-semibold text-ink">What a case is made of</h3>
              <p className="mt-1 mb-5 text-sm text-muted">Mean full cost {fmt.eur(gc.mean_full)}, the emergency visit included.</p>
              <CaseBar groups={caseGroups} cost={gc.mean_full}
                label={`Bar: mean full cost of a hip-fracture case, ${fmt.eur(gc.mean_full)}, split by department.`} />
            </div>
            <div className="rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8">
              <h3 className="text-lg font-semibold text-ink">No two cases cost the same</h3>
              <p className="mt-1 text-sm text-muted">Full cost per case across the {fmt.int(gc.cases)} cases.</p>
              <Spread q={gc.quantiles} />
            </div>
          </div>
          <div className="mt-6 rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8">
            <DataTable dense caption="Hip-fracture cases by DRG" rows={gc.by_drg} columns={[
              { key: "label", label: "DRG", render: (r) => <span className="text-sm">{r.drg === "other" ? `Other DRGs (${r.categories})` : r.label}{r.drg !== "other" && <span className="ml-2 font-mono text-xs text-muted">{r.drg}</span>}</span> },
              { key: "cases", label: "Cases", align: "right", render: (r) => fmt.int(r.cases) },
              { key: "mean_full", label: "Cost per case", align: "right", render: (r) => fmt.eur(r.mean_full) },
            ]} />
          </div>
        </DeepDive>

        <DeepDive id="drg" title="Every DRG: days in hospital and cost" meta="1 chart · 1 table"
          summary={`The ${drgs30.length} DRGs with at least 30 cases, and why a cost per day is not enough.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            The longer the stay, the dearer the case, but days do not explain everything: at the same length of stay, operations
            and intensive care set DRGs apart. That is why each case is costed from the services it used.
          </p>
          <ChartCard title="Mean length of stay and mean full cost, per DRG"
            note="Each point is a DRG with at least 30 cases. Hover a point for its name."
            source={"DRG costing of the model, full cost with depreciation."}
            table={<DataTable dense caption="DRGs" rows={drgs30} columns={[
              { key: "drg", label: "DRG", render: (r) => <span className="font-mono text-xs">{r.drg}</span> },
              { key: "drg_label", label: "Label", render: (r) => <span className="text-xs">{r.drg_label}</span> },
              { key: "cases", label: "Cases", align: "right", render: (r) => fmt.int(r.cases) },
              { key: "mean_los_days", label: "Days", align: "right", render: (r) => fmt.num(r.mean_los_days, 1) },
              { key: "cost_full", label: "Cost per case", align: "right", render: (r) => fmt.eur(r.cost_full / r.cases) },
            ]} />}>
            <ScatterChart points={points} xf="num1" yf="eur" xName="Mean days in hospital" yName="Mean full cost per case" height={420}
              label={`Scatter plot of mean full cost against mean length of stay for ${points.length} DRGs.`} />
          </ChartCard>
          <div className="mt-6">
            <Callout title="Why a cost per day misleads">
              The simplest method divides the cost of all DRG cases by their days. It misses a case’s cost by{" "}
              {fmt.pct(d.per_diem_mape, 1)} on average; for {data.drg_per_diem_off_20pct.drgs} of the{" "}
              {data.drg_per_diem_off_20pct.of} DRGs with at least 30 cases the mean is off by more than 20%. It puts operative
              cases at {fmt.num(partition("O").per_diem_to_inek, 2)} of their InEK cost
              and medical cases at {fmt.num(partition("M").per_diem_to_inek, 2)}, so the resources an
              operation needs would stay out of sight.
            </Callout>
          </div>
        </DeepDive>

        <DeepDive id="capacity" title="Capacity kept ready" meta="2 charts · 1 table"
          summary="Unused capacity by cost centre, unit costs against the reference, cost by kind of visit.">
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Time-driven activity-based costing (Kaplan and Anderson, 2004) charges each visit the minutes it used, at a rate
            per minute of practical capacity. What remains is the cost of capacity that stood ready but was not used:{" "}
            {fmt.eurM(unusedTdabc)} in {site.period.year}. InEK spreads this cost over the patients who came; time-driven ABC
            shows it.
          </p>
          <div className="grid gap-6 lg:grid-cols-2">
            <ChartCard title="Cost of unused capacity by cost centre"
              note={<>Largest: {cap.slice(0, 4).map((c) => `${c.name}, ${c.note.replace(" of capacity used", " used")}`).join("; ")}.</>}
              source={"Capacity costing of the model, time-driven ABC."}
              table={<DataTable dense caption="Capacity by cost centre" rows={capacity} columns={[
                { key: "cost_centre_name", label: "Cost centre" },
                { key: "utilisation", label: "Used", align: "right", render: (r) => fmt.pct(r.utilisation, 1) },
                { key: "capacity_cost", label: "Capacity cost", align: "right", render: (r) => fmt.eur(r.capacity_cost) },
                { key: "unused_capacity_cost", label: "Unused", align: "right", render: (r) => fmt.eur(r.unused_capacity_cost) },
              ]} />}>
              <BarChart data={cap} v="eurK" label="Bar chart of the cost of unused capacity by cost centre." />
            </ChartCard>
            <ChartCard title="The hospital’s unit costs against the reference"
              note="The hospital’s own InEK cost per unit, without individual costs and depreciation, divided by the national reference cost the DRG weights are built on. Above 1, dearer than the reference."
              source="Reference unit costs are synthetic; hospital cost from the run."
              table={<DataTable dense caption="Unit costs" rows={refs} columns={[
                { key: "unit", label: "Unit" },
                { key: "reference", label: "Reference", align: "right", render: (r) => fmt.eur(r.reference, 2) },
                { key: "hospital", label: "Hospital", align: "right", render: (r) => fmt.eur(r.hospital, 2) },
                { key: "ratio", label: "Ratio", align: "right", render: (r) => fmt.num(r.ratio, 2) },
              ]} />}>
              <BarChart data={refs.map((r) => ({ name: r.unit, value: r.ratio, note: `hospital ${fmt.eur(r.hospital, 2)}, reference ${fmt.eur(r.reference, 2)}` }))}
                v="num2" refs={[{ value: 1, label: "reference" }]} label="Bar chart of the ratio of the hospital’s unit costs to the reference unit costs." />
            </ChartCard>
          </div>
          <div className="mt-6 rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable caption="Cost by kind of visit" rows={data.cases} columns={[
              { key: "case_type", label: "Visits", render: (r) => CASE_TYPE[r.case_type] ?? r.case_type },
              { key: "cases", label: "Number", align: "right", render: (r) => fmt.int(r.cases) },
              { key: "cost_full", label: "Full cost (InEK)", align: "right", render: (r) => fmt.eur(r.cost_full) },
              { key: "per", label: "Per visit", align: "right", render: (r) => fmt.eur(r.cost_full / r.cases) },
              { key: "cost_tdabc", label: "Time-driven ABC", align: "right", render: (r) => fmt.eur(r.cost_tdabc) },
            ]} />
          </div>
        </DeepDive>
      </Specialists>

      <Container className="pt-16">
        <StepPager n={4} />
      </Container>
    </>
  );
}
