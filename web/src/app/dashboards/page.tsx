import type { Metadata } from "next";
import Link from "next/link";
import { OpenInTableau } from "@/components/Dashboards";
import { Container, DataTable } from "@/components/ui";
import { Eyebrow, PagerCard } from "@/components/story";
import { DASHBOARDS, type Dashboard } from "@/lib/dashboards";
import { RepoLink } from "@/components/Repo";
import { CODE_PUBLIC, repoFile } from "@/lib/site";
import data from "@data/decisions.json";

// The two Tableau dashboards, each with its question, the picture, what it shows and what a visitor
// can do in it. Then, for those who build dashboards themselves, how the two are made.

export const metadata: Metadata = {
  title: "Tableau dashboards",
  description: "Two Tableau dashboards on a synthetic hospital: what treatment costs and why, and when and where the beds run short. Both open in the browser.",
};

// The calculated fields of the second workbook, as src/hdvc/export/tableau_operations.py writes them.
const FIELDS = [
  { figure: "Inpatient stays", field: "SUM([Stays])" },
  { figure: "Mean stay", field: "SUM([Nights stayed]) / SUM([Stays])" },
  { figure: "Beds in use", field: "SUM([Patient nights]) / SUM([Bed nights])" },
  { figure: "Came in as an emergency", field: "SUM([Came as an emergency]) / SUM([Stays])" },
  { figure: "Back as an emergency within 30 days", field: "SUM([Came back]) / SUM([Followed up])" },
];

function Facts({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="border-t-2 border-ink pt-4">
      <h3 className="font-semibold text-ink">{title}</h3>
      {items.map((t) => <p key={t} className="mt-2.5 leading-relaxed">{t}</p>)}
    </div>
  );
}

function One({ d, n }: { d: Dashboard; n: number }) {
  return (
    <section id={d.key} aria-labelledby={`${d.key}-title`} className="scroll-mt-24 pt-14 sm:pt-16">
      <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-6">
        <div className="max-w-3xl">
          <Eyebrow>Dashboard {n} · {d.topic}</Eyebrow>
          <h2 id={`${d.key}-title`} className="mt-3 font-display text-3xl font-semibold leading-tight text-ink sm:text-[2.5rem]">{d.question}</h2>
          <p className="mt-4 text-lg leading-relaxed">{d.answer}</p>
        </div>
        <OpenInTableau d={d} className="inline-flex items-center gap-2 whitespace-nowrap rounded-full bg-accent px-6 py-3 font-semibold text-white transition-colors hover:bg-accent-strong">
          Open in Tableau<span aria-hidden="true">↗</span>
        </OpenInTableau>
      </div>
      <OpenInTableau d={d} className="mt-7 block overflow-hidden rounded-2xl bg-white p-3 shadow-lg ring-1 ring-black/[0.06] transition-shadow hover:shadow-xl sm:p-6">
        <img src={d.picture} width={2100} height={1500} loading={n === 1 ? "eager" : "lazy"} decoding="async" alt={d.alt} className="h-auto w-full" />
      </OpenInTableau>
      <div className="mt-8 grid gap-x-10 gap-y-8 md:grid-cols-3">
        <Facts title="What it shows" items={d.findings} />
        <Facts title="What you can do" items={d.use} />
        <Facts title="What it helps to decide" items={[d.decision]} />
      </div>
      <p className="mt-6 flex flex-wrap gap-x-8 gap-y-2 text-[0.9375rem]">
        <Link href={d.more.href} prefetch={false} className="font-medium text-accent hover:underline">{d.more.label}<span aria-hidden="true"> →</span></Link>
        {CODE_PUBLIC && <a href={repoFile(d.workbook)} className="font-medium text-accent hover:underline">Get the workbook (.twbx)</a>}
      </p>
    </section>
  );
}

export default function DashboardsPage() {
  return (
    <>
      <div className="band text-white">
        <Container className="pb-12 pt-10 sm:pb-16 sm:pt-14">
          <Eyebrow dark>Dashboards</Eyebrow>
          <h1 className="mt-4 max-w-4xl font-display text-4xl font-semibold leading-[1.1] sm:text-6xl">Two questions, two Tableau dashboards</h1>
          <p className="mt-6 max-w-3xl text-lg leading-relaxed text-slate-300 sm:text-xl">
            One is about cost, one about beds. Each answers its question on one screen. Both open in your browser:
            point, click, and the figures follow.
          </p>
        </Container>
      </div>

      <Container className="pb-6">
        {DASHBOARDS.map((d, i) => <One key={d.key} d={d} n={i + 1} />)}
      </Container>

      <section id="built" aria-labelledby="built-title" className="mt-14 scroll-mt-24 border-t border-line bg-plane">
        <Container className="py-16">
          <Eyebrow>For those who build dashboards</Eyebrow>
          <h2 id="built-title" className="mt-3 font-display text-3xl font-semibold text-ink sm:text-[2.125rem]">How the two are made</h2>
          <div className="mt-8 grid gap-x-12 gap-y-10 lg:grid-cols-[1fr_1.4fr]">
            <dl className="space-y-6">
              {[
                { t: "One definition for each figure", d: <>{data.d1.metrics} key figures are defined once, each with its source and formula, in <RepoLink file="bi/metrics.yaml">one dictionary</RepoLink>. Both dashboards use it.</> },
                { t: "The same figures as the model", d: <>The model writes both workbooks at the end of a run, and a test compares them with its results. Both were then opened and checked in Tableau.</> },
                { t: "Groups only", d: <>No row stands for a patient, and no count is below 10, because anyone can download the data of a public dashboard.</> },
              ].map((x) => (
                <div key={x.t}>
                  <dt className="text-lg font-semibold text-ink">{x.t}</dt>
                  <dd className="mt-1 leading-relaxed">{x.d}</dd>
                </div>
              ))}
            </dl>
            <div className="rounded-2xl bg-white p-6 ring-1 ring-black/[0.06] sm:p-8">
              <h3 className="text-lg font-semibold text-ink">Shares are calculated in Tableau</h3>
              <p className="mb-5 mt-1 leading-relaxed">
                The workbook holds counts, and Tableau divides them. So a share is right for one department and for the whole hospital.
              </p>
              <DataTable caption="The key figures of the dashboard about beds" rows={FIELDS} columns={[
                { key: "figure", label: "Figure" },
                { key: "field", label: "Calculation in Tableau", render: (r) => <code className="font-mono text-[0.8125rem] sm:whitespace-nowrap">{r.field}</code> },
              ]} />
            </div>
          </div>
        </Container>
      </section>

      <Container className="pt-10">
        <nav aria-label="Further pages" className="grid grid-cols-2 gap-3 sm:gap-4">
          <PagerCard large to="back" href="/" label="Overview" title="The whole chain" />
          <PagerCard large to="on" href="/decisions/" label="Step 5" title="Decisions" note="What should management do?" />
        </nav>
      </Container>
    </>
  );
}
