import type { ReactNode } from "react";

// Building blocks shared by every page: one layout grid, one type scale.

export function Container({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={"mx-auto max-w-7xl px-5 sm:px-8 " + className}>{children}</div>;
}

export function PageHeader({ layer, title, lead, children }: {
  layer?: string; title: string; lead: ReactNode; children?: ReactNode;
}) {
  return (
    <div className="border-b border-line bg-plane">
      <Container className="py-12 sm:py-16">
        {layer && <p className="mb-3 text-xs font-semibold uppercase tracking-[0.16em] text-accent">{layer}</p>}
        <h1 className="max-w-3xl font-display text-4xl font-semibold leading-tight text-ink sm:text-5xl">{title}</h1>
        <div className="mt-4 max-w-3xl text-lg leading-relaxed text-body">{lead}</div>
        {children}
      </Container>
    </div>
  );
}

export function Section({ id, eyebrow, title, intro, children, className = "" }: {
  id?: string; eyebrow?: string; title: string; intro?: ReactNode; children: ReactNode; className?: string;
}) {
  return (
    <section id={id} className={"scroll-mt-28 py-12 " + className} aria-labelledby={id ? `${id}-title` : undefined}>
      {eyebrow && <p className="mb-3 text-xs font-semibold uppercase tracking-[0.16em] text-accent">{eyebrow}</p>}
      <h2 id={id ? `${id}-title` : undefined} className="max-w-4xl font-display text-3xl font-semibold leading-tight text-ink sm:text-[2.125rem]">{title}</h2>
      {intro && <div className="mt-4 max-w-3xl text-[1.0625rem] leading-relaxed">{intro}</div>}
      <div className="mt-6">{children}</div>
    </section>
  );
}

export function StatTile({ label, value, note }: { label: string; value: string; note?: ReactNode }) {
  return (
    <div className="rounded-xl bg-white p-4 ring-1 ring-black/[0.06]">
      <p className="text-sm text-muted">{label}</p>
      <p className="mt-1 font-display text-3xl font-semibold text-ink tnum">{value}</p>
      {note && <p className="mt-1 text-xs leading-snug text-muted">{note}</p>}
    </div>
  );
}

export function StatGrid({ children, cols = 4 }: { children: ReactNode; cols?: 2 | 3 | 4 | 6 }) {
  const c = { 2: "sm:grid-cols-2", 3: "sm:grid-cols-3", 4: "sm:grid-cols-2 lg:grid-cols-4", 6: "sm:grid-cols-3 lg:grid-cols-6" }[cols];
  return <div className={`grid grid-cols-2 gap-3 ${c}`}>{children}</div>;
}

/** A pass/fail mark that never relies on colour alone: icon and word. */
export function Verdict({ pass, yes = "Met", no = "Not met" }: { pass: boolean; yes?: string; no?: string }) {
  return pass ? (
    <span className="inline-flex items-center gap-1 font-medium text-good-ink whitespace-nowrap">
      <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4"><circle cx="8" cy="8" r="7" fill="#0aac23" /><path d="m4.8 8.2 2.1 2.1 4.3-4.6" fill="none" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
      {yes}
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 font-medium text-critical whitespace-nowrap">
      <svg aria-hidden="true" viewBox="0 0 16 16" className="h-4 w-4"><circle cx="8" cy="8" r="7" fill="#dc3c3d" /><path d="m5.5 5.5 5 5m0-5-5 5" stroke="#fff" strokeWidth="1.8" strokeLinecap="round" /></svg>
      {no}
    </span>
  );
}

export function Callout({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <div className="rounded-lg border border-accent-line bg-accent-soft px-5 py-4 text-sm leading-relaxed text-body">
      {title && <p className="mb-1 font-semibold text-ink">{title}</p>}
      {children}
    </div>
  );
}

export function Tag({ children }: { children: ReactNode }) {
  return <span className="inline-block rounded border border-line bg-plane px-1.5 py-0.5 font-mono text-xs text-body">{children}</span>;
}

export type Column<T> = {
  key: string;
  label: string;
  align?: "left" | "right";
  render?: (row: T) => ReactNode;
};

export function DataTable<T extends Record<string, unknown>>({ columns, rows, caption, dense = false }: {
  columns: Column<T>[]; rows: T[]; caption?: string; dense?: boolean;
}) {
  const pad = dense ? "py-1.5" : "py-2";
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr className="border-b border-line text-left">
            {columns.map((c) => (
              <th key={c.key} scope="col" className={`${pad} pr-4 font-semibold text-ink ${c.align === "right" ? "text-right" : ""}`}>{c.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line/70 last:border-0">
              {columns.map((c) => (
                <td key={c.key} className={`${pad} pr-4 align-top ${c.align === "right" ? "tnum whitespace-nowrap text-right" : ""}`}>
                  {c.render ? c.render(r) : String(r[c.key] ?? "–")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A chart with its title, a one-line "what this shows" note, the data source and a table view. */
export function ChartCard({ title, note, source, children, table, className = "" }: {
  title: string; note: ReactNode; source: ReactNode; children: ReactNode; table?: ReactNode; className?: string;
}) {
  return (
    <figure className={"rounded-2xl bg-white p-4 ring-1 ring-black/[0.06] sm:p-6 " + className}>
      <figcaption>
        <p className="font-semibold text-ink">{title}</p>
        <p className="mt-1 text-sm leading-snug text-muted">{note}</p>
      </figcaption>
      <div className="mt-4">{children}</div>
      <p className="mt-3 border-t border-line pt-3 text-xs text-muted">
        <span className="font-medium">Source:</span> {source}
      </p>
      {table && (
        <details className="group mt-2 text-sm">
          <summary className="cursor-pointer select-none text-xs font-medium text-accent hover:underline">
            <span className="group-open:hidden">Show the numbers</span>
            <span className="hidden group-open:inline">Hide the numbers</span>
          </summary>
          <div className="mt-3">{table}</div>
        </details>
      )}
    </figure>
  );
}

export function Legend({ items }: { items: { label: string; color: string; kind?: "line" | "box" | "dash" }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
      {items.map((it) => (
        <li key={it.label} className="flex items-center gap-1.5">
          {it.kind === "line" ? (
            <span aria-hidden="true" className="inline-block h-0.5 w-4 rounded" style={{ background: it.color }} />
          ) : it.kind === "dash" ? (
            <span aria-hidden="true" className="inline-block w-4 border-t-2 border-dashed" style={{ borderColor: it.color }} />
          ) : (
            <span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-sm" style={{ background: it.color }} />
          )}
          {it.label}
        </li>
      ))}
    </ul>
  );
}

/** A small line without axes for a tile: the shape of a monthly series, with its last point marked. */
export function Sparkline({ values, label, width = 160, height = 36 }: { values: number[]; label: string; width?: number; height?: number }) {
  if (values.length < 2) return null;
  const lo = Math.min(...values), hi = Math.max(...values), span = hi - lo || 1, pad = 4;
  const pts = values.map((v, i) => [pad + (i * (width - 2 * pad)) / (values.length - 1), height - pad - ((v - lo) / span) * (height - 2 * pad)]);
  const d = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`).join("");
  const [lx, ly] = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${width} ${height}`} width={width} height={height} role="img" aria-label={label} className="block max-w-full">
      <path d={d} fill="none" stroke="#257de0" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={lx} cy={ly} r={3} fill="#257de0" stroke="#fff" strokeWidth={1.5} />
    </svg>
  );
}
