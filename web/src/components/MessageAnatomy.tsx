"use client";

import { useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { fmt } from "@/lib/format";
import { HL7_SEGMENTS, SYSTEM_SHORT } from "@/lib/glossary";

// How a kind of message is built, read from a sample of the messages the engine stored: the
// segments and fields of HL7 v2, the elements of the FHIR resource for the same event, and how
// the two meet. Values appear only where every message of the sample has the same one; every
// other field shows its place, ‹PID-3›, and not what it held (D-059).

export type Field = { n: number; name: string | null; type: string | null; filled: number; value: string | null };
export type Segment = { segment: string; present: number; repeats_median: number; fields: Field[] };
export type Element = { path: string; filled: number; value: unknown };
export type Anatomy = {
  type: string; from: string; what: string; channel: string; messages: number; sample: number; format: string;
  segments?: Segment[]; elements?: Element[];
  fhir: { resource: string; how: string; linked: number; elements: Element[] } | null;
};

const CODE = "overflow-x-auto rounded-xl bg-navy p-4 font-mono text-[12px] leading-relaxed text-slate-200 sm:p-5";

function Hl7({ segments }: { segments: Segment[] }) {
  return (
    <div className={CODE}>
      {segments.map((s) => {
        const max = Math.max(...s.fields.map((f) => f.n));
        const byN = new Map(s.fields.map((f) => [f.n, f]));
        const from = s.segment === "MSH" ? 2 : 1;
        const parts: ReactNode[] = [];
        const bar = (key: string) => <span key={key} className="text-slate-500">|</span>;
        let n = from;
        while (n <= max) {
          const f = byN.get(n);
          if (!f) {
            // A run of empty fields: written out up to three, longer runs folded into one mark.
            let end = n;
            while (end + 1 <= max && !byN.has(end + 1)) end++;
            const run = end - n + 1;
            if (run > 3) {
              if (n > from) parts.push(bar(`p${n}`));
              parts.push(<span key={`r${n}`} title={`${s.segment}-${n} to ${s.segment}-${end}: empty`} className="text-slate-400">…</span>);
            } else {
              for (let i = n; i <= end; i++) if (i > from) parts.push(bar(`p${i}`));
            }
            n = end + 1;
            continue;
          }
          if (n > from) parts.push(bar(`p${n}`));
          const tip = `${s.segment}-${n}${f.name ? ` ${f.name}` : ""}${f.type ? ` (${f.type})` : ""}${f.filled < 0.995 ? `, filled in ${fmt.pct(f.filled, 0)}` : ""}`;
          parts.push(f.value !== null
            ? <span key={n} title={tip} className="text-slate-100">{f.value}</span>
            : <span key={n} title={tip} className="rounded bg-accent-dark/15 px-0.5 text-accent-dark">‹{s.segment}-{n}›</span>);
          n++;
        }
        return (
          <div key={s.segment} className="break-all">
            <abbr title={HL7_SEGMENTS[s.segment] ?? s.segment} className="font-semibold text-white no-underline">{s.segment}</abbr>
            <span className="text-slate-500">|</span>{parts}
            {s.repeats_median > 1 && <span className="ml-3 text-slate-400">× {fmt.num(s.repeats_median, 0)}</span>}
          </div>
        );
      })}
    </div>
  );
}

function literal(v: unknown): string {
  return typeof v === "string" ? `"${v}"` : String(v);
}

function Json({ elements, resource }: { elements: Element[]; resource: string }) {
  return (
    <div className={CODE}>
      {elements.map((e) => (
        <div key={e.path} className="pl-6 -indent-6 [overflow-wrap:anywhere]">
          <span className="text-slate-400">{resource}.</span><span className="text-white">{e.path}</span>
          <span className="text-slate-500"> = </span>
          {e.value !== null && e.value !== undefined
            ? <span className="text-slate-100">{literal(e.value)}</span>
            : <span className="rounded bg-accent-dark/15 px-0.5 text-accent-dark">‹value›</span>}
          {e.filled < 0.995 && <span className="ml-2 whitespace-nowrap text-slate-400">in {fmt.pct(e.filled, 0)}</span>}
        </div>
      ))}
    </div>
  );
}

function Fields({ segments }: { segments: Segment[] }) {
  return (
    <details className="group mt-3 text-sm">
      <summary className="cursor-pointer select-none text-xs font-medium text-accent hover:underline">
        <span className="group-open:hidden">Show every field with its name</span>
        <span className="hidden group-open:inline">Hide the fields</span>
      </summary>
      <div className="mt-3 max-h-96 overflow-auto">
        <table className="w-full border-collapse text-xs">
          <caption className="sr-only">Fields of the message</caption>
          <thead><tr className="border-b border-line text-left">
            <th scope="col" className="py-1 pr-3 font-semibold text-ink">Field</th>
            <th scope="col" className="py-1 pr-3 font-semibold text-ink">Name in HL7 v2.5.1</th>
            <th scope="col" className="py-1 pr-3 font-semibold text-ink">Type</th>
            <th scope="col" className="py-1 text-right font-semibold text-ink">Filled</th>
          </tr></thead>
          <tbody>
            {segments.flatMap((s) => s.fields.map((f) => (
              <tr key={`${s.segment}-${f.n}`} className="border-b border-line/60 last:border-0">
                <td className="whitespace-nowrap py-1 pr-3 font-mono">{s.segment}-{f.n}</td>
                <td className="py-1 pr-3">{f.name ?? "–"}{f.value !== null && <span className="text-muted"> · always <span className="font-mono">{f.value}</span></span>}</td>
                <td className="py-1 pr-3 font-mono">{f.type ?? "–"}</td>
                <td className="py-1 text-right tnum">{fmt.pct(f.filled, 0)}</td>
              </tr>
            )))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export default function MessageAnatomy({ items }: { items: Anatomy[] }) {
  const [k, setK] = useState(1);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const m = items[k];
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const n = (k + d + items.length) % items.length;
    setK(n);
    tabs.current[n]?.focus();
  };
  const id = (x: Anatomy) => `${x.type}-${x.from}`.replace(/[^A-Za-z0-9-]/g, "-");
  const fhirLeft = m.type.startsWith("FHIR");
  return (
    <div>
      <div role="tablist" aria-label="Kinds of message" onKeyDown={onKey} className="flex flex-wrap gap-1.5">
        {items.map((x, n) => (
          <button key={id(x)} ref={(el) => { tabs.current[n] = el; }} role="tab" id={`tab-${id(x)}`} aria-controls={`panel-${id(x)}`}
            aria-selected={n === k} tabIndex={n === k ? 0 : -1} onClick={() => setK(n)}
            className={"rounded-full px-3 py-1.5 text-sm ring-1 transition-colors " +
              (n === k ? "bg-navy text-white ring-navy" : "bg-white text-ink ring-line hover:ring-accent")}>
            {x.what}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${id(m)}`} aria-labelledby={`tab-${id(m)}`} className="mt-5 rounded-2xl bg-white p-5 ring-1 ring-black/[0.06] sm:p-8">
        <p className="text-sm text-muted">
          <span className="font-mono text-ink">{m.type}</span> from {SYSTEM_SHORT[m.from] ?? m.from} on {m.channel}:{" "}
          {fmt.int(m.messages)} messages in the run. Structure read from {fmt.int(m.sample)} of them.
        </p>
        <div className="mt-5 grid gap-6 xl:grid-cols-2">
          <div className="min-w-0">
            <h3 className="font-semibold text-ink">{fhirLeft ? "FHIR R4 Claim, as sent to the insurer" : "HL7 v2.5.1, as the engine carried it"}</h3>
            <p className="mb-3 mt-1 text-sm text-muted">
              {fhirLeft ? "Every element by name; arrays are folded into their paths." : "A field is known by its place: PID-3 is the third field of the patient segment."}
            </p>
            {m.segments ? <Hl7 segments={m.segments} /> : <Json elements={m.elements ?? []} resource="Claim" />}
            {m.segments && <Fields segments={m.segments} />}
          </div>
          <div className="min-w-0">
            {m.fhir ? (
              <>
                <h3 className="font-semibold text-ink">FHIR R4 {m.fhir.resource}, the same event in the Bulk Data export</h3>
                <p className="mb-3 mt-1 text-sm text-muted">Every element by name; a reference points to another resource.</p>
                <Json elements={m.fhir.elements} resource={m.fhir.resource} />
              </>
            ) : (
              <div className="flex h-full min-h-48 items-center justify-center rounded-xl border border-dashed border-line p-6 text-center text-sm text-muted">
                No FHIR resource describes this event: in the model, imaging reports and clinical documents travel only as HL7 v2.
              </div>
            )}
          </div>
        </div>
        <div className="mt-6 grid gap-4 border-t border-line pt-5 text-sm sm:grid-cols-[auto_1fr] sm:items-start sm:gap-6">
          {m.fhir && (
            <>
              <p className="font-display text-3xl font-semibold text-ink tnum">{fmt.pct(m.fhir.linked, 1)}</p>
              <p className="leading-relaxed">
                <span className="font-medium text-ink">How they meet.</span> {m.fhir.how}. Checked on the sample: this share of
                the messages found their {m.fhir.resource}.
                {m.fhir.linked < 0.995 && m.type === "ORU^R01" && <> The rest carry no order number and no visit number: they are results for patients the laboratory registered by hand, an error planted on purpose. The data platform links them later (step 3).</>}
              </p>
            </>
          )}
        </div>
        <p className="mt-4 text-xs text-muted">
          ‹PID-3› marks a field that is filled but differs from message to message: its value is not shown. Plain text is a value every
          sampled message shares; … folds a run of empty fields. Hover a field for its name. Names are replaced by the word SYNTHETIC in every message.
        </p>
      </div>
    </div>
  );
}
