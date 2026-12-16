import type { Metadata } from "next";
import Link from "next/link";
import { ColumnTraces, LineageExplorer } from "@/components/LineageExplorer";
import { BarChart } from "@/components/charts/Charts";
import { Callout, ChartCard, Container, DataTable, Legend, Section, Verdict } from "@/components/ui";
import { DeepDive, Insight, PlainMethods, Specialists, StepHero, StepPager } from "@/components/story";
import { SYSTEMS } from "@/lib/chain";
import { C } from "@/lib/chart";
import { MIN_CELL } from "@/lib/cohort";
import { SYSTEM_SHORT } from "@/lib/glossary";
import { fmt, million } from "@/lib/format";
import { DEFECTS, DEFECT_TYPE_KEY } from "@/lib/labels";
import { repoFile } from "@/lib/site";
import data from "@data/platform.json";
import site from "@data/site.json";

// The page reads in four parts: what the step does, its two methods in plain words, the result
// in one picture, and what a hospital can do with it. The layers, the patient index, every check
// and every rule are folded at the end.

export const metadata: Metadata = {
  title: "Data platform",
  description: "Can the data of a hospital be trusted? How errors are found, how a patient who was registered twice is recognised, and how well both work, in a synthetic hospital.",
};

type Layer = { key: string; label: string; what: string; tables: number; rows: number; models: number };
type Node = { id: string; layer: string | null; type: string | null };
type Trace = { model: string; column: string; models: string[]; through: string[]; from: string[] };
type Dq = { check_id: string; category: string; entity: string; rule: string; systems: string; records: number;
  findings: number; handled: number; needs_action: number };
type Defect = { defect_type: string; checks: string; planted: number; observable: number; detected: number; recall: number;
  findings: number; true_findings: number; precision: number };
type Rule = { rule_id: string; entity_type: string; rule: string; formula: string | null; instances: number; violated: number;
  inconclusive: number; violation_rate: number; robustness_median_min: number | null };
type Param = { field: string; level: string; m: number; u: number; weight: number };
type Pattern = { fields: Record<string, string> | null; patterns?: number; decision: string; pairs: number;
  same_person: number | null; weight: number | null; probability: number | null };

const FIELDS: [string, string][] = [["insurance", "Insurance number"], ["birth", "Birth date"], ["sex", "Sex"], ["region", "Region"], ["insurer", "Insurer"]];
const LEVEL: Record<string, string> = {
  agree: "agree", disagree: "disagree", missing: "one missing", exact: "exact", one_day: "one day apart",
  day_month_swapped: "day and month swapped", other: "different",
};
const PARAM_FIELD: Record<string, string> = { insurance_no: "Insurance number", birth_date: "Birth date", sex: "Sex", region: "Region", insurer: "Insurer" };
const DECISION: Record<string, { label: string; cls: string }> = {
  match: { label: "Linked", cls: "bg-accent text-white" },
  review: { label: "Review", cls: "bg-amber-100 text-amber-900 ring-1 ring-amber-300" },
  "non-match": { label: "Kept apart", cls: "bg-plane text-body ring-1 ring-line" },
};

/** How one field of two records compares, as a small labelled mark. */
function Level({ level }: { level: string }) {
  const good = level === "agree" || level === "exact";
  const near = level === "one_day" || level === "day_month_swapped";
  const miss = level === "missing";
  const cls = good ? "bg-accent-soft text-accent-strong ring-accent-line" : near ? "bg-amber-50 text-amber-900 ring-amber-300"
    : miss ? "bg-white text-muted ring-slate-300" : "bg-slate-100 text-slate-600 ring-slate-200";
  const mark = good ? "=" : near ? "≈" : miss ? "?" : "≠";
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded px-1.5 py-0.5 text-xs ring-1 ${cls}`}>
      <span aria-hidden="true" className="font-semibold">{mark}</span>{LEVEL[level] ?? level}
    </span>
  );
}

/** Agreement patterns of candidate pairs: how the five fields compare, the weight, the pairs, the decision. */
function Patterns({ rows, caption }: { rows: Pattern[]; caption: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[52rem] border-collapse text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-line text-left">
            {FIELDS.map(([, label]) => <th key={label} scope="col" className="py-2 pr-3 font-semibold text-ink">{label}</th>)}
            <th scope="col" className="py-2 pr-3 text-right font-semibold text-ink">Weight</th>
            <th scope="col" className="py-2 pr-3 text-right font-semibold text-ink">Pairs</th>
            <th scope="col" className="py-2 pr-3 text-right font-semibold text-ink">Same person</th>
            <th scope="col" className="py-2 font-semibold text-ink">Decision</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line/70 last:border-0">
              {r.fields
                ? FIELDS.map(([k]) => <td key={k} className="py-2 pr-3"><Level level={r.fields![k]} /></td>)
                : <td colSpan={5} className="py-2 pr-3 text-muted">{r.patterns} other patterns, each with fewer than {MIN_CELL} pairs</td>}
              <td className="py-2 pr-3 text-right tnum">{r.weight === null ? "–" : fmt.signed(r.weight, 1)}</td>
              <td className="py-2 pr-3 text-right tnum">{fmt.int(r.pairs)}</td>
              <td className="py-2 pr-3 text-right tnum">{r.same_person === null ? `under ${MIN_CELL}` : fmt.int(r.same_person)}</td>
              <td className="py-2"><span className={`rounded px-2 py-0.5 text-xs font-medium ${DECISION[r.decision]?.cls ?? ""}`}>{DECISION[r.decision]?.label ?? r.decision}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Every kind of hidden error: the share that was found as a bar, the counts beside it. */
function ErrorsFound({ rows }: { rows: Defect[] }) {
  return (
    <>
      <Legend items={[{ label: "Found", color: C.s1, kind: "box" }, { label: "Not found", color: C.greyLight, kind: "box" }]} />
      <ul className="mt-4 space-y-3 md:space-y-2.5">
        {[...rows].sort((a, b) => b.observable - a.observable).map((r) => {
          const name = DEFECTS[DEFECT_TYPE_KEY[r.defect_type]]?.plain ?? r.defect_type;
          return (
            <li key={r.defect_type} title={`${name}: ${fmt.int(r.detected)} of ${fmt.int(r.observable)} found, ${fmt.pct(r.recall, 1)}`}
              className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 text-sm md:grid-cols-[17rem_1fr_7.5rem]">
              <span className="leading-tight text-ink">{name}</span>
              <span className="col-span-2 row-start-2 flex h-4 gap-[2px] md:col-span-1 md:row-start-auto">
                <span className="rounded-[3px]" style={{ width: `${100 * r.recall}%`, background: C.s1 }} />
                {r.recall < 1 && <span className="grow rounded-[3px]" style={{ background: C.greyLight }} />}
              </span>
              <span className="whitespace-nowrap text-right tnum"><span className="font-semibold text-ink">{fmt.int(r.detected)}</span> of {fmt.int(r.observable)}</span>
            </li>
          );
        })}
      </ul>
    </>
  );
}

const CATEGORY: Record<string, string> = { conformance: "Conformance", completeness: "Completeness", plausibility: "Plausibility" };

export default function PlatformPage() {
  const layers = data.layers as unknown as Layer[];
  const lin = data.lineage as unknown as { target: string; nodes: Node[]; edges: [string, string][]; columns: Trace[] };
  const dq = data.dq as unknown as Dq[];
  const defects = data.defect_types as unknown as Defect[];
  const rules = data.rules as unknown as Rule[];
  const params = data.empi_parameters as unknown as Param[];
  const patterns = data.empi_patterns as unknown as Pattern[];
  const near = patterns.filter((r) => r.decision !== "non-match" || (r.fields && (r.weight ?? -1e9) > 0));
  const nearPairs = near.reduce((a, r) => a + r.pairs, 0);
  const swapped = patterns.find((r) => r.decision === "match" && r.fields?.birth === "day_month_swapped");
  const s4 = data.s4;
  const pi = data.patient_index;
  const L4 = site.layers.L4;
  const scorecard = (data.scorecard as { source_system: string; records: number; findings: number }[])
    .map((r) => ({ key: r.source_system, name: SYSTEM_SHORT[r.source_system] ?? r.source_system, value: (1000 * r.findings) / r.records,
      note: `${fmt.int(r.findings)} findings in ${fmt.int(r.records)} records checked` }))
    .sort((a, b) => b.value - a.value);
  const review = pi.match_or_review.pairs - pi.match.pairs;
  const reviewTrue = pi.match_or_review.true - pi.match.true;
  const dupMissed = defects.find((d) => d.defect_type === "duplicate_patient");
  const rd = data.rule_details;
  const worstSystem = scorecard[0];
  const lab = data.lab_linkage;

  const missed = s4.observable - s4.detected;
  // The text names what was missed, why beds were taken twice, how many laboratory patients were linked
  // to the right visit and the system with the most errors: it stands only while the data say so.
  if (!dupMissed || dupMissed.observable - dupMissed.detected !== missed) throw new Error("errors other than double registrations were missed: rewrite the result of the platform page");
  if (rd.r05_bed_conflicts.explained_by_late_discharge !== rd.r05_bed_conflicts.conflicts) throw new Error("not every bed conflict is a late discharge entry");
  if (pi.match.true !== pi.match.pairs) throw new Error("the patient index joined two different persons");
  if (lab.linked_correct !== lab.linked) throw new Error("a laboratory patient was linked to the wrong visit");
  if (worstSystem.key !== "pas") throw new Error("the admissions system no longer has the most errors per record");
  const checks = rules.reduce((a, r) => a + r.instances, 0);

  return (
    <>
      <StepHero n={3} does={`All records of the ${SYSTEMS.toLowerCase()} systems arrive in one place. The platform marks the errors and finds patients who were registered twice.`} />

      <Container>
        <PlainMethods n={3} title="Two ways to find what is wrong"
          items={[
            {
              text: <>A patient can be registered twice, in a hurry or without the insurance card. Comparing every record with
                every other one would take far too long. So each record first gets a short fingerprint, and only records with
                similar fingerprints are compared. Every detail that agrees then earns points, such as the birth date or the
                insurance number. Enough points mean one patient; in doubt, a person decides.</>,
              figures: [
                { value: million(pi.possible_pairs), label: "pairs of records are possible" },
                { value: fmt.int(pi.candidate_pairs), label: "look alike and are compared" },
                { value: fmt.int(pi.match_or_review.pairs), label: `have enough points: ${fmt.int(pi.match.pairs)} are joined, ${fmt.int(review)} go to a person` },
              ],
              before: "There the same idea found film viewers with similar taste.",
              terms: "MinHash, locality-sensitive hashing, Fellegi–Sunter scoring",
            },
            {
              text: <>Some errors only show in the order of events: a bed is given to a new patient before the last one has left.
                Rules like this are checked at every event the systems recorded. The answer is more than yes or no. It also says by how
                many minutes a rule was kept or missed, so a small delay looks different from a real problem.</>,
              figures: [
                { value: `${rules.length} rules`, label: "such as: no result before its order" },
                { value: million(checks), label: "checks, one for each event a rule is about" },
                { value: fmt.int(rd.r05_bed_conflicts.conflicts), label: "beds that look taken twice" },
              ],
              before: "There rules of this kind guide a ship and a car in a simulation.",
              terms: "metric first-order temporal logic, robustness",
            },
          ]}
          practice={<>Otherwise a meeting is about whose number is right, not about what to do. Here <a className="text-accent underline" href={repoFile("bi/metrics.yaml")}>one dictionary</a> defines every figure, and all reports use it.</>} />

        <Section id="result" eyebrow="The result" title="Almost every hidden error was found" className="pt-6">
          <div className="grid gap-8 rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8 xl:grid-cols-[20rem_1fr] xl:gap-14">
            <div>
              <p className="font-display text-5xl font-semibold text-ink tnum">{fmt.pct(s4.recall, 1)}</p>
              <p className="mt-3 leading-relaxed">
                of the {fmt.int(s4.observable)} errors hidden in the data were found. The platform was not told where they are.
                When it raised an alarm, it was right {fmt.pct(s4.precision, 1)} of the time.
              </p>
              <p className="mt-4 border-l-2 border-accent/30 pl-4 text-[0.9375rem] leading-relaxed">
                <span className="font-semibold text-ink">And the other {fmt.int(missed)}?</span> All are double registrations,
                almost all known only from a booked appointment. They can be joined once the patient arrives and registers.
              </p>
            </div>
            <figure className="min-w-0">
              <figcaption>
                <p className="font-semibold text-ink">Share of the hidden errors found, by kind</p>
                <p className="mb-4 mt-0.5 text-sm leading-snug text-muted">The {defects.length} kinds of error put into the records on purpose in step 1.</p>
              </figcaption>
              <ErrorsFound rows={defects} />
            </figure>
          </div>
        </Section>

        <Section id="matters" eyebrow="What it shows" title="What a hospital can do with it" className="pt-6">
          <div className="grid gap-10 md:grid-cols-3">
            <Insight value={fmt.int(rd.r05_bed_conflicts.conflicts)} title="Beds that look taken twice">
              Every time, the first patient had left and the discharge was typed in late. The cure is a ward routine, not more beds.
            </Insight>
            <Insight value={fmt.pct(lab.linked / lab.lis_patients_without_mrn, 1)} title="Laboratory results find their patient">
              Requests on paper reach the laboratory without a record number. {fmt.int(lab.linked)} of {fmt.int(lab.lis_patients_without_mrn)} such
              patients were linked, all to the right visit; a person looks at the other {fmt.int(lab.status.review)}.
            </Insight>
            <Insight value={`${fmt.num(worstSystem.value, 1)} in 1,000`} title="Where to start">
              The admissions system has the most errors per 1,000 records: double registrations and late discharges. Every
              system gets its own score.
            </Insight>
          </div>
        </Section>
      </Container>

      <Specialists title="How it is built and checked"
        intro={<>The method and its references are in the <a className="text-accent underline" href={repoFile("docs/methods/L4_data_platform.md")}>L4 method document</a>.</>}>
            <DeepDive id="layers" title="Seven layers, each with one job" meta="dbt on DuckDB"
              summary="From raw data to reports. From the fifth layer on, every identifier is a pseudonym.">
              <p className="mb-5 max-w-3xl text-sm leading-relaxed">
                {million(L4.raw_rows, 2)} rows arrive and are kept exactly as received. {L4.models} dbt models on DuckDB turn them
                into {L4.bi_tables} tables for reports, and {L4.tests} tests run on every build. It is the layered pattern
                hospitals run on cloud warehouses. Each layer is also an access zone: only the first four hold the identifiers that
                linking and data stewardship need. From core on, every identifier is replaced by a keyed pseudonym.
              </p>
              <ol className="grid gap-3 sm:grid-cols-2 lg:grid-cols-7">
                {layers.map((l, i) => (
                  <li key={l.key} className={"relative flex flex-col rounded-2xl p-4 ring-1 " + (i >= 4 ? "bg-accent-soft ring-accent-line" : "bg-white ring-black/[0.06]")}>
                    <p className="font-display text-sm font-semibold text-accent tnum">{String(i + 1).padStart(2, "0")}</p>
                    <p className="mt-1 font-semibold text-ink">{l.label}</p>
                    <p className="mt-1 text-xs leading-snug text-muted">{l.what}</p>
                    <p className="mt-auto pt-3 text-xs text-body tnum">{l.tables} tables · {million(l.rows, 1)} rows</p>
                  </li>
                ))}
              </ol>
              <p className="mt-3 text-xs text-muted">
                Tinted: pseudonymised zones (HMAC-SHA-256 with a key, one domain per kind of identifier; a documented demo key here, a secret one with real data). Row counts include
                every intermediate table, so they add up to more than the data received.
              </p>
            </DeepDive>

            <DeepDive id="patient-index" title="The patient index: how the points are given" meta={`${patterns.length} patterns`}
              summary={`It finds ${fmt.pct(pi.match_or_review.recall_registered, 1)} of the double registrations among registered patients, without one labelled pair.`}>
              <div className="mb-5 grid gap-x-10 gap-y-3 text-sm leading-relaxed lg:grid-cols-2">
                <p>
                  MinHash and locality-sensitive hashing propose {fmt.int(pi.candidate_pairs)} candidate pairs out
                  of {million(pi.possible_pairs)} possible ones and keep {fmt.pct(pi.pair_completeness, 1)} of the true pairs. The
                  index then compares each pair field by field (Fellegi–Sunter) and learns the weights by expectation
                  maximisation. A weight is log<sub>2</sub>(m/u): <em>m</em> is the chance that a field compares this way when two
                  records belong to one person, <em>u</em> the chance when they do not.
                </p>
                <p>
                  The weights add up, and the total becomes a probability. The prior, also estimated, is about one true pair
                  in {fmt.num(1 / pi.prior / 1e6, 1)} million pairs of records. Pairs at 99% or more are linked automatically, pairs
                  from 80% go to a data steward. All {fmt.int(pi.match.pairs)} automatic links are
                  right{swapped && <>, also the {fmt.int(swapped.pairs)} with day and month of the birth date swapped</>}. Of
                  the {fmt.int(review)} pairs in review, {fmt.int(reviewTrue)} are the same person.
                </p>
              </div>
              <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
                <Patterns rows={near} caption="Agreement patterns near the decision thresholds" />
                <p className="mt-3 text-xs text-muted">
                  Each row is a pattern of agreement, never a pair of records. These are the patterns with a positive
                  weight: {fmt.int(nearPairs)} pairs. The other {fmt.int(pi.candidate_pairs - nearPairs)} candidate pairs disagree on
                  enough fields to be kept apart.
                </p>
                <details className="group mt-3 text-sm">
                  <summary className="cursor-pointer select-none text-xs font-medium text-accent hover:underline">
                    <span className="group-open:hidden">Show all {patterns.length} patterns</span>
                    <span className="hidden group-open:inline">Hide all patterns</span>
                  </summary>
                  <div className="mt-3"><Patterns rows={patterns} caption="All agreement patterns" /></div>
                  <p className="mt-3 text-xs text-muted">
                    Patterns of fewer than {MIN_CELL} pairs are counted together, and a count of true pairs under {MIN_CELL} is not
                    shown: the site shows groups, not records.
                  </p>
                </details>
              </div>
              <div className="mt-6 max-w-xl rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
                <h3 className="font-semibold text-ink">The estimated m and u</h3>
                <table className="mt-2 w-full text-xs">
                  <caption className="sr-only">Estimated m and u probabilities and weights</caption>
                  <thead><tr className="border-b border-line text-left">
                    <th scope="col" className="py-1 font-semibold text-ink">Field, level</th>
                    <th scope="col" className="py-1 text-right font-semibold text-ink">m</th>
                    <th scope="col" className="py-1 text-right font-semibold text-ink">u</th>
                    <th scope="col" className="py-1 text-right font-semibold text-ink">Weight</th>
                  </tr></thead>
                  <tbody>
                    {params.map((r) => (
                      <tr key={`${r.field}${r.level}`} className="border-b border-line/50 last:border-0">
                        <td className="py-1">{PARAM_FIELD[r.field] ?? r.field}, {LEVEL[r.level] ?? r.level}</td>
                        <td className="tnum py-1 text-right">{r.m < 1e-4 ? r.m.toExponential(1) : fmt.num(r.m, 4)}</td>
                        <td className="tnum py-1 text-right">{r.u < 1e-4 ? r.u.toExponential(1) : fmt.num(r.u, 4)}</td>
                        <td className="tnum py-1 text-right">{fmt.signed(r.weight, 1)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </DeepDive>

            <DeepDive id="check" title="Every kind of hidden error, with its checks" meta="1 table"
              summary={`Recall ${fmt.pct(s4.recall, 1)} and precision ${fmt.pct(s4.precision, 1)}, against targets of ${fmt.pct(s4.target_recall, 0)} and ${fmt.pct(s4.target_precision, 0)}.`}>
              <div className="mb-4 max-w-3xl text-sm leading-relaxed">
                Success criterion S4: recall of at least {fmt.pct(s4.target_recall, 0)} and precision of at least {fmt.pct(s4.target_precision, 0)}{" "}
                on the errors planted in step 1. Recall is the share of planted errors the checks found; precision, the share of
                findings that are planted errors. An error counts once its record has reached the platform by the
                extract: {fmt.int(s4.observable)} of the {fmt.int(site.layers.L2.defects)} planted. <Verdict pass={s4.pass} />
              </div>
              <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
                <DataTable caption="Planted errors by kind" rows={defects} columns={[
              { key: "defect_type", label: "Planted error", render: (r) => <span className="text-sm">{DEFECTS[DEFECT_TYPE_KEY[r.defect_type]]?.label ?? r.defect_type}<br /><span className="font-mono text-xs text-muted">check {r.checks}</span></span> },
              { key: "observable", label: "Planted", align: "right", render: (r) => fmt.int(r.observable) },
              { key: "detected", label: "Found", align: "right", render: (r) => fmt.int(r.detected) },
              { key: "recall", label: "Recall", align: "right", render: (r) => fmt.pct(r.recall, 1) },
              { key: "precision", label: "Precision", align: "right", render: (r) => fmt.pct(r.precision, 1) },
            ]} />
              </div>
            </DeepDive>

            <DeepDive id="quality" title={`The ${dq.length} data-quality checks`} meta="1 table · 1 chart"
              summary="Conformance, completeness and plausibility, after Kahn et al. (2016); findings by source system.">
              <p className="mb-4 max-w-3xl text-sm leading-relaxed">
                The checks follow the terminology of Kahn et al. (2016), used by OHDSI and PCORnet: conformance (values and
                relations follow the rules), completeness (what should be there is there) and plausibility (values are
                believable). A finding is either handled by the platform, such as a laboratory patient linked to a visit, or
                needs action from the source system.
              </p>
              <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
                <DataTable caption="Data-quality checks" rows={dq} columns={[
                  { key: "check_id", label: "Check", render: (r) => <span className="font-mono text-xs">{r.check_id}</span> },
                  { key: "rule", label: "Rule", render: (r) => <><span className="text-ink">{r.rule}</span><br /><span className="text-xs text-muted">{CATEGORY[r.category] ?? r.category} · {r.systems.split(", ").map((x) => SYSTEM_SHORT[x] ?? x).join(", ")}</span></> },
                  { key: "records", label: "Checked", align: "right", render: (r) => fmt.int(r.records) },
                  { key: "findings", label: "Findings", align: "right", render: (r) => fmt.int(r.findings) },
                  { key: "handled", label: "Handled", align: "right", render: (r) => fmt.int(r.handled) },
                  { key: "needs_action", label: "Needs action", align: "right", render: (r) => fmt.int(r.needs_action) },
                ]} />
              </div>
              <div className="mt-6">
                <ChartCard title="Findings per 1,000 records, by source system"
                  note={`${worstSystem.name} has the most: duplicate registrations and discharges typed in late.`}
                  source="Quality scorecard of the data platform."
                  table={<DataTable dense caption="Findings by source system" rows={scorecard} columns={[
                    { key: "name", label: "System" },
                    { key: "value", label: "Per 1,000", align: "right", render: (r) => fmt.num(r.value, 2) },
                    { key: "note", label: "Detail", render: (r) => <span className="text-xs">{r.note}</span> },
                  ]} />}>
                  <BarChart data={scorecard} v="num2" label="Bar chart of data-quality findings per 1,000 records by source system." />
                </ChartCard>
              </div>
            </DeepDive>

            <DeepDive id="rules" title="Rules over time" meta={`${rules.length} rules`}
              summary="Business rules in metric temporal logic, checked over every event, with a margin in minutes.">
              <p className="mb-4 max-w-3xl text-sm leading-relaxed">
                Some errors only show in time: a bed given to a new patient before the previous one has left, a letter never
                signed. Each verdict carries a margin in minutes, its robustness: how far the event could move and still keep
                the rule, or how far it missed. A deadline that reaches past the extract is inconclusive, not violated.
              </p>
              <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
                <DataTable caption="Rule monitor" rows={rules} columns={[
                  { key: "rule_id", label: "Rule", render: (r) => <span className="font-mono text-xs">{r.rule_id}</span> },
                  { key: "rule", label: "Business rule and formula", render: (r) => <><span className="text-ink">{r.rule}</span>{r.formula && <><br /><code className="text-xs text-muted">{r.formula}</code></>}</> },
                  { key: "instances", label: "Instances", align: "right", render: (r) => fmt.int(r.instances) },
                  { key: "violated", label: "Violated", align: "right", render: (r) => <>{fmt.int(r.violated)}<br /><span className="text-xs text-muted">{fmt.pct(r.violation_rate, r.violation_rate < 0.001 && r.violation_rate > 0 ? 3 : 1)}</span></> },
                  { key: "inconclusive", label: "Open", align: "right", render: (r) => fmt.int(r.inconclusive) },
                  { key: "robustness_median_min", label: "Median miss", align: "right", render: (r) => (r.robustness_median_min === null ? "–" : `${fmt.num(r.robustness_median_min, 0)} min`) },
                ]} />
              </div>
              <div className="mt-6 grid gap-4 md:grid-cols-2">
                <Callout title="Rules find the consequences of errors">
                  All {fmt.int(rd.r05_bed_conflicts.conflicts)} bed conflicts (R05) happened while the previous patient’s
                  discharge had not yet been typed in. All {fmt.int(rd.r04_theatre_order.violations)} theatre-order violations
                  (R04) are the planted missing incision times. The rules found them independently of the data-quality checks.
                </Callout>
                <Callout title="And measure the process">
                  R03 and R06 are not errors but performance: urgent laboratory results reported within an hour of receipt, and
                  discharge letters signed within a week. R07 turns into incident detection: late acknowledgements close in time
                  form an incident, and all three planted incidents were found (see{" "}
                  <Link className="text-accent underline" href="/integration/#check">integration</Link>).
                </Callout>
              </div>
            </DeepDive>

            <DeepDive id="lineage" title="Where a number comes from" meta="lineage"
              summary={`The ${lin.nodes.length - 1} models and sources behind the cost of a case, and key columns traced through the SQL.`}>
              <p className="mb-4 max-w-3xl text-sm leading-relaxed">
                dbt records which model reads which. The cost of a case, <span className="font-mono">{lin.target}</span>, depends on
                the {lin.nodes.length - 1} models and sources below. Pick any of them to see what it reads (upstream) and what
                reads it (downstream). For key columns the platform traces the column itself through the compiled SQL, with sqlglot.
              </p>
              <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-5">
                <LineageExplorer target={lin.target} nodes={lin.nodes} edges={lin.edges} />
              </div>
              <div className="mt-6 rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-5">
                <p className="font-semibold text-ink">Column lineage</p>
                <p className="mt-1 text-sm text-muted">From the raw column to the figure a dashboard shows.</p>
                <div className="mt-4"><ColumnTraces traces={lin.columns} /></div>
              </div>
            </DeepDive>
      </Specialists>

      <Container className="pt-16">
        <StepPager n={3} />
      </Container>
    </>
  );
}
