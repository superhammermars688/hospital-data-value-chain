// The DRG cost analysis (cost.json, written by `hdvc export-web`): the same three views and the
// same data as the Tableau workbook in bi/dashboards/drg_cost_analysis/. A disease group is a
// DRG without its split by complications; no row covers fewer than 10 cases (D-059).

import data from "@data/cost.json";

export type Disease = {
  base_drg: string; disease: string; mdc_label: string; cost_rank: number; cases: number; mean_los_days: number;
  cost_full: number; cost_share: number; cumulative_share: number; mean_cost_full: number;
  cost_q1: number; cost_median: number; cost_q3: number;
};
export type Area = { base_drg: string; disease: string; area_order: number; area: string; mean_cost_full: number; share_of_case: number };
export type Level = {
  base_drg: string; disease: string; level_order: number; complications: string; cases: number;
  mean_los_days: number; mean_cost_full: number;
};

const all = data.disease as unknown as { groups: number; half_of_cost: number; rows: Disease[]; areas: Area[]; levels: Level[] };

/** Number of disease groups, and how many of them make up half of the full cost. */
export const GROUPS_ALL = all.groups;
export const GROUPS_HALF = all.half_of_cost;

/** The disease groups by total full cost, largest first. */
export const DISEASES: Disease[] = all.rows;

// A comparison of means needs enough cases in every level (the same rule as the workbook, export/tableau_cost.py).
const MIN_LEVEL_CASES = 30, LEVEL_DISEASES = 8;

export type CaseBar = { key: string; disease: string; mean: number; parts: { area: string; mean: number; share: number }[] };
export type LevelDots = { key: string; disease: string; levels: { level: string; mean: number; cases: number; days: number }[] };

/** What one case is made of, for the n largest disease groups. */
export function caseBars(n: number): CaseBar[] {
  return DISEASES.slice(0, n).map((d) => ({
    key: d.base_drg, disease: d.disease, mean: d.mean_cost_full,
    parts: all.areas.filter((a) => a.base_drg === d.base_drg).map((a) => ({ area: a.area, mean: a.mean_cost_full, share: a.share_of_case })),
  }));
}

/** The same with four parts only, for the overview: ward, theatre, intensive care and the rest. */
export function simpleCaseBars(n: number): CaseBar[] {
  const main: Record<string, string> = { Ward: "Ward", "Theatre and anaesthesia": "Theatre", "Intensive care": "Intensive care" };
  return caseBars(n).map((c) => {
    const parts = c.parts.filter((p) => main[p.area]).map((p) => ({ ...p, area: main[p.area] }));
    const rest = c.parts.filter((p) => !main[p.area]);
    return { ...c, parts: [...parts, { area: "Other", mean: rest.reduce((a, p) => a + p.mean, 0), share: rest.reduce((a, p) => a + p.share, 0) }] };
  });
}

/** Cost by level of complications, for the largest disease groups with all three levels. */
export function levelDots(n = LEVEL_DISEASES): LevelDots[] {
  return DISEASES.map((d) => ({ d, levels: all.levels.filter((l) => l.base_drg === d.base_drg) }))
    .filter(({ levels }) => levels.length === 3 && levels.every((l) => l.cases >= MIN_LEVEL_CASES))
    .slice(0, n)
    .map(({ d, levels }) => ({
      key: d.base_drg, disease: d.disease,
      levels: levels.map((l) => ({ level: l.complications, mean: l.mean_cost_full, cases: l.cases, days: l.mean_los_days })),
    }));
}

export function disease(key: string): Disease {
  const d = DISEASES.find((x) => x.base_drg === key);
  if (!d) throw new Error(`no disease group ${key} in cost.json`);
  return d;
}

/** Mean cost of one case in one area of the hospital. */
export function areaCost(key: string, area: string): number {
  return all.areas.find((a) => a.base_drg === key && a.area === area)?.mean_cost_full ?? 0;
}

/** Share of one area in the cost of a case, 0 to 1. */
export function areaShare(key: string, area: string): number {
  return all.areas.find((a) => a.base_drg === key && a.area === area)?.share_of_case ?? 0;
}

export function level(key: string, complications: "None" | "Some" | "Major"): Level {
  const l = all.levels.find((x) => x.base_drg === key && x.complications === complications);
  if (!l) throw new Error(`no level ${complications} of ${key} in cost.json`);
  return l;
}
