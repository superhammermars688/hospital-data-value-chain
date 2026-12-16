import type { FmtKey } from "./format";

// The scenario measures of D8 shown on the site, with their display format. Shared by the
// server page and the client explorer (a client module cannot export plain data to a server page).
export const MEASURES: { key: string; label: string; f: FmtKey; scale?: number }[] = [
  { key: "theatre_specialty_wait_mean_d", label: "Wait, surgical specialties, mean (days)", f: "num1" },
  { key: "elective_wait_p90_d", label: "Wait for planned care, 90th percentile (days)", f: "num1" },
  { key: "elective_operations", label: "Planned operations in the main theatres", f: "int" },
  { key: "theatre_overtime_h_week", label: "Theatre overtime (hours a week)", f: "num1" },
  { key: "occupancy", label: "Bed occupancy at midnight", f: "pp1" },
  { key: "unit_days_95", label: "Unit-days at 95% of beds or more", f: "pp1" },
  { key: "ed_admitted_within_4h", label: "Admitted emergency patients within 4 hours", f: "pp1" },
  { key: "ed_bed_wait_over_1h", label: "Admitted emergency patients waiting over 1 hour for a bed", f: "pp1" },
];
