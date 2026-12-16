"use client";

import { useMemo, useState } from "react";

type Node = { id: string; layer: string | null; type: string | null };
type ColumnTrace = { model: string; column: string; models: string[]; through: string[]; from: string[] };

const LAYERS: [string, string][] = [
  ["raw", "Raw"], ["staging", "Staging"], ["vault", "Patient index"], ["quality", "Quality"],
  ["core", "Core"], ["costing", "Costing"], ["marts", "Marts"],
];

function closure(start: string, next: Map<string, string[]>): Set<string> {
  const seen = new Set<string>(), todo = [start];
  while (todo.length) {
    for (const n of next.get(todo.pop()!) ?? []) if (!seen.has(n)) { seen.add(n); todo.push(n); }
  }
  return seen;
}

/** Model lineage in columns by layer: pick a model to light up what it reads and what reads it. */
export function LineageExplorer({ target, nodes, edges }: { target: string; nodes: Node[]; edges: [string, string][] }) {
  const [sel, setSel] = useState(target);
  const { up, down } = useMemo(() => {
    const parents = new Map<string, string[]>(), children = new Map<string, string[]>();
    for (const [a, b] of edges) {
      parents.set(b, [...(parents.get(b) ?? []), a]);
      children.set(a, [...(children.get(a) ?? []), b]);
    }
    return { up: closure(sel, parents), down: closure(sel, children) };
  }, [sel, edges]);
  const byLayer = LAYERS.map(([k, label]) => ({ k, label, items: nodes.filter((n) => n.layer === k) }))
    .filter((l) => l.items.length);
  return (
    <div>
      <p className="text-sm" aria-live="polite">
        <span className="font-mono text-ink">{sel}</span>
        <span className="text-muted"> reads {up.size} models and sources{down.size ? `; ${down.size} on this map read it` : ""}.</span>
        {sel !== target && (
          <button onClick={() => setSel(target)} className="ml-2 text-xs font-medium text-accent hover:underline">Back to {target}</button>
        )}
      </p>
      <div className="mt-3 grid max-h-[34rem] grid-cols-2 gap-3 overflow-y-auto pb-2 sm:max-h-none sm:grid-cols-4 sm:overflow-x-auto sm:overflow-y-visible lg:grid-cols-7">
        {byLayer.map((l) => (
          <div key={l.k} className="min-w-0 sm:min-w-[9rem]">
            <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">{l.label} <span className="font-normal">{l.items.length}</span></p>
            <ul className="space-y-0.5">
              {l.items.map((n) => {
                const state = n.id === sel ? "sel" : up.has(n.id) ? "up" : down.has(n.id) ? "down" : "off";
                const cls = {
                  sel: "bg-accent text-white",
                  up: "bg-accent-soft text-ink",
                  down: "bg-amber-50 text-ink ring-1 ring-amber-300",
                  off: "text-muted/70 hover:text-ink",
                }[state];
                return (
                  <li key={n.id}>
                    <button onClick={() => setSel(n.id)} aria-pressed={n.id === sel}
                      className={`w-full truncate rounded px-1.5 py-0.5 text-left font-mono text-[11px] transition-colors ${cls}`} title={n.id}>
                      {n.id}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        <li className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm bg-accent" aria-hidden="true" />selected</li>
        <li className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm bg-accent-soft ring-1 ring-accent-line" aria-hidden="true" />read by it (upstream)</li>
        <li className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-4 rounded-sm bg-amber-50 ring-1 ring-amber-300" aria-hidden="true" />reads it (downstream)</li>
      </ul>
    </div>
  );
}

const LAYER_OF = (qualified: string) => qualified.split(".")[0];

/** Column lineage: where one column of a mart comes from, raw column to result. */
export function ColumnTraces({ traces }: { traces: ColumnTrace[] }) {
  const [k, setK] = useState(0);
  const t = traces[k];
  const steps = LAYERS.map(([layer, label]) => ({
    label,
    cols: [...t.from, ...t.through].filter((c) => LAYER_OF(c) === layer),
  })).filter((s) => s.cols.length);
  const origin = new Set(t.from);
  return (
    <div>
      <label className="text-sm text-muted">
        Column{" "}
        <select value={k} onChange={(e) => setK(Number(e.target.value))}
          className="ml-1 rounded border border-line bg-white px-2 py-1 font-mono text-xs text-ink">
          {traces.map((x, i) => <option key={i} value={i}>{x.model}.{x.column}</option>)}
        </select>
      </label>
      <ol className="mt-4 space-y-3">
        {steps.map((s) => (
          <li key={s.label} className="grid grid-cols-[7rem_1fr] gap-3">
            <span className="pt-0.5 text-xs font-semibold uppercase tracking-wide text-muted">{s.label}</span>
            <span className="flex flex-wrap gap-1">
              {s.cols.map((c) => (
                <span key={c} className={"max-w-full break-all rounded px-1.5 py-0.5 font-mono text-[11px] text-body " +
                  (origin.has(c) ? "border-2 border-accent bg-white" : "border border-line bg-plane")}>
                  {c.split(".").slice(1).join(".")}
                </span>
              ))}
            </span>
          </li>
        ))}
        <li className="grid grid-cols-[7rem_1fr] gap-3">
          <span className="pt-0.5 text-xs font-semibold uppercase tracking-wide text-accent">Result</span>
          <span><span className="rounded bg-accent px-1.5 py-0.5 font-mono text-[11px] text-white">{t.model}.{t.column}</span></span>
        </li>
      </ol>
      <p className="mt-3 text-xs text-muted">
        <span className="mr-1 inline-block rounded border-2 border-accent px-1 font-mono">origin</span>
        where the trace starts: a raw column as received, or the output of a Python model (the patient index, the
        calendar), where SQL lineage ends.
      </p>
    </div>
  );
}
