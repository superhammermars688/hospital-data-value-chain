import type { Metadata } from "next";
import MessageAnatomy, { type Anatomy } from "@/components/MessageAnatomy";
import { BarChart, LineChart, SankeyChart, type SankeyLink, type SankeyNode } from "@/components/charts/Charts";
import { Callout, ChartCard, Container, DataTable, Legend, Section, Verdict } from "@/components/ui";
import { DeepDive, Insight, PlainMethods, Specialists, StepHero, StepPager } from "@/components/story";
import { C } from "@/lib/chart";
import { SYSTEM_SHORT } from "@/lib/glossary";
import { date, fmt, million } from "@/lib/format";
import { repoFile } from "@/lib/site";
import data from "@data/integration.json";
import site from "@data/site.json";

// The page reads in four parts: what the step does, its method in plain words, the result in one
// picture (who sends to whom), and what a hospital can do with it. The structure of the messages,
// the outages, the error queue, the interfaces and every check are folded at the end.

export const metadata: Metadata = {
  title: "Integration",
  description: "How the systems of a synthetic hospital exchange 1.46 million HL7 v2 and FHIR messages through one integration engine, and what each kind of message is made of.",
};

type Flow = {
  interface_id: string; name: string; kind: string; source: string; destination: string; protocol: string;
  content: string; ihe_profile: string; messages: number; filtered: number; delivered: number; rejected: number;
  retried: number; latency_p50_s: number | null; latency_p95_s: number | null; files: number | null; records: number | null;
};
type Link = { channel: string; source: string; destination: string; deliveries: number };
type Day = { day: string; messages: number; deliveries: number; retried: number; rejected: number;
  latency_p50_s: number; latency_p95_s: number; latency_max_s: number };
type Incident = { incident_id: string; kind: string; channel: string | null; destination: string | null; start_local: string;
  end_local: string; note: string; deliveries_affected: number; max_delay_minutes: number; retries: number };
type Found = { incident_id: string; detected: boolean; platform_incidents: number; scope: string; scope_right: boolean; messages_flagged: number };
type Check = { check: string; pass: boolean; detail: string };

const name = (id: string) => SYSTEM_SHORT[id] ?? id;
const names = (ids: string) => ids.split(",").map((x) => name(x.trim())).join(", ");

export default function IntegrationPage() {
  const flows = data.flows as unknown as Flow[];
  const links = data.links as unknown as Link[];
  const daily = data.daily as unknown as Day[];
  const incidents = data.incidents as unknown as Incident[];
  const found = new Map((data.platform_incidents.incidents as unknown as Found[]).map((f) => [f.incident_id, f]));
  const checks = data.checks as unknown as Check[];
  const anatomy = data.anatomy as unknown as Anatomy[];
  const L3 = site.layers.L3;

  // Sankey: sending system -> engine -> receiving system, in deliveries, the largest at the top.
  const sent = new Map<string, number>(), got = new Map<string, number>();
  for (const l of links) {
    sent.set(l.source, (sent.get(l.source) ?? 0) + l.deliveries);
    got.set(l.destination, (got.get(l.destination) ?? 0) + l.deliveries);
  }
  const largest = (m: Map<string, number>) => [...m].sort((a, b) => b[1] - a[1]).map(([id]) => id);
  const nodes: SankeyNode[] = [
    ...largest(sent).map((s) => ({ id: `src:${s}`, label: name(s), stage: 0 })),
    { id: "engine", label: "The hub", stage: 1 },
    ...largest(got).map((d) => ({ id: `dst:${d}`, label: name(d), stage: 2 })),
  ];
  const sankey: SankeyLink[] = [
    ...[...sent].map(([s, v]) => ({ source: `src:${s}`, target: "engine", value: v })),
    ...[...got].map(([d, v]) => ({ source: "engine", target: `dst:${d}`, value: v })),
  ];
  const totalDeliveries = links.reduce((a, l) => a + l.deliveries, 0);

  // One row per interface for the catalogue.
  const byIf = new Map<string, Flow[]>();
  for (const f of flows) byIf.set(f.interface_id, [...(byIf.get(f.interface_id) ?? []), f]);
  const catalogue = [...byIf.values()].map((fs) => ({
    id: fs[0].interface_id, name: fs[0].name, kind: fs[0].kind, from: names(fs[0].source),
    to: fs.map((f) => name(f.destination)).join(", "), protocol: fs[0].protocol, content: fs[0].content,
    ihe: fs[0].ihe_profile, volume: fs[0].kind === "batch" ? (fs[0].records ?? 0) : fs[0].messages,
    files: fs[0].files ?? 0,
  }));
  const realtime = catalogue.filter((c) => c.kind !== "batch");
  const batch = catalogue.filter((c) => c.kind === "batch");

  const volumes = (data.volumes as { channel: string; message_type: string; messages: number }[])
    .map((v) => ({ name: `${v.message_type} (${v.channel})`, value: v.messages }))
    .sort((a, b) => b.value - a.value);

  const incAreas = incidents.map((i) => ({ value: i.start_local.slice(0, 10), label: i.incident_id }));
  const engineHeld = incidents.reduce((a, i) => a + i.deliveries_affected, 0);
  const toPlatform = got.get("platform") ?? 0;
  const worst = [...incidents].sort((a, b) => b.max_delay_minutes - a.max_delay_minutes)[0];
  const pi = data.platform_incidents;
  const refused = (data.error_queue as { n: number; destination: string; status: string }[]);
  const refusedLab = refused.filter((r) => r.destination === "epr").reduce((a, r) => a + r.n, 0);
  const deliveredLater = refused.filter((r) => r.destination === "epr" && r.status === "resolved").reduce((a, r) => a + r.n, 0);
  // The text names the systems an admission goes to, the outage of the patient record and the three
  // outages that were found: it stands only while the data say so.
  const admission = links.filter((l) => l.channel === "IF-01").map((l) => l.destination).sort().join(" ");
  if (admission !== "epr lis pharmacy platform ris theatre") throw new Error("an admission goes to other systems: rewrite the result of the integration page");
  if (worst.destination !== "epr") throw new Error("the longest outage is no longer that of the patient record");
  if (pi.detected !== pi.planted_in_window || pi.scope_right !== pi.detected) throw new Error("an outage was not found, or on the wrong connection");
  if (L3.hl7_invalid + L3.fhir_invalid > 0 || L3.hl7_scope !== "all") throw new Error("not every message was checked and valid");
  const checksPassed = checks.filter((c) => c.pass).length;

  return (
    <>
      <StepHero n={2} does="The systems share no database. One hub receives every message, checks it and passes it on to every system that needs it." />

      <Container>
        <PlainMethods n={2} title="One hub instead of a line between every pair of systems"
          items={[
            {
              text: <>Without a hub, every pair of systems needs a connection of its own. Here each system knows only one
                address, the hub, and the hub works like a post office. It checks that a message is written in the agreed form,
                makes a copy for every system that needs it, and delivers. If a receiver is down, its post waits in the right
                order until the system is back.</>,
              figures: [
                { value: million(L3.messages), label: "messages sent" },
                { value: million(totalDeliveries), label: "deliveries, because most messages go to several systems" },
                { value: fmt.int(L3.hl7_invalid), label: "break the standard; every one was checked" },
              ],
              before: "HL7 is the common language of systems inside hospitals. FHIR is the newer standard, used here for the claims to the insurer.",
              terms: "integration engine, HL7 v2.5.1, FHIR R4, IHE profiles",
            },
          ]}
          practice={<>Otherwise every new connection needs its own translation, and the same field means two things. Here one
            catalogue lists every connection: who sends, who receives, in which form.</>} />

        <Section id="result" eyebrow="The result" title="Typed once, known wherever it is needed" className="pt-6">
          <div className="grid gap-8 rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8 xl:grid-cols-[20rem_1fr] xl:gap-14">
            <div>
              <p className="font-display text-5xl font-semibold text-ink tnum">{fmt.num(totalDeliveries / L3.messages, 1)} systems</p>
              <p className="mt-3 leading-relaxed">
                receive a message on average. An admission goes to six: the patient record, the laboratory, radiology, the
                pharmacy, the theatre and the data platform. Nobody types it again.
              </p>
              <p className="mt-4 border-l-2 border-accent/30 pl-4 text-[0.9375rem] leading-relaxed">
                <span className="font-semibold text-ink">And if a system is down?</span> Its messages wait. When the patient record
                stopped taking results for {fmt.num(worst.max_delay_minutes / 60, 1)} hours, {fmt.int(worst.deliveries_affected)} results
                queued up, and all of them arrived.
              </p>
            </div>
            <figure className="min-w-0">
              <figcaption>
                <p className="font-semibold text-ink">Deliveries from the sending to the receiving system</p>
                <p className="mb-4 mt-0.5 text-sm leading-snug text-muted">
                  From {date(site.period.simulation_start)} to {date(site.period.extract_at)}. A message sent to four systems counts four times.
                </p>
              </figcaption>
              <SankeyChart nodes={nodes} links={sankey} height={460} nodeGap={17} v="int"
                label={`Sankey diagram of ${fmt.int(totalDeliveries)} deliveries from ${sent.size} sending systems through the hub to ${got.size} receiving systems.`} />
              <details className="group mt-3 text-sm">
                <summary className="cursor-pointer select-none text-xs font-medium text-accent hover:underline">
                  <span className="group-open:hidden">Show the numbers</span>
                  <span className="hidden group-open:inline">Hide the numbers</span>
                </summary>
                <div className="mt-3">
                  <DataTable dense caption="Deliveries per link" rows={links as unknown as Record<string, unknown>[]} columns={[
                    { key: "channel", label: "Interface" },
                    { key: "source", label: "From", render: (r) => name(String(r.source)) },
                    { key: "destination", label: "To", render: (r) => name(String(r.destination)) },
                    { key: "deliveries", label: "Deliveries", align: "right", render: (r) => fmt.int(Number(r.deliveries)) },
                  ]} />
                </div>
              </details>
            </figure>
          </div>
        </Section>

        <Section id="matters" eyebrow="What it shows" title="What a hospital can do with it" className="pt-6">
          <div className="grid gap-10 md:grid-cols-3">
            <Insight value={`${pi.detected} of ${pi.planted_in_window}`} title="Notice a silent failure">
              A connection that stops gives no alarm. Three outages were hidden in the year, and the data platform found each of
              them from the delivery times alone.
            </Insight>
            <Insight value={fmt.int(refusedLab)} title="Lose no result">
              The patient record refused this many laboratory results, because it did not know the patient. They wait until
              someone has checked the identity; {fmt.int(deliveredLater)} have been delivered since, and {fmt.int(refusedLab - deliveredLater)} were
              still waiting when the data ends.
            </Insight>
            <Insight value={fmt.pct(toPlatform / totalDeliveries, 0)} title="Work with the data of today">
              This share of all deliveries goes to the data platform. It receives the same messages as the clinical systems, as
              they are sent. Only the systems without messages, such as nursing and the accounts, send files once a day or once a month.
            </Insight>
          </div>
        </Section>
      </Container>

      <Specialists title="How it is built and checked"
        intro={<>The hub is a model, written in Python, of an integration engine such as Rhapsody, Mirth Connect or Cloverleaf. The
          method and its references are in the <a className="text-accent underline" href={repoFile("docs/methods/L3_integration.md")}>L3 method document</a>.</>}>
        <DeepDive id="anatomy" title="Inside a message: one event, two standards" meta={`${anatomy.length} kinds of message`}
          summary="The structure of each kind of message in HL7 v2, and the FHIR resource for the same event.">
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Pick a kind of message. Left, its structure in HL7 v2, as the engine carried it; right, the FHIR resource that
            describes the same event. HL7 v2 is compact and positional; FHIR names every element and links resources by
            reference. The structure is read from a sample of the run’s own messages, and no value of a single message is shown.
          </p>
          <MessageAnatomy items={anatomy} />
        </DeepDive>

        <DeepDive id="check" title="The hidden outages, and how they were found" meta="1 chart · 1 table"
          summary={`${pi.detected} of ${pi.planted_in_window} found from the monitoring data alone, each on the right connection.`}>
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Three incidents were planted: a results listener that stopped after a certificate renewal, a pharmacy restart and
            a planned maintenance window. The data platform never sees the plan. It must find them in what an integration team
            sees every morning, and it did, each with the right scope.
          </p>
          <ChartCard title="Longest wait for an acknowledgement, per day"
            note="About 5 minutes on an ordinary day: one message the receiver briefly refused and the engine resent. The planted incidents stand out."
            source={<>Delivery log, maximum time from first attempt to acknowledgement per day, {site.period.year}.</>}
            table={<DataTable dense caption="Longest wait per day" rows={daily} columns={[
              { key: "day", label: "Day", render: (r) => date(r.day) },
              { key: "latency_max_s", label: "Longest wait", align: "right", render: (r) => `${fmt.num(r.latency_max_s / 60, 1)} min` },
              { key: "latency_p95_s", label: "95th percentile", align: "right", render: (r) => `${fmt.num(r.latency_p95_s, 2)} s` },
            ]} />}>
            <LineChart series={[{ name: "Longest wait", color: C.s1, data: daily.map((d) => [d.day, d.latency_max_s / 60]) }]}
              y="min0" height={280} refsX={incAreas} yMin={0}
              label={`Line chart of the longest acknowledgement wait per day: about 5 minutes on ordinary days, up to ${fmt.int(worst.max_delay_minutes)} minutes during incident ${worst.incident_id}.`} />
          </ChartCard>
          <div className="mt-6 rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable caption="Planted incidents" rows={incidents} columns={[
              { key: "incident_id", label: "Incident", render: (r) => <span className="whitespace-nowrap font-mono text-xs">{r.incident_id}</span> },
              { key: "note", label: "What happened", render: (r) => <>{r.note}<br /><span className="text-xs text-muted">{r.channel ? `${r.channel} → ${name(r.destination ?? "")}` : "All channels"}</span></> },
              { key: "start_local", label: "Window (local time)", render: (r) => <span className="text-xs">{r.start_local.slice(0, 16)}<br />to {r.end_local.slice(0, 16)}</span> },
              { key: "deliveries_affected", label: "Deliveries held", align: "right", render: (r) => fmt.int(r.deliveries_affected) },
              { key: "max_delay_minutes", label: "Longest wait", align: "right", render: (r) => `${fmt.int(r.max_delay_minutes)} min` },
              { key: "found", label: "Found by the platform", render: (r) => {
                const f = found.get(r.incident_id);
                return f ? <><Verdict pass={f.detected && f.scope_right} yes="Found" no="Missed" /><br /><span className="text-xs text-muted">{f.scope === "link" ? "one interface" : f.scope}</span></> : "–";
              } },
            ]} />
          </div>
        </DeepDive>

        <DeepDive id="errors" title="When a message is refused" meta="1 table"
          summary="The error queue at the extract: who refused what, and what became of it.">
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            The patient record refuses a laboratory result for a patient it does not know: the result has no record number,
            because the laboratory registered the patient by hand (an error planted in step 1). It answers{" "}
            <span className="font-mono">AE</span>, and the message waits in the error queue until someone checks the identity
            in office hours. The insurer refuses some claims with HTTP 422. The data platform accepts all of them, and flags
            what it cannot link.
          </p>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable caption="Error queue at the extract" rows={data.error_queue as { channel: string; destination: string; error_code: string; status: string; n: number }[]} columns={[
              { key: "channel", label: "Interface", render: (r) => <span className="font-mono text-xs">{r.channel}</span> },
              { key: "destination", label: "Refused by", render: (r) => name(r.destination) },
              { key: "error_code", label: "Answer", render: (r) => <span className="font-mono">{r.error_code}</span> },
              { key: "status", label: "Status", render: (r) => (r.status === "resolved" ? "Resolved and redelivered" : "Open") },
              { key: "n", label: "Messages", align: "right", render: (r) => fmt.int(r.n) },
            ]} />
          </div>
        </DeepDive>

        <DeepDive id="monitor" title="Watching the engine" meta="2 charts"
          summary="Messages per day; retries and refusals per day.">
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            What an integration team watches every morning. Messages queue in order behind the one that cannot be
            delivered, and drain once the destination is back; {fmt.int(engineHeld)} deliveries were held by the three
            planted incidents in all.
          </p>
          <div className="grid gap-6 lg:grid-cols-2">
            <ChartCard title="Messages per day"
              note="Weekdays carry about twice the weekend load: clinics, elective admissions and most orders stop at weekends."
              source={<>Delivery log, messages by day of first sending, {site.period.year}.</>}
              table={<DataTable dense caption="Messages per day" rows={daily} columns={[
                { key: "day", label: "Day", render: (r) => date(r.day) },
                { key: "messages", label: "Messages", align: "right", render: (r) => fmt.int(r.messages) },
                { key: "deliveries", label: "Deliveries", align: "right", render: (r) => fmt.int(r.deliveries) },
              ]} />}>
              <LineChart series={[{ name: "Messages", color: C.s1, data: daily.map((d) => [d.day, d.messages]) }]}
                y="int" height={260} label={`Line chart of messages per day in ${site.period.year}, between ${fmt.int(Math.min(...daily.map((d) => d.messages)))} and ${fmt.int(Math.max(...daily.map((d) => d.messages)))}.`} />
            </ChartCard>
            <ChartCard title="Retries and refusals per day"
              note="A retry is a message the receiver could not take at once and got 5 minutes later. A refusal goes to the error queue."
              source={<>Delivery log, {site.period.year}.</>}
              table={<DataTable dense caption="Retries and refusals per day" rows={daily} columns={[
                { key: "day", label: "Day", render: (r) => date(r.day) },
                { key: "retried", label: "Retried", align: "right", render: (r) => fmt.int(r.retried) },
                { key: "rejected", label: "Refused", align: "right", render: (r) => fmt.int(r.rejected) },
              ]} />}>
              <Legend items={[{ label: "Retried", color: C.s1, kind: "line" }, { label: "Refused (error queue)", color: C.s2, kind: "line" }]} />
              <div className="mt-2">
                <LineChart series={[
                  { name: "Retried", color: C.s1, data: daily.map((d) => [d.day, d.retried]) },
                  { name: "Refused (error queue)", color: C.s2, data: daily.map((d) => [d.day, d.rejected]) },
                ]} y="int" height={240} yMin={0} label="Line chart of retried and refused deliveries per day." />
              </div>
            </ChartCard>
          </div>
        </DeepDive>

        <DeepDive id="interfaces" title="The interface catalogue" meta={`${catalogue.length} interfaces`}
          summary="Every interface with its sender, receivers, protocol and IHE profile; the files of the batch interfaces.">
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Each interface has a number, a sender, receivers, a protocol and, where one exists, the IHE profile it follows.
            Systems without a real-time interface deliver files: daily for nursing, theatre, materials and coding, monthly
            for payroll, the ledger and the energy meters.
          </p>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable caption="Real-time interfaces" rows={realtime} columns={[
              { key: "id", label: "Id", render: (r) => <span className="whitespace-nowrap font-mono text-xs">{r.id}</span> },
              { key: "name", label: "Interface", render: (r) => <><span className="text-ink">{r.name}</span><br /><span className="text-xs text-muted">{r.from} → {r.to}</span></> },
              { key: "content", label: "Messages", render: (r) => <span className="font-mono text-xs">{r.content}</span> },
              { key: "protocol", label: "Protocol and profile", render: (r) => <span className="text-xs">{r.protocol}{r.ihe ? <><br /><span className="text-muted">{r.ihe}</span></> : null}</span> },
              { key: "volume", label: "Sent", align: "right", render: (r) => fmt.int(r.volume) },
            ]} />
          </div>
          <div className="mt-6 grid gap-6 lg:grid-cols-2 lg:items-start">
            <ChartCard title="Messages by type"
              note="Every test, exam and operation is charged (DFT); every clinic and emergency visit is registered (ADT^A04)."
              source="All messages the engine stored."
              table={<DataTable dense caption="Messages by type" rows={volumes} columns={[
                { key: "name", label: "Type (interface)" },
                { key: "value", label: "Messages", align: "right", render: (r) => fmt.int(r.value) },
              ]} />}>
              <BarChart data={volumes} v="int" label="Bar chart of messages by message type." />
            </ChartCard>
            <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
              <h3 className="font-semibold text-ink">Files</h3>
              <p className="mt-1 text-sm text-muted">CSV files over SFTP, picked up by the platform minutes after they are written.</p>
              <div className="mt-3">
                <DataTable dense caption="Batch interfaces" rows={batch} columns={[
                  { key: "id", label: "Id", render: (r) => <span className="whitespace-nowrap font-mono text-xs">{r.id}</span> },
                  { key: "name", label: "Content", render: (r) => <>{r.name}<br /><span className="text-xs text-muted">{r.from}</span></> },
                  { key: "files", label: "Files", align: "right", render: (r) => fmt.int(r.files) },
                  { key: "volume", label: "Records", align: "right", render: (r) => fmt.int(r.volume) },
                ]} />
              </div>
            </div>
          </div>
        </DeepDive>

        <DeepDive id="checks" title="Every check of the run" meta={`${checksPassed} of ${checks.length} pass`}
          summary="Parsing, strict validation, routing, the error queue, the incidents and the FHIR export.">
          <p className="mb-4 max-w-3xl text-sm leading-relaxed">
            Success criterion S3 asks that every message parse and pass strict validation and that every FHIR resource
            validate: {site.criteria.find((c) => c.id === "S3")?.result}. The run itself checks a sample of every kind of message
            strictly; the strict check of all of them is a command of its own (<span className="font-mono">hdvc validate-hl7</span>) and takes about an hour.
          </p>
          <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
            <DataTable caption="Integration checks" rows={checks} columns={[
              { key: "check", label: "Check" },
              { key: "detail", label: "Result", render: (r) => <span className="text-sm">{r.detail}</span> },
              { key: "pass", label: "", render: (r) => <Verdict pass={r.pass} yes="Pass" no="Fail" /> },
            ]} />
          </div>
          <div className="mt-6 grid gap-6 lg:grid-cols-2 lg:items-start">
            <div className="rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6">
              <h3 className="font-semibold text-ink">FHIR resources in the Bulk Data export</h3>
              <div className="mt-3">
                <DataTable dense caption="FHIR resources" rows={data.fhir} columns={[
                  { key: "resource", label: "Resource", render: (r) => <span className="font-mono text-xs">{r.resource}</span> },
                  { key: "resources", label: "Resources", align: "right", render: (r) => fmt.int(r.resources) },
                  { key: "invalid", label: "Invalid", align: "right", render: (r) => fmt.int(r.invalid) },
                ]} />
              </div>
            </div>
            <Callout title="What validation means here">
              HL7 v2 messages are checked against the message structures of HL7 v2.5.1 with the open-source library
              hl7apy in strict mode: structure, cardinality, data types and lengths. FHIR resources are checked against the
              official R4 JSON Schema and the required elements of the R4 StructureDefinitions. Both are structural checks:
              they do not prove that a receiving product would accept every message, which only an interface test with
              that product can show.
            </Callout>
          </div>
        </DeepDive>
      </Specialists>

      <Container className="pt-16">
        <StepPager n={2} />
      </Container>
    </>
  );
}
