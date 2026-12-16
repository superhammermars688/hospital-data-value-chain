// The steps of the event log (process mining, question D7), as the patients page shows them: the
// step in plain words, its phase, the systems that record it (layer L2) and the HL7 or FHIR
// message it causes (layer L3). Shared by the server page and the pathway component (a client
// module cannot export plain data to a server page).

import type { Group } from "./cohort";

export type StepInfo = { plain: string; phase: "Emergency department" | "In hospital" | "After discharge"; systems: string[]; messages?: string[] };

const ED = "Emergency department", IN = "In hospital", AFTER = "After discharge";

export const STEP: Record<string, StepInfo> = {
  "ED arrival": { plain: "Arrives in the emergency department", phase: ED, systems: ["pas"], messages: ["ADT^A04"] },
  Triage: { plain: "Urgency assessed", phase: ED, systems: ["epr"] },
  Admission: { plain: "Admitted", phase: IN, systems: ["pas"], messages: ["ADT^A01"] },
  Ward: { plain: "On the ward", phase: IN, systems: ["pas", "nursing"] },
  ICU: { plain: "In intensive care", phase: IN, systems: ["pas", "nursing"] },
  "Delivery suite": { plain: "In the delivery suite", phase: IN, systems: ["pas"] },
  "Day care": { plain: "In the day care unit", phase: IN, systems: ["pas"] },
  Theatre: { plain: "Operation", phase: IN, systems: ["theatre", "materials"], messages: ["DFT^P03"] },
  "Cath lab": { plain: "Heart catheter", phase: IN, systems: ["theatre", "materials"], messages: ["DFT^P03"] },
  Endoscopy: { plain: "Endoscopy", phase: IN, systems: ["theatre"], messages: ["DFT^P03"] },
  Imaging: { plain: "First imaging", phase: IN, systems: ["cpoe", "ris"], messages: ["OMG^O19", "ORU^R01", "DFT^P03"] },
  Discharge: { plain: "Discharged", phase: IN, systems: ["pas"], messages: ["ADT^A03"] },
  "Letter signed": { plain: "Discharge letter signed", phase: AFTER, systems: ["epr"], messages: ["MDM^T02"] },
  Coded: { plain: "Diagnoses coded", phase: AFTER, systems: ["coding"] },
  "Claim submitted": { plain: "Claim sent to the insurer", phase: AFTER, systems: ["coding"], messages: ["FHIR Claim"] },
  "Claim paid": { plain: "Claim paid", phase: AFTER, systems: ["coding", "insurer"] },
  "Claim refused": { plain: "Claim refused", phase: AFTER, systems: ["coding", "insurer"] },
};

/** Median hours from the first event of a case to a step of its group. */
export function hoursTo(g: Group, activity: string): number {
  const s = g.pathway.steps.find((x) => x.activity === activity);
  if (!s) throw new Error(`${g.title} has no step ${activity}`);
  return s.median_hours;
}
