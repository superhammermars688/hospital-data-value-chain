import Link from "next/link";
import CostDashboard from "@/components/CostDashboard";
import { DashboardCards } from "@/components/Dashboards";
import { Container, Section } from "@/components/ui";
import { Eyebrow, StepMap } from "@/components/story";
import { DISEASES, GROUPS_ALL, GROUPS_HALF, areaCost, disease, level, levelDots, simpleCaseBars } from "@/lib/cost";
import { FULLER_SAVES } from "@/lib/decisions";
import { fmt } from "@/lib/format";
import { BASIS, SITE } from "@/lib/site";
import site from "@data/site.json";

// The overview answers four questions, one screen each: what the project does, with its result in
// one picture and three findings; what its Tableau dashboards answer; how it is built, step by step,
// with the method of each step and what comes from the MSc at Leiden and what from practice; and
// what the data and the method are.
// Everything else is one click away.

const ROWS = 8;

export default function Home() {
  const hip = disease("S0811"), joint = disease("S0812");
  const mild = level("S0421", "None"), severe = level("S0421", "Major");
  // "The ward makes the difference" stands here only while the ward explains the larger part of the gap.
  if (areaCost(hip.base_drg, "Ward") - areaCost(joint.base_drg, "Ward") < 0.5 * (hip.mean_cost_full - joint.mean_cost_full)) throw new Error("the ward no longer explains the cost gap of the two hip operations");
  const findings = [
    {
      value: `${fmt.num(hip.mean_cost_full / joint.mean_cost_full, 1)} times`,
      text: "as much for surgery after a hip fracture as for a planned hip replacement: the ward makes the difference.",
    },
    { value: `+${fmt.pct(severe.mean_cost_full / mild.mean_cost_full - 1, 0)}`, text: "for a pneumonia with major complications, against one without." },
    { value: `${fmt.num(FULLER_SAVES, 1)} days`, text: "less waiting for surgery if the planned theatre sessions are booked fuller, with hardly any more overtime." },
  ];

  return (
    <>
      <div className="band text-white">
        <Container className="pb-10 pt-9">
          <Eyebrow dark>A working model · all data synthetic</Eyebrow>
          <h1 className="mt-3 font-display text-4xl font-semibold leading-[1.05] sm:text-5xl xl:text-[3.5rem]">How a hospital’s data becomes a decision</h1>
          <p className="mt-4 max-w-5xl text-lg leading-relaxed text-slate-200 sm:text-xl">
            This model follows one year in a hospital, from the patient’s visit to the manager’s desk. It shows what
            treatment costs, why, and what a change would do.
          </p>
          <p className="mt-2.5 leading-relaxed text-slate-400">
            Built by {SITE.author} with methods from the <span className="font-medium text-white">MSc Computer Science</span>
            {" "}and judgement from work in <span className="font-medium text-white">hospital finance and IT</span>.
          </p>

          <div className="mt-7 rounded-2xl bg-white p-5 text-body shadow-2xl shadow-black/40 sm:px-7 sm:py-6">
            <div className="mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2 border-b border-line pb-4">
              <h2 className="font-display text-2xl font-semibold text-ink">
                What does treatment cost, and why?
                <span className="block whitespace-nowrap font-sans text-sm font-normal tracking-normal text-muted sm:ml-3 sm:inline">{site.hospital.name}, {site.period.year}</span>
              </h2>
              <Link href="/cost/" prefetch={false} className="whitespace-nowrap text-sm font-semibold text-accent hover:underline">
                Open the full analysis<span aria-hidden="true"> →</span>
              </Link>
            </div>
            <CostDashboard wide diseases={DISEASES.slice(0, ROWS)} cases={simpleCaseBars(ROWS)} levels={levelDots(ROWS)} half={GROUPS_HALF} groups={GROUPS_ALL} />
            <ul className="mt-5 grid gap-x-10 gap-y-4 border-t border-line pt-5 lg:grid-cols-[1.1fr_0.9fr_1.15fr]">
              {findings.map((f) => (
                <li key={f.value} className="grid grid-cols-[8.25rem_1fr] items-baseline gap-x-3 lg:flex lg:gap-x-4">
                  <span className="whitespace-nowrap font-display text-3xl font-semibold text-ink tnum lg:shrink-0">{f.value}</span>
                  <span className="text-[0.9375rem] leading-snug">{f.text}</span>
                </li>
              ))}
            </ul>
          </div>
        </Container>
      </div>

      <Container>
        <Section id="tableau" eyebrow="Dashboards" title="Two Tableau dashboards to click through" className="pt-12">
          <DashboardCards />
        </Section>

        <Section id="steps" title="Five steps: methods from study, lessons from practice" className="pt-8">
          <StepMap />
        </Section>

        <Section id={BASIS.id} eyebrow={BASIS.label} title="No real data, and no company’s model" className="pb-0 pt-4">
          <div className="grid gap-6 lg:grid-cols-2">
            {[
              {
                title: "Synthetic data", href: "/privacy/", link: "Data and privacy",
                text: "Every record is generated by an algorithm. No real patient, employee, hospital or company is in it, and only groups are shown, in line with European privacy rules.",
              },
              {
                title: "Methodology", href: "/methods/", link: "Methods and sources",
                text: `The methods come from published research, chosen and adapted by ${SITE.author} from experience in hospital finance and IT. The model belongs to no company and copies none.`,
              },
            ].map((b) => (
              <div key={b.title} className="flex flex-col rounded-2xl bg-white p-6 ring-1 ring-black/[0.06] sm:p-8">
                <span aria-hidden="true" className="mb-5 h-1.5 w-14 rounded-full bg-amber-300" />
                <h3 className="font-display text-2xl font-semibold text-ink">{b.title}</h3>
                <p className="mt-3 grow text-[1.0625rem] leading-relaxed">{b.text}</p>
                <p className="mt-5">
                  <Link href={b.href} prefetch={false} className="font-medium text-accent hover:underline">{b.link}<span aria-hidden="true"> →</span></Link>
                </p>
              </div>
            ))}
          </div>
        </Section>
      </Container>
    </>
  );
}
