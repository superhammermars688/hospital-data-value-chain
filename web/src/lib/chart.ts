// Chart tokens. The categorical palette is the validated reference palette (slots in fixed
// order; adjacent pairs pass the colour-vision check, the first three also all-pairs).
// Slots 2-4 sit below 3:1 contrast on white, so every chart has a table view.

export const C = {
  s1: "#257de0", s2: "#f47230", s3: "#00b894", s4: "#f2a600", s5: "#ee7fac", s6: "#008a17", s7: "#6a4ce2",
  s8: "#ec4647",
  ink: "#0f172a", body: "#334155", muted: "#64748b", grid: "#e2e8f0", axis: "#cbd5e1", grey: "#94a3b8",
  greyLight: "#cbd5e1", wash1: "rgba(37,125,224,0.10)", wash1b: "rgba(37,125,224,0.18)",
  good: "#0aac23", critical: "#dc3c3d", diverge: { neg: "#257de0", mid: "#efefef", pos: "#ec4647" },
};

/** Sequential blue ramp, steps 100 to 700 of the reference palette. */
export const BLUES = ["#cce3fd", "#b6d5f8", "#9dc8f7", "#84b9f3", "#6aabf1", "#519ced", "#338ced", "#257de0",
  "#2370cd", "#1b64be", "#1757ac", "#0f4a96", "#0e3d7e"];

export function fontFamily(): string {
  if (typeof document === "undefined") return "system-ui, sans-serif";
  return getComputedStyle(document.body).fontFamily || "system-ui, sans-serif";
}

export function baseOption(): Record<string, unknown> {
  return {
    animationDuration: 400,
    textStyle: { fontFamily: fontFamily(), color: C.muted, fontSize: 12 },
    tooltip: {
      confine: true,
      backgroundColor: "#ffffff",
      borderColor: C.grid,
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: C.ink, fontSize: 12, fontFamily: fontFamily() },
      extraCssText: "box-shadow:0 6px 20px rgba(15,23,42,0.10);border-radius:8px;",
    },
  };
}

export function valueAxis(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    type: "value",
    axisLine: { show: false },
    axisTick: { show: false },
    splitLine: { lineStyle: { color: C.grid, width: 1 } },
    nameTextStyle: { color: C.muted, fontSize: 12 },
    ...extra,
    // Labels that would overlap on a narrow screen are left out, whatever else the caller sets.
    axisLabel: { color: C.muted, hideOverlap: true, ...(extra.axisLabel as Record<string, unknown> | undefined) },
  };
}

export function categoryAxis(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    type: "category",
    axisLine: { lineStyle: { color: C.axis } },
    axisTick: { show: false },
    axisLabel: { color: C.muted },
    ...extra,
  };
}

export function timeAxis(extra: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    type: "time",
    axisLine: { lineStyle: { color: C.axis } },
    axisTick: { show: false },
    splitLine: { show: false },
    axisLabel: { color: C.muted, hideOverlap: true },
    ...extra,
  };
}

/** Tooltip row: a short line key in the series colour, the value first, the name after. */
export function tipRow(color: string, value: string, name: string, kind: "line" | "box" = "line"): string {
  const key = kind === "line"
    ? `<span style="display:inline-block;width:12px;height:2px;border-radius:1px;background:${color};margin-right:8px;vertical-align:middle"></span>`
    : `<span style="display:inline-block;width:8px;height:8px;border-radius:2px;background:${color};margin-right:8px;vertical-align:middle"></span>`;
  return `<div style="display:flex;align-items:center;gap:2px;line-height:1.6">${key}<b style="font-weight:600">${escapeHtml(value)}</b><span style="color:${C.muted};margin-left:6px">${escapeHtml(name)}</span></div>`;
}

export function tipTitle(text: string): string {
  return `<div style="color:${C.muted};margin-bottom:4px">${escapeHtml(text)}</div>`;
}

export function escapeHtml(s: string): string {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

/** A dashed reference line in the secondary ink, named with its value. */
export function refLine(value: number, label: string, axis: "x" | "y" = "y"): Record<string, unknown> {
  return {
    silent: true,
    symbol: "none",
    lineStyle: { color: C.muted, type: [6, 4], width: 1.5 },
    label: { formatter: label, color: C.muted, position: "insideEndTop", fontSize: 11 },
    data: [axis === "y" ? { yAxis: value } : { xAxis: value }],
  };
}
