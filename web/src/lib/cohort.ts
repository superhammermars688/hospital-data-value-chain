// Disease groups (cohorts.json, written by `hdvc export-web`). The site shows groups, never
// single patients: every count in the file covers at least `min_cell` cases (D-059).

import cohorts from "@data/cohorts.json";
import { C } from "./chart";

export type Group = {
  key: string;
  title: string;
  definition: string;
  min_cell: number;
  cases: number;
  age_bands: { band: string; cases: number; share: number }[];
  los_days: { q1: number; median: number; q3: number };
  operated: { cases: number; share: number; or_minutes_median: number | null };
  /** Null when fewer than `min_cell` stays have it. */
  icu_share: number | null;
  implant_share: number | null;
  lab_tests_mean: number;
  imaging_mean: number;
  linked_to_ed: { cases: number; share: number };
  messages: {
    per_case_mean: number; per_case_median: number; systems_median: number; fhir_claims: number;
    by_type: { type: string; label: string; per_case: number }[];
    by_system: { system: string; cases: number; share: number; per_case: number }[];
  };
  /** The steps of the D7 event log the group went through, in the order of their median time. */
  pathway: {
    cases: number;
    steps: { activity: string; cases: number; share: number; median_hours: number }[];
    rare_steps: number;
  };
  cost: {
    cases: number; scope: string; mean_full: number; mean_inek: number;
    quantiles: { p10: number; q1: number; median: number; q3: number; p90: number };
    by_centre: { group: string; mean: number }[];
    by_drg: { drg: string; label: string; cases: number; mean_full: number; categories?: number }[];
  };
};

export const MIN_CELL: number = cohorts.min_cell;

export const GROUPS = cohorts.groups as unknown as Group[];

/** One colour per department group, the same in every disease group. Checked with the palette validator
 *  in the order each group lists them (cohorts.py CENTRES): adjacent colours stay apart for colour-blind readers. */
export const CENTRE_COLOR: Record<string, string> = {
  "Normal ward": C.s1, "Intensive care": C.s2, "Theatre and anaesthesia": C.s3, "Delivery suite": C.s5,
  "Cardiac diagnostics and cath lab": C.s7, "Other diagnostics and therapy": C.s6, "Emergency department": C.s4,
  Other: C.grey,
};

export function group(key: string): Group {
  const g = GROUPS.find((x) => x.key === key);
  if (!g) throw new Error(`no disease group ${key} in cohorts.json`);
  return g;
}

/** An age band for display: "0-39" reads "Under 40". */
export function bandLabel(band: string): string {
  const m = band.match(/^0-(\d+)$/);
  return m ? `Under ${Number(m[1]) + 1}` : band.replace("-", "–");
}

/** Hours since the start of a case, as a reader says them: minutes, hours, then days. */
export function elapsed(h: number): string {
  if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
  if (h < 48) return `${h < 10 ? h.toFixed(1) : Math.round(h)} h`;
  const d = h / 24;
  return `${d < 10 ? d.toFixed(1) : Math.round(d)} days`;
}
