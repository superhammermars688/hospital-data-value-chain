import type { Metadata } from "next";
import type { ReactNode } from "react";
import Link from "next/link";
import { Container, DataTable, Section, Verdict } from "@/components/ui";
import { DeepDive, PlainMethods, SourceKey, SourceMark, Specialists, StepHero, StepPager } from "@/components/story";
import { ANSWERS, FORECAST, MODEL_GAP, WAIT_OPTIONS } from "@/lib/decisions";
import { date, fmt } from "@/lib/format";
import { QUESTIONS, question } from "@/lib/questions";
import { repoFile } from "@/lib/site";
import data from "@data/decisions.json";
import site from "@data/site.json";
import { ForecastPicture, RemindersPicture, WaitPicture } from "./pictures";

// The page reads in four parts: what the step does, two of its methods in plain words, three
// questions with one picture each (look ahead, test a change, check that it worked), and the other
// five questions as a list. Every answer names its method; the page of the question explains it.
// The checks are folded at the end.

export const metadata: Metadata = {
  title: "Decisions",
  description: "What should management do? Emergency demand four weeks ahead, what shortens the wait for surgery, and whether appointment reminders worked, answered from the data of a synthetic hospital.",
};

const MAIN: { key: string; step: string; title: string; note: string; picture: ReactNode }[] = [
  {
    key: "d3", step: "Look ahead", title: "Visits per day, forecast and actual",
    note: `The four weeks from ${date(FORECAST.origin)}, forecast from the days before: the latest of ${FORECAST.tests} tests.`, picture: <ForecastPicture height={230} />,
  },
  {
    key: "d8", step: "Test a change", title: "Mean wait for surgery",
    note: "Days from booking to surgery. Each plan was tried on a simulated year.", picture: <WaitPicture stacked />,
  },
  {
    key: "d6", step: "Check that it worked", title: "Share of appointments missed, by month",
    note: "From July four clinics send a text message before the appointment.", picture: <RemindersPicture height={230} />,
  },
];

export default function DecisionsPage() {
  const { s6, d5, d6, d8 } = data;
  const rest = QUESTIONS.filter((q) => !MAIN.some((m) => m.key === q.key));

  // The causal estimate on its own scale, with the planted truth.
  const lo = Math.min(s6.ci_low, s6.true_effect) - 0.003, hi = Math.max(0, s6.ci_high) + 0.003;
  const x = (v: number) => `${(100 * (v - lo)) / (hi - lo)}%`;

  return (
    <>
      <StepHero n={5} does="It looks ahead, tests a change before anyone makes it, and checks afterwards whether it worked." />

      <Container>
        <PlainMethods n={5} title="Two ways to find out what helps"
          items={[
            {
              text: <>Fewer missed appointments after a reminder prove little: perhaps fewer would have been missed anyway. Clinics
                that send no reminder show what would have happened. Only what changed beyond them counts as the effect. The true
                effect is hidden in the simulation, so the answer can be marked.</>,
              figures: [
                { value: `${d6.programme.clinics.length} clinics`, label: "send reminders from July" },
                { value: `${d6.comparison_clinics.length} clinics`, label: "carry on as before" },
                { value: `${fmt.signed(100 * s6.estimate, 1)} points`, label: `is the effect found; ${fmt.signed(100 * s6.true_effect, 1)} was hidden` },
              ],
              before: "The idea comes from the course, the calculation from published work.",
              terms: "difference-in-differences, synthetic control",
            },
            {
              text: <>Short waits, little overtime and low cost pull in different directions. The search starts with a set of theatre
                plans, keeps the better ones, mixes and changes them, and does this again and again. What remains are plans that
                no other plan beats on all three. People choose among them.</>,
              figures: [
                { value: `${fmt.int(d5.population)} plans`, label: "at the start" },
                { value: `${fmt.int(d5.generations)} rounds`, label: "of keeping, mixing and changing" },
                { value: `${fmt.int(d5.front_size)} plans`, label: "that no other plan beats" },
              ],
              before: "There the methods designed a cargo ship and planned routes for vehicles.",
              terms: "NSGA-II, Pareto front, integer programming, queueing model",
            },
          ]}
          practice={<>So each answer below also takes up the first worry it raises: a busy day, overtime, privacy.</>} />

        <Section id="answers" eyebrow="The result" className="pt-6" title="Three questions, three answers">
          <ol className="grid gap-6 xl:grid-cols-3">
            {MAIN.map((m, i) => {
              const { question: asked, method } = question(m.key)!;
              const answer = ANSWERS[m.key];
              return (
                // Text beside the picture on a wide screen; from xl up three cards side by side, their rows aligned.
                <li key={m.key} id={m.key} className="grid scroll-mt-28 rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8 lg:grid-cols-[20rem_1fr] lg:grid-rows-[auto_auto_1fr] lg:gap-x-14 xl:row-span-4 xl:grid-cols-1 xl:grid-rows-subgrid xl:gap-y-0 xl:p-7">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-[0.16em] text-accent">{i + 1} · {m.step}</p>
                    <h3 className="mt-2 font-display text-2xl font-semibold leading-snug text-ink">{asked}</h3>
                  </div>
                  <div className="mt-5">
                    <p className="font-display text-5xl font-semibold text-ink tnum">{answer.value}</p>
                    <p className="mt-3 leading-relaxed">{answer.text}</p>
                    {answer.also && (
                      <p className="mt-4 border-l-2 border-accent/30 pl-4 text-[0.9375rem] leading-relaxed">
                        <span className="font-semibold text-ink">{answer.also.label}</span> {answer.also.text}
                      </p>
                    )}
                  </div>
                  <figure className="mt-8 min-w-0 lg:col-start-2 lg:row-span-3 lg:row-start-1 lg:mt-0 xl:col-start-1 xl:row-span-1 xl:row-start-auto xl:mt-7">
                    <figcaption>
                      <p className="font-semibold text-ink">{m.title}</p>
                      <p className="mb-4 mt-0.5 text-sm leading-snug text-muted">{m.note}</p>
                    </figcaption>
                    {m.picture}
                  </figure>
                  <p className="mt-6 self-end border-t border-line pt-4 text-sm leading-snug">
                    <Link href={`/decisions/${m.key}/`} prefetch={false} className="font-semibold text-accent hover:underline">
                      Method: {method.title}<span aria-hidden="true"> →</span>
                    </Link>
                    <span className="mt-1 block text-muted"><SourceMark leiden={method.source.leiden} />{method.source.leiden && "Leiden University: "}{method.source.label}</span>
                  </p>
                </li>
              );
            })}
          </ol>
        </Section>

        <Section id="more" eyebrow="More answers" title="Five more questions" className="pt-6">
          <ul className="border-t border-ink/15">
            {rest.map((q) => (
              <li key={q.key} className="border-b border-ink/15">
                <Link href={`/decisions/${q.key}/`} prefetch={false} className="group grid gap-x-8 gap-y-1 py-4 md:grid-cols-[1.15fr_7rem_1.4fr_1.5rem] md:items-center">
                  <span>
                    <span className="block font-display text-lg font-semibold leading-snug text-ink group-hover:text-accent">{q.question}</span>
                    <span className="mt-0.5 block text-sm leading-snug text-muted">
                      <SourceMark leiden={q.method.source.leiden} /><span className="sr-only">Method{q.method.source.leiden && " learned at Leiden University"}: </span>{q.method.title}
                    </span>
                  </span>
                  <span className="mt-1 font-display text-2xl font-semibold text-ink tnum md:mt-0 md:text-right">{ANSWERS[q.key].value}</span>
                  <span className="text-[0.9375rem] leading-snug">{ANSWERS[q.key].text}</span>
                  <span aria-hidden="true" className="hidden text-accent md:block">→</span>
                </Link>
              </li>
            ))}
          </ul>
          <div className="mt-4 flex flex-wrap justify-between gap-x-10 gap-y-2 text-sm text-muted">
            <p>Results of this synthetic hospital for {site.period.year}, not of a real one.</p>
            <SourceKey />
          </div>
        </Section>
      </Container>

      <Specialists title="How the answers were checked"
        intro={<>The hospital is simulated, so the true answer is known and the analysis can be marked against it. The methods
          are in the <a className="text-accent underline" href={repoFile("docs/methods/L6_decisions.md")}>L6 method document</a>.</>}>
        <DeepDive id="check" title="We hid an effect in the data, and the analysis found it" meta="1 chart"
          summary={`Hidden: ${fmt.signed(100 * s6.true_effect, 1)} percentage points. Found: ${fmt.signed(100 * s6.estimate, 1)}.`}>
          <div className="max-w-3xl rounded-2xl bg-white p-6 ring-1 ring-black/[0.06] sm:p-8">
            <p className="text-sm leading-relaxed">
              In the simulation the reminders take {fmt.num(-100 * s6.true_effect, 1)} percentage points off the share of
              missed appointments, {fmt.pct(-s6.true_relative_effect, 0)} of them. The evaluation
              of <Link className="text-accent underline" href="/decisions/d6/">D6</Link> does not know this; it sees only what the hospital
              recorded. Its 95% interval has to contain the truth.
            </p>
            <div role="img" aria-label={`Estimated effect ${fmt.pp(s6.estimate, 1)}, 95% interval ${fmt.pp(s6.ci_low, 1)} to ${fmt.pp(s6.ci_high, 1)}; true effect ${fmt.pp(s6.true_effect, 1)}.`}
              className="relative mt-8 h-14">
              <span className="absolute top-1/2 h-px w-full -translate-y-1/2 bg-line" />
              <span className="absolute top-1/2 h-2 -translate-y-1/2 rounded-full bg-accent/30" style={{ left: x(s6.ci_low), width: `calc(${x(s6.ci_high)} - ${x(s6.ci_low)})` }} />
              <span className="absolute top-0 h-full w-0 -translate-x-1/2 border-l-2 border-dashed border-ink" style={{ left: x(s6.true_effect) }} />
              <span className="absolute top-0 h-full w-px bg-slate-400" style={{ left: x(0) }} />
              <span className="absolute top-1/2 h-4 w-4 -translate-x-1/2 -translate-y-1/2 rounded-full bg-accent ring-2 ring-white" style={{ left: x(s6.estimate) }} />
            </div>
            <div className="relative mt-1 h-5 text-xs text-muted">
              {[s6.true_effect, 0].map((v) => <span key={v} className="absolute -translate-x-1/2 whitespace-nowrap tnum" style={{ left: x(v) }}>{v === 0 ? "no effect" : `truth ${fmt.pp(v, 1)}`}</span>)}
            </div>
            <dl className="mt-6 grid grid-cols-2 gap-4 text-sm">
              <div><dt className="text-muted">Estimate (dot)</dt><dd className="font-display text-2xl font-semibold text-ink tnum">{fmt.pp(s6.estimate, 1)}</dd></div>
              <div><dt className="text-muted">95% interval (band)</dt><dd className="font-semibold text-ink tnum">{fmt.pp(s6.ci_low, 1)} to {fmt.pp(s6.ci_high, 1)}</dd></div>
            </dl>
            <p className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
              <Verdict pass={s6.pass} /> <span className="text-muted">Success criterion S6: the interval contains the truth (pp: percentage points).</span>
            </p>
          </div>
        </DeepDive>

        <DeepDive id="waiting" title="Two ways to work out the wait agree" meta="1 table"
          summary={`A quick formula and a simulation of the whole year differ by at most ${fmt.num(MODEL_GAP, 1)} days.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            The queueing model of <Link className="text-accent underline" href="/decisions/d5/">D5</Link> answers in a second, the
            simulation of <Link className="text-accent underline" href="/decisions/d8/">D8</Link> runs the year again three times for each plan. With
            one room fewer, more operations are booked than the theatres can hold: the formula has no answer, and says so.
          </p>
          <div className="max-w-3xl rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable dense caption="Mean wait for surgery by the formula and by the simulation" rows={WAIT_OPTIONS.map((o) => ({
              label: o.label, simulated: o.mean, ci: o.key === "baseline" ? null : [o.ci_low, o.ci_high],
              formula: (d8.d5_check as { scenario: string; d5_predicted_wait_d: number | null }[]).find((r) => r.scenario === o.key)!.d5_predicted_wait_d,
            }))} columns={[
              { key: "label", label: "Plan" },
              { key: "formula", label: "Formula, days", align: "right", render: (r) => (r.formula === null ? "no answer" : fmt.num(r.formula, 1)) },
              { key: "simulated", label: "Simulation, days", align: "right", render: (r) => fmt.num(r.simulated, 1) },
              { key: "ci", label: "Against today, 95% interval", align: "right", render: (r) => (r.ci === null ? "–" : `${fmt.signed(r.ci[0], 1)} to ${fmt.signed(r.ci[1], 1)}`) },
            ]} />
          </div>
        </DeepDive>
      </Specialists>

      <Container className="pt-16">
        <StepPager n={5} />
      </Container>
    </>
  );
}
