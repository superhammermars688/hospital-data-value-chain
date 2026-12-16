"use client";

// Chart components. Pages pass plain data and the name of a formatter; the options,
// with their formatter functions, are built here in the browser.

import { useMemo } from "react";
import EChart from "./EChart";
import { BLUES, C, baseOption, categoryAxis, escapeHtml, refLine, timeAxis, tipRow, tipTitle, valueAxis } from "@/lib/chart";
import { type FmtKey, date as fmtDate, fmtBy } from "@/lib/format";

type XY = [string | number, number | null];

export type LineSeries = {
  name: string;
  color: string;
  data: XY[];
  dashed?: boolean;
  area?: boolean;
  width?: number;
  step?: boolean;
  /** Single marked points instead of a line: a larger dot, named beside it. */
  mark?: boolean;
};

export type Band = { name: string; color: string; lower: XY[]; upper: XY[] };

type Ref = { value: number; label: string };
type Area = { from: string; to: string; label: string };

/** Lines over time (or over ordered categories), one axis, a crosshair tooltip listing every series. */
export function LineChart({ series, bands = [], height = 300, label, y, x = "time", yMin, yMax, refs = [], refsX = [],
  areas = [], xFormat = "date", xSplit, showSymbols = false }: {
  series: LineSeries[]; bands?: Band[]; height?: number; label: string; y: FmtKey; x?: "time" | "category";
  yMin?: number; yMax?: number; refs?: Ref[]; refsX?: { value: string; label: string }[]; areas?: Area[];
  xFormat?: "date" | "day" | "month" | "mon"; showSymbols?: boolean;
  /** About how many parts the time axis has; without it ECharts decides from the dates alone. */
  xSplit?: number;
}) {
  const option = useMemo(() => {
    const xLabel = (v: string | number) => {
      if (x !== "time") return String(v);
      // ECharts reads "2025-03-01" as local midnight and puts its ticks there: format the
      // local calendar date, never the UTC one (which is the day before east of Greenwich).
      const d = new Date(v);
      const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      // "4 Mar 2025", "4 Mar", "Mar 2025" or "Mar".
      const [from, to] = { date: [0, 3], day: [0, 2], month: [1, 3], mon: [1, 2] }[xFormat];
      return fmtDate(iso).split(" ").slice(from, to).join(" ");
    };
    const out: Record<string, unknown>[] = [];
    for (const b of bands) {
      // Stacked pair: an invisible lower line and the difference on top, filled.
      out.push({ name: `${b.name} lower`, type: "line", data: b.lower, stack: b.name, symbol: "none",
        lineStyle: { opacity: 0 }, silent: true, tooltip: { show: false } });
      out.push({ name: b.name, type: "line", stack: b.name, symbol: "none", lineStyle: { opacity: 0 },
        areaStyle: { color: b.color }, silent: true,
        data: b.upper.map((p, i) => [p[0], p[1] === null || b.lower[i][1] === null ? null : (p[1] as number) - (b.lower[i][1] as number)]) });
    }
    series.forEach((s, i) => {
      out.push({
        name: s.name, type: "line", data: s.data, step: s.step ? "middle" : undefined,
        showSymbol: showSymbols || s.mark, showAllSymbol: true, symbolSize: s.mark ? 14 : 7, symbol: "circle",
        label: s.mark ? { show: true, position: "right", color: C.ink, fontSize: 12, fontWeight: 600, formatter: s.name } : undefined,
        lineStyle: { color: s.color, width: s.width ?? 2, type: s.dashed ? [6, 4] : "solid", cap: "round", join: "round" },
        itemStyle: { color: s.color, borderColor: "#fff", borderWidth: 2 },
        areaStyle: s.area ? { color: s.color, opacity: 0.1 } : undefined,
        emphasis: { disabled: true },
        markLine: i === 0 && (refs.length || refsX.length)
          ? { ...refLine(0, ""), data: [...refs.map((r) => ({ yAxis: r.value, label: { formatter: r.label } })),
            ...refsX.map((r) => ({ xAxis: r.value, label: { formatter: r.label, position: "end", rotate: 0 } }))] }
          : undefined,
        markArea: i === 0 && areas.length
          ? { silent: true, itemStyle: { color: "rgba(100,116,139,0.10)" },
            label: { color: C.muted, fontSize: 11, position: "insideTop" },
            data: areas.map((a) => [{ xAxis: a.from, name: a.label }, { xAxis: a.to }]) }
          : undefined,
      });
    });
    const bandNames = new Set(bands.map((b) => b.name));
    return {
      ...baseOption(),
      grid: { left: 8, right: 16, top: refsX.length ? 30 : 16, bottom: 8, containLabel: true },
      tooltip: {
        ...(baseOption().tooltip as object), trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: C.axis, width: 1 } },
        formatter: (ps: { seriesName: string; value: XY; color: string; axisValue: string | number }[]) => {
          if (!ps.length) return "";
          let html = tipTitle(xLabel(ps[0].axisValue ?? ps[0].value[0]));
          for (const p of ps) {
            if (p.seriesName.endsWith(" lower") || bandNames.has(p.seriesName)) continue;
            const v = Array.isArray(p.value) ? p.value[1] : (p.value as unknown as number);
            if (v === null || v === undefined) continue;
            const s = series.find((q) => q.name === p.seriesName);
            html += tipRow(s?.color ?? p.color, fmtBy(y, v as number), p.seriesName);
          }
          for (const b of bands) {
            const t = ps[0].value[0];
            const lo = b.lower.find((q) => q[0] === t)?.[1];
            const hi = b.upper.find((q) => q[0] === t)?.[1];
            if (lo !== undefined && hi !== undefined && lo !== null && hi !== null) {
              html += tipRow(C.wash1b, `${fmtBy(y, lo)} to ${fmtBy(y, hi)}`, b.name, "box");
            }
          }
          return html;
        },
      },
      xAxis: x === "time"
        ? timeAxis({ splitNumber: xSplit, axisLabel: { color: C.muted, hideOverlap: true, formatter: (v: number) => xLabel(v) } })
        : categoryAxis({ boundaryGap: false }),
      yAxis: valueAxis({ min: yMin, max: yMax, scale: yMin === undefined, axisLabel: { color: C.muted, formatter: (v: number) => fmtBy(y, v) } }),
      series: out,
    };
  }, [series, bands, y, x, yMin, yMax, refs, refsX, areas, xFormat, xSplit, showSymbols]);
  return <EChart option={option} height={height} label={label} />;
}

export type BarDatum = { name: string; value: number; color?: string; note?: string };

/** On a phone the names beside horizontal bars get less room, so that the bars keep about half of the width.
 *  The value axis has fewer marks, and no numbers where each bar carries its own. */
const narrowBars = (valueLabels: boolean) => [{ query: { maxWidth: 480 }, option: {
  yAxis: { axisLabel: { width: 132, overflow: "break", fontSize: 10, lineHeight: 12 } },
  xAxis: { splitNumber: 2, axisLabel: { show: !valueLabels } },
} }];

/** Bars on one baseline. Horizontal by default (names read easily); one colour unless a bar carries its own. */
export function BarChart({ data, height, label, v, horizontal = true, color = C.s1, refs = [], valueLabels = true,
  min, max }: {
  data: BarDatum[]; height?: number; label: string; v: FmtKey; horizontal?: boolean; color?: string; refs?: Ref[];
  valueLabels?: boolean; min?: number; max?: number;
}) {
  const h = height ?? (horizontal ? Math.max(120, data.length * 30 + 40) : 280);
  const option = useMemo(() => {
    const names = data.map((d) => d.name);
    const values = data.map((d) => ({
      value: d.value,
      itemStyle: { color: d.color ?? color, borderRadius: horizontal ? (d.value >= 0 ? [0, 4, 4, 0] : [4, 0, 0, 4]) : (d.value >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4]) },
    }));
    // A number written across the reference line cannot be read. An invisible bar that ends at the line, or beyond it,
    // carries the numbers instead.
    const labelsBeyond = valueLabels && horizontal && refs.length > 0;
    const labels = { show: true, position: horizontal ? "right" : "top", color: C.body, fontSize: 11,
      formatter: (p: { dataIndex: number }) => fmtBy(v, data[p.dataIndex].value) };
    const cat = categoryAxis({ data: names, inverse: horizontal, axisLabel: { color: C.body, ...(horizontal ? { width: 180, overflow: "break", lineHeight: 14 } : {}) } });
    const val = valueAxis({ min, max, splitNumber: 4, axisLabel: { color: C.muted, hideOverlap: true, formatter: (x: number) => fmtBy(v, x) } });
    return {
      ...baseOption(),
      grid: { left: 8, right: valueLabels && horizontal ? 64 : 16, top: refs.length && horizontal ? 24 : 12, bottom: 8, containLabel: true },
      tooltip: {
        ...(baseOption().tooltip as object), trigger: "item",
        formatter: (p: { dataIndex: number }) => {
          const d = data[p.dataIndex];
          return tipTitle(d.name) + tipRow(d.color ?? color, fmtBy(v, d.value), d.note ?? "", "box");
        },
      },
      xAxis: horizontal ? val : cat,
      yAxis: horizontal ? cat : val,
      series: [{
        type: "bar", data: values, barMaxWidth: 22, barCategoryGap: "35%", barGap: "-100%",
        label: valueLabels && !labelsBeyond ? labels : undefined,
        markLine: refs.length ? { ...refLine(0, ""), data: refs.map((r) => (horizontal ? { xAxis: r.value } : { yAxis: r.value })),
          label: { formatter: refs[0].label, color: C.muted, fontSize: 11, position: "start" } } : undefined,
      }, ...(labelsBeyond ? [{
        type: "bar", data: data.map((d) => Math.max(d.value, refs[0].value)), barMaxWidth: 22, barCategoryGap: "35%", barGap: "-100%",
        itemStyle: { color: "transparent" }, silent: true, label: labels,
      }] : [])],
      ...(horizontal ? { media: narrowBars(valueLabels) } : {}),
    };
  }, [data, horizontal, color, v, refs, valueLabels, min, max]);
  return <EChart option={option} height={h} label={label} />;
}

/** Grouped bars: several named series over the same categories, with a legend above. */
export function GroupedBars({ categories, series, height = 300, label, v, horizontal = false }: {
  categories: string[]; series: { name: string; color: string; values: (number | null)[] }[]; height?: number;
  label: string; v: FmtKey; horizontal?: boolean;
}) {
  const option = useMemo(() => {
    const cat = categoryAxis({ data: categories, inverse: horizontal, axisLabel: { color: C.body } });
    const val = valueAxis({ axisLabel: { color: C.muted, formatter: (x: number) => fmtBy(v, x) } });
    return {
      ...baseOption(),
      grid: { left: 8, right: 16, top: 12, bottom: 8, containLabel: true },
      tooltip: {
        ...(baseOption().tooltip as object), trigger: "axis", axisPointer: { type: "shadow", shadowStyle: { color: "rgba(100,116,139,0.08)" } },
        formatter: (ps: { seriesName: string; value: number; axisValue: string; color: string }[]) =>
          tipTitle(ps[0]?.axisValue ?? "") + ps.map((p) => tipRow(series.find((s) => s.name === p.seriesName)?.color ?? p.color, fmtBy(v, p.value), p.seriesName, "box")).join(""),
      },
      xAxis: horizontal ? val : cat,
      yAxis: horizontal ? cat : val,
      series: series.map((s) => ({
        name: s.name, type: "bar", data: s.values, barMaxWidth: 18, barGap: "15%",
        itemStyle: { color: s.color, borderRadius: horizontal ? [0, 3, 3, 0] : [3, 3, 0, 0] },
      })),
      ...(horizontal ? { media: narrowBars(false) } : {}),
    };
  }, [categories, series, v, horizontal]);
  return <EChart option={option} height={height} label={label} />;
}

export type SankeyNode = { id: string; label: string; stage: number };
export type SankeyLink = { source: string; target: string; value: number };

/** Flows between stages; node and link width proportional to the amount. */
export function SankeyChart({ nodes, links, height = 520, nodeGap = 9, label, v }: {
  nodes: SankeyNode[]; links: SankeyLink[]; height?: number; nodeGap?: number; label: string; v: FmtKey;
}) {
  const option = useMemo(() => {
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const stageColor = [C.s1, "#2370cd", "#1757ac"];
    return {
      ...baseOption(),
      tooltip: {
        ...(baseOption().tooltip as object), trigger: "item",
        formatter: (p: { dataType: string; data: { source?: string; target?: string; name?: string; value: number }; value: number }) => {
          if (p.dataType === "edge") {
            const s = byId.get(p.data.source!)?.label ?? "", t = byId.get(p.data.target!)?.label ?? "";
            return tipTitle(`${s} → ${t}`) + tipRow(C.s1, fmtBy(v, p.data.value), "", "box");
          }
          const n = byId.get(p.data.name!);
          return tipTitle(n?.label ?? "") + tipRow(C.s1, fmtBy(v, p.value), "", "box");
        },
      },
      series: [{
        type: "sankey", left: 8, right: 170, top: 8, bottom: 8, nodeWidth: 10, nodeGap, draggable: false,
        layoutIterations: 0, nodeAlign: "justify",
        data: nodes.map((n) => ({ name: n.id, depth: n.stage, itemStyle: { color: stageColor[n.stage] ?? C.s1, borderWidth: 0 } })),
        links: links.filter((l) => l.value > 0),
        lineStyle: { color: "source", opacity: 0.18, curveness: 0.5 },
        emphasis: { focus: "adjacency", lineStyle: { opacity: 0.45 } },
        label: { color: C.body, fontSize: 12, formatter: (p: { name: string; value: number }) => `${byId.get(p.name)?.label ?? p.name}  {v|${fmtBy(v, p.value)}}`,
          rich: { v: { color: C.muted, fontSize: 11 } } },
      }],
    };
  }, [nodes, links, nodeGap, v]);
  return <EChart option={option} height={height} label={label} minWidth={680} />;
}

/** A grid of cells coloured by magnitude on one sequential blue ramp, with a scale. */
export function Heatmap({ rows, cols, cells, height, label, v }: {
  rows: string[]; cols: string[]; cells: [number, number, number | null][]; height?: number; label: string; v: FmtKey;
}) {
  const h = height ?? rows.length * 34 + 90;
  const option = useMemo(() => {
    const vals = cells.map((c) => c[2]).filter((x): x is number => x !== null);
    const max = Math.max(...vals);
    return {
      ...baseOption(),
      grid: { left: 8, right: 16, top: 8, bottom: 56, containLabel: true },
      tooltip: {
        ...(baseOption().tooltip as object), trigger: "item",
        formatter: (p: { value: [number, number, number | null] }) =>
          tipTitle(`${rows[p.value[1]]} · ${cols[p.value[0]]}`) + tipRow(C.s1, fmtBy(v, p.value[2]), "", "box"),
      },
      xAxis: categoryAxis({ data: cols, position: "top", axisLabel: { color: C.body, interval: 0, fontSize: 11 }, axisLine: { show: false } }),
      yAxis: categoryAxis({ data: rows, inverse: true, axisLabel: { color: C.body }, axisLine: { show: false } }),
      visualMap: { min: 0, max, calculable: false, orient: "horizontal", left: "center", bottom: 4, itemWidth: 12, itemHeight: 160,
        inRange: { color: [BLUES[0], BLUES[4], BLUES[8], BLUES[12]] }, text: [fmtBy(v, max), fmtBy(v, 0)],
        textStyle: { color: C.muted, fontSize: 11 } },
      series: [{
        // White numbers on the dark cells: above 60% of the scale dark ink falls below the contrast text needs.
        type: "heatmap", data: cells.map((c) => ({ value: c, label: { color: (c[2] ?? 0) > 0.6 * max ? "#fff" : C.ink } })),
        itemStyle: { borderColor: "#fff", borderWidth: 2, borderRadius: 3 },
        label: { show: true, fontSize: 10, formatter: (p: { value: [number, number, number | null] }) => (p.value[2] === null ? "" : fmtBy(v, p.value[2])) },
        emphasis: { itemStyle: { borderColor: C.ink, borderWidth: 1 } },
      }],
    };
  }, [rows, cols, cells, v]);
  return <EChart option={option} height={h} label={label} minWidth={170 + cols.length * 50} />;
}

export type Point = { x: number; y: number; name: string; detail?: string; highlight?: "current" | "knee" | "pick" };

/** A cloud of points, one series, with highlighted points named. */
export function ScatterChart({ points, height = 360, label, xf, yf, xName, yName, onPick }: {
  points: Point[]; height?: number; label: string; xf: FmtKey; yf: FmtKey; xName: string; yName: string;
  onPick?: (i: number) => void;
}) {
  const option = useMemo(() => {
    const hl = points.map((p, i) => ({ p, i })).filter(({ p }) => p.highlight);
    return {
      ...baseOption(),
      grid: { left: 8, right: 24, top: 24, bottom: 28, containLabel: true },
      tooltip: {
        ...(baseOption().tooltip as object), trigger: "item",
        formatter: (q: { dataIndex: number; seriesIndex: number; data: { idx?: number } }) => {
          const p = points[q.data?.idx ?? q.dataIndex];
          if (!p) return "";
          return tipTitle(p.name) + tipRow(C.s1, fmtBy(xf, p.x), xName, "box") + tipRow(C.s1, fmtBy(yf, p.y), yName, "box")
            + (p.detail ? `<div style="color:${C.muted};margin-top:4px;max-width:280px;white-space:normal">${escapeHtml(p.detail)}</div>` : "");
        },
      },
      xAxis: valueAxis({ name: xName, nameLocation: "middle", nameGap: 30, scale: true, axisLabel: { color: C.muted, hideOverlap: true, formatter: (x: number) => fmtBy(xf, x) } }),
      yAxis: valueAxis({ name: yName, nameLocation: "end", nameGap: 12, scale: true, nameTextStyle: { align: "left", color: C.muted }, axisLabel: { color: C.muted, hideOverlap: true, formatter: (x: number) => fmtBy(yf, x) } }),
      series: [
        {
          type: "scatter", symbolSize: 9, data: points.map((p, i) => ({ value: [p.x, p.y], idx: i })),
          itemStyle: { color: C.s1, opacity: 0.55, borderColor: "#fff", borderWidth: 1 },
          emphasis: { itemStyle: { opacity: 1, borderColor: C.ink, borderWidth: 1.5 } },
        },
        {
          type: "scatter", symbolSize: 13, z: 5,
          data: hl.map(({ p, i }) => ({ value: [p.x, p.y], idx: i, name: p.highlight })),
          itemStyle: { color: (q: { data: { name: string } }) => (q.data.name === "current" ? C.ink : q.data.name === "pick" ? C.s2 : C.s2), borderColor: "#fff", borderWidth: 2 },
          label: { show: true, position: "right", color: C.ink, fontSize: 12, fontWeight: 600,
            formatter: (q: { data: { idx: number } }) => points[q.data.idx].name },
        },
      ],
    };
  }, [points, xf, yf, xName, yName]);
  const events = useMemo(() => (onPick ? { click: (p: unknown) => {
    const q = p as { data?: { idx?: number } };
    if (q.data?.idx !== undefined) onPick(q.data.idx);
  } } : undefined), [onPick]);
  return <EChart option={option} height={height} label={label} onEvents={events} />;
}

export type Estimate = { name: string; value: number; lo: number | null; hi: number | null; muted?: boolean };

/** Point estimates with intervals on one axis, a zero line, names on the left. */
export function DotWhisker({ items, height, label, v, zero = 0, horizontal = true, refs = [] }: {
  items: Estimate[]; height?: number; label: string; v: FmtKey; zero?: number; horizontal?: boolean; refs?: Ref[];
}) {
  const h = height ?? (horizontal ? Math.max(140, items.length * 34 + 50) : 300);
  const option = useMemo(() => {
    const names = items.map((d) => d.name);
    const cat = categoryAxis({ data: names, inverse: horizontal, axisLabel: { color: C.body }, boundaryGap: true });
    const val = valueAxis({ scale: true, axisLabel: { color: C.muted, formatter: (x: number) => fmtBy(v, x) } });
    // The zero line is drawn only where the axis reaches it; a line outside the axis would hide the others.
    const ends = items.flatMap((d) => [d.value, d.lo ?? d.value, d.hi ?? d.value]);
    const lines = [...(Math.min(...ends) <= zero && zero <= Math.max(...ends) ? [{ value: zero, label: "" }] : []), ...refs];
    return {
      ...baseOption(),
      grid: { left: 8, right: 24, top: 16, bottom: 8, containLabel: true },
      tooltip: {
        ...(baseOption().tooltip as object), trigger: "item",
        formatter: (p: { dataIndex: number }) => {
          const d = items[p.dataIndex];
          return tipTitle(d.name) + tipRow(C.s1, fmtBy(v, d.value), "estimate", "box")
            + (d.lo !== null && d.hi !== null ? tipRow(C.wash1b, `${fmtBy(v, d.lo)} to ${fmtBy(v, d.hi)}`, "95% interval", "box") : "");
        },
      },
      xAxis: horizontal ? val : cat,
      yAxis: horizontal ? cat : val,
      series: [
        {
          type: "custom", silent: true,
          renderItem: (_: unknown, api: { value: (i: number) => number; coord: (p: number[]) => number[] }) => {
            const i = api.value(0), lo = api.value(1), hi = api.value(2);
            if (Number.isNaN(lo) || Number.isNaN(hi)) return null;
            const a = horizontal ? api.coord([lo, i]) : api.coord([i, lo]);
            const b = horizontal ? api.coord([hi, i]) : api.coord([i, hi]);
            return { type: "line", shape: { x1: a[0], y1: a[1], x2: b[0], y2: b[1] }, style: { stroke: C.grey, lineWidth: 2, lineCap: "round" } };
          },
          data: items.map((d, i) => [i, d.lo ?? NaN, d.hi ?? NaN]),
          encode: horizontal ? { x: [1, 2], y: 0 } : { x: 0, y: [1, 2] },
        },
        {
          type: "scatter", symbolSize: 10,
          data: items.map((d, i) => ({ value: horizontal ? [d.value, i] : [i, d.value], itemStyle: { color: d.muted ? C.grey : C.s1 } })),
          itemStyle: { borderColor: "#fff", borderWidth: 2 },
          markLine: { silent: true, symbol: "none", lineStyle: { color: C.muted, type: [6, 4], width: 1.5 },
            label: { color: C.muted, fontSize: 11 }, precision: 6,
            data: lines.map((r) => ({ [horizontal ? "xAxis" : "yAxis"]: r.value, label: { formatter: r.label } })) },
        },
      ],
    };
  }, [items, v, zero, horizontal, refs]);
  return <EChart option={option} height={h} label={label} />;
}

export type FlowNode = { id: string; x: number; y: number; cases: number };
export type FlowEdge = { source: string; target: string; cases: number; median_hours: number };

/** A directly-follows graph on fixed positions: edge width by cases, the median time in the tooltip. */
export function FlowGraph({ nodes, edges, height = 420, label }: {
  nodes: FlowNode[]; edges: FlowEdge[]; height?: number; label: string;
}) {
  const option = useMemo(() => {
    const maxCases = Math.max(...edges.map((e) => e.cases), 1);
    return {
      ...baseOption(),
      tooltip: {
        ...(baseOption().tooltip as object), trigger: "item",
        formatter: (p: { dataType: string; data: FlowEdge & { name?: string; cases?: number } }) => {
          if (p.dataType === "edge") {
            const e = p.data;
            return tipTitle(`${e.source} → ${e.target}`) + tipRow(C.s1, fmtBy("int", e.cases), "cases", "box")
              + tipRow(C.s1, fmtBy("h1", e.median_hours), "median time", "box");
          }
          return tipTitle(p.data.name ?? "") + tipRow(C.s1, fmtBy("int", p.data.cases ?? 0), "cases", "box");
        },
      },
      series: [{
        type: "graph", layout: "none", roam: false, top: 30, bottom: 30, left: 60, right: 60,
        edgeSymbol: ["none", "arrow"], edgeSymbolSize: 6,
        data: nodes.map((n) => ({ name: n.id, x: n.x, y: n.y, cases: n.cases, symbol: "roundRect", symbolSize: [14, 14],
          itemStyle: { color: C.s1, borderColor: "#fff", borderWidth: 2 },
          label: { show: true, position: n.y % 2 === 0 ? "top" : "bottom", color: C.body, fontSize: 11, formatter: n.id } })),
        links: edges.map((e) => ({ ...e, lineStyle: { width: 0.6 + 5 * Math.sqrt(e.cases / maxCases), color: C.grey,
          opacity: 0.35 + 0.5 * (e.cases / maxCases), curveness: e.source > e.target ? 0.25 : 0.12 } })),
        emphasis: { focus: "adjacency", lineStyle: { color: C.s1, opacity: 0.9 } },
      }],
    };
  }, [nodes, edges]);
  return <EChart option={option} height={height} label={label} minWidth={860} />;
}
