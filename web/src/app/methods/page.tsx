import type { Metadata } from "next";
import Link from "next/link";
import { Callout, Container, DataTable, PageHeader, Section, StatGrid, StatTile, Verdict } from "@/components/ui";
import { STEPS, step } from "@/lib/chain";
import { curly, fmt } from "@/lib/format";
import { mdInline } from "@/lib/markdown";
import { CODE_PUBLIC, repoFile, SITE } from "@/lib/site";
import decisions from "@data/decisions.json";
import data from "@data/methods.json";
import site from "@data/site.json";

export const metadata: Metadata = {
  title: "Methods and references",
  description: "The method document of every layer: what it does, the published methods it follows, how it is checked, and its references; the Leiden courses and the market practice behind it.",
};

type Layer = { layer: string; title: string; file: string; summary: string; sections: string[]; references: string[] };
type Course = { course: string; used_in: string };
type Practice = { layer: string; practice: string; here: string };

const layers = data.layers as Layer[];
const courses = (data as unknown as { courses: Course[] }).courses.map((c) => ({ course: curly(c.course), used_in: curly(c.used_in) }));
const practice = (data as unknown as { practice: Practice[] }).practice
  .map((p) => ({ layer: p.layer, practice: curly(p.practice), here: curly(p.here) }));

/** Where each layer can be seen on this site. */
const PAGE: Record<string, { href: string; label: string }> = {
  L1: { href: "/journey/", label: "Patients and systems" },
  L2: { href: "/journey/", label: "Patients and systems" },
  L3: { href: "/integration/", label: "Integration" },
  L4: { href: "/platform/", label: "Data platform" },
  L5: { href: "/cost/", label: "DRG cost" },
  L6: { href: "/decisions/", label: "Decisions" },
};

const AREAS = [
  {
    title: "Hospital finance", steps: [4, 5],
    text: "Full costing by the German InEK method, DRG cost analysis, time-driven activity-based costing, and budget against actual.",
  },
  {
    title: "Health IT and integration", steps: [1, 2],
    text: `${site.layers.L2.systems} emulated hospital systems, HL7 v2 and FHIR R4 interfaces, and an integration engine with acknowledgements, redelivery and monitoring.`,
  },
  {
    title: "Data and decision science", steps: [3, 5],
    text: "A dbt data platform with quality checks, patient matching and a rule monitor; forecasting, optimisation, causal inference and process mining.",
  },
];
const STACK = ["Python", "SimPy", "DuckDB", "dbt", "HL7 v2.5.1", "FHIR R4", "statsmodels", "PyTorch", "HiGHS", "pymoo", "Next.js", "Apache ECharts"];

// A work cited in two documents counts once, also when one of them adds a chapter: author, year and title tell works apart.
const uniqueRefs = new Set(layers.flatMap((l) => l.references).map((r) => r.split("*").slice(0, 2).join("*"))).size;

function Html({ html, as: Tag = "span", className }: { html: string; as?: "span" | "p" | "li"; className?: string }) {
  return <Tag className={className} dangerouslySetInnerHTML={{ __html: html }} />;
}

export default function MethodsPage() {
  return (
    <>
      <PageHeader
        layer="Methods"
        title="How each layer works, and where its methods come from"
        lead={<p>
          The methods come from published papers, handbooks and standards. {SITE.author} chose and combined them, drawing on
          experience in hospital finance and IT; the result is no company’s model. Every layer has a method document{CODE_PUBLIC ? " in the repository" : ""}: the problem, the published method it follows, how it is
          built, how it is checked against the truth of the simulation, and its references. This page gives the summary {CODE_PUBLIC
            ? "of each; the documents themselves hold the detail."
            : "and the references of each."}
        </p>}
      >
        <nav aria-label="On this page" className="mt-8 flex flex-wrap gap-2 text-sm">
          {layers.map((l) => (
            <a key={l.layer} href={`#${l.layer.toLowerCase()}`} className="rounded-md border border-line bg-white px-3 py-1.5 hover:border-accent-line">
              <span className="font-mono text-xs text-accent">{l.layer}</span> <span className="text-ink">{l.title.replace(/^L\d\s+/, "")}</span>
            </a>
          ))}
          <a href="#truth" className="rounded-md border border-line bg-white px-3 py-1.5 text-ink hover:border-accent-line">Checks against the truth</a>
          <a href="#courses" className="rounded-md border border-line bg-white px-3 py-1.5 text-ink hover:border-accent-line">Leiden courses</a>
          <a href="#practice" className="rounded-md border border-line bg-white px-3 py-1.5 text-ink hover:border-accent-line">Market practice</a>
          <a href="#reproduce" className="rounded-md border border-line bg-white px-3 py-1.5 text-ink hover:border-accent-line">Reproduce</a>
        </nav>
      </PageHeader>

      <Container>
        <div className="pt-10">
          <StatGrid cols={4}>
            <StatTile label="Method documents" value={fmt.int(layers.length)} note={CODE_PUBLIC ? "One per layer, in docs/methods/" : "One per layer"} />
            <StatTile label="References" value={fmt.int(uniqueRefs)} note="Distinct sources cited by the method documents" />
            <StatTile label="Design decisions" value={fmt.int(data.decisions.count)} note="Each with its reason" />
            <StatTile label="Leiden courses and thesis" value={fmt.int(courses.length)} note="Where the method fits the problem" />
          </StatGrid>
        </div>

        <Section id="truth" title="The truth is known, so every step is scored"
          intro={<p>
            The simulator knows what really happened, which errors were planted in the data and which effect was hidden in it.
            Each step is tested against that truth, on the full year.
          </p>}>
          <ol className="border-b border-ink/15">
            {site.criteria.map((c) => {
              const st = STEPS.find((s) => s.criterion === c.id);
              return (
                <li key={c.id} className="grid gap-x-8 gap-y-1 border-t border-ink/15 py-5 md:grid-cols-[13rem_1fr_1fr_6rem] md:items-baseline">
                  <p className="text-sm text-muted">{st ? <>Step {st.n} · {st.name}</> : c.id}</p>
                  <div>
                    <p className="font-semibold text-ink">{c.title}</p>
                    <p className="mt-0.5 text-sm leading-snug text-muted">{c.test}</p>
                  </div>
                  <p className="leading-snug text-ink">{c.result}</p>
                  <p className="md:text-right"><Verdict pass={c.pass} /></p>
                </li>
              );
            })}
          </ol>
        </Section>

        <Section id="covers" title="Three fields, one chain">
          <div className="grid gap-10 md:grid-cols-3">
            {AREAS.map((a) => (
              <div key={a.title} className="border-t-2 border-ink pt-5">
                <h3 className="font-display text-2xl font-semibold text-ink">{a.title}</h3>
                <p className="mt-3 leading-relaxed">{a.text}</p>
                <p className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-sm">
                  {a.steps.map((n) => (
                    <Link key={n} href={step(n).href} prefetch={false} className="font-medium text-accent hover:underline">
                      Step {n}: {step(n).name}<span aria-hidden="true"> →</span>
                    </Link>
                  ))}
                </p>
              </div>
            ))}
          </div>
          <ul aria-label="Built with" className="mt-8 flex flex-wrap gap-2">
            {STACK.map((t) => (
              <li key={t} className="rounded-full bg-white px-3 py-1 text-sm text-body ring-1 ring-black/[0.06]">{t}</li>
            ))}
          </ul>
          <p className="mt-6 text-sm text-muted">A demonstration, not a tool for clinical use.</p>
        </Section>

        <Section id="layers" title="The layers"
          intro={<p>Read from the patient to the board: each layer uses only what the one before it delivered, as a hospital would.</p>}>
          <div>
            {layers.map((l) => {
              const page = PAGE[l.layer];
              return (
                <article key={l.layer} id={l.layer.toLowerCase()} className="grid scroll-mt-28 gap-6 border-t border-line py-8 lg:grid-cols-[1fr_17rem]">
                  <div className="min-w-0">
                    <p className="font-mono text-xs font-medium text-accent">{l.layer}</p>
                    <h3 className="mt-1 text-xl font-semibold tracking-tight text-ink">{l.title.replace(/^L\d\s+/, "")}</h3>
                    <Html as="p" className="mt-3 max-w-3xl leading-relaxed" html={mdInline(l.summary)} />
                    <div className="mt-4 flex flex-wrap gap-x-6 gap-y-1 text-sm">
                      {CODE_PUBLIC && <a className="font-medium text-accent hover:underline" href={repoFile(l.file)}>Read the method document</a>}
                      {page && <Link className="font-medium text-accent hover:underline" href={page.href}>See it on the site: {page.label}</Link>}
                    </div>
                    <details className="group mt-4 max-w-3xl">
                      <summary className="cursor-pointer text-sm font-medium text-accent">References ({l.references.length})</summary>
                      <ul className="mt-3 space-y-2 text-sm leading-relaxed text-body [&_a]:break-all [&_a]:text-accent [&_a]:underline">
                        {l.references.map((r) => <Html key={r} as="li" html={mdInline(r)} />)}
                      </ul>
                    </details>
                  </div>
                  <aside className="text-sm">
                    <p className="text-xs font-medium uppercase tracking-wide text-muted">What the document covers</p>
                    <ol className="mt-2 list-decimal space-y-1 pl-5 text-body marker:text-muted">
                      {l.sections.map((s) => <li key={s}>{s}</li>)}
                    </ol>
                  </aside>
                </article>
              );
            })}
          </div>
        </Section>

        <Section id="courses" title="From the Leiden curriculum"
          intro={<p>
            Methods from the author’s MSc in Computer Science at Leiden University, used where they fit a hospital
            question. A course is named only where its material teaches the method.
          </p>}>
          <DataTable caption="Leiden courses and where they are used" rows={courses} columns={[
            { key: "course", label: "Course", render: (r) => <span className="font-medium text-ink">{r.course}</span> },
            { key: "used_in", label: "Used in" },
          ]} />
        </Section>

        <Section id="practice" title="Market practice and the stand-ins"
          intro={<p>
            The model follows how European hospitals build these systems, with open-source stand-ins for the commercial
            products. Product names are examples of a category; no product’s design or data is used.
          </p>}>
          <DataTable caption="Market practice and stand-ins" rows={practice} columns={[
            { key: "layer", label: "Layer", render: (r) => <span className="whitespace-nowrap font-medium text-ink">{r.layer}</span> },
            { key: "practice", label: "What European hospitals typically use" },
            { key: "here", label: "Stand-in in this project" },
          ]} />
        </Section>

        <Section id="reproduce" title={CODE_PUBLIC ? "Reproduce every number" : "Every number can be reproduced"}
          intro={<p>
            Every number on this site comes from one run of the model, and for the what-if scenarios from {fmt.int(decisions.d8.scenarios.length * decisions.d8.replications)} more
            runs of the simulation. The export step writes them; nothing is typed in by hand. The run is deterministic: the same configuration, seed and library versions give the same files, byte for byte,
            and so the same run hash; the test suite checks this.
          </p>}>
          <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
            <div className="rounded-lg border border-line bg-plane p-5">
              <p className="text-sm font-medium text-ink">In the project’s Python environment</p>
              <pre className="mt-3 overflow-x-auto font-mono text-sm leading-relaxed text-ink"><code>{[
                "hdvc run --scale full        # L1 to L6, the full year",
                "hdvc scenarios --scale full  # D8 scenarios",
                "hdvc export-web --scale full # the data of this site",
              ].join("\n")}</code></pre>
            </div>
            <Callout title="This site">
              Model version {site.version}, scale <span className="font-mono">{site.scale}</span>, run{" "}
              <span className="font-mono">{site.manifest}</span> (the start of a SHA‑256 hash over every data file the run
              wrote). {CODE_PUBLIC && <>The <a className="text-accent underline" href={repoFile(data.decisions.file)}>design decisions</a> list
              {" "}{fmt.int(data.decisions.count)} choices with their reasons; the <a className="text-accent underline" href={SITE.repo}>repository</a> holds
              the code, the tests and the documents.</>}
            </Callout>
          </div>
        </Section>
      </Container>
    </>
  );
}
