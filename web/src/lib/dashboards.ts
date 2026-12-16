// The two Tableau dashboards (bi/dashboards/): what each one answers, what it shows and where it
// opens. The home page, the page about the dashboards, the cost page and D1 read them here.

import data from "@data/decisions.json";
import { GROUPS_ALL, GROUPS_HALF, areaShare, disease, level } from "./cost";
import { FORECAST } from "./decisions";
import { fmt, words } from "./format";
import { asset } from "./site";

export type Dashboard = {
  key: "cost" | "beds";
  topic: string;
  question: string;
  /** The answer in one or two sentences. */
  answer: string;
  findings: string[];
  /** What a visitor can do in it; only what the workbook really does. */
  use: string[];
  /** The decision it supports. */
  decision: string;
  /** The published view on Tableau Public; showVizHome=no opens the dashboard alone, without the site around it. */
  view: string;
  /** A picture of the dashboard, 2100 x 1500 pixels, taken in Tableau. */
  picture: string;
  alt: string;
  workbook: string;
  more: { href: string; label: string };
};

const hip = disease("S0811"), joint = disease("S0812");
const severe = level("S0421", "Major").mean_cost_full / level("S0421", "None").mean_cost_full - 1;
const beds = data.d1.beds;
const inUse = (data.d1.indicators as { indicator: string; value: number }[]).find((i) => i.indicator === "bed_occupancy")!.value;
const short = beds.short_months.map((m) => `${fmt.pct(m.share, 0)} in ${m.month}`).join(" and ");

export const DASHBOARDS: Dashboard[] = [
  {
    key: "cost", topic: "Cost",
    question: "What does treatment cost, and why?",
    answer: `${GROUPS_HALF} of ${GROUPS_ALL} disease groups make up half of the cost of stays and day cases.`,
    findings: [
      `Surgery after a hip fracture costs ${fmt.eur(hip.mean_cost_full)} a case, ${fmt.num(hip.mean_cost_full / joint.mean_cost_full, 1)} times as much as a planned hip replacement. The ward is ${fmt.pct(areaShare(hip.base_drg, "Ward"), 0)} of it.`,
      `With major complications a pneumonia costs ${fmt.pct(severe, 0)} more than without.`,
    ],
    use: [
      "Point at a disease: it is marked in all three charts.",
      "Point at a bar or a dot to read the figures behind it.",
    ],
    decision: "Which diseases to look at first, and where in their treatment.",
    view: "https://public.tableau.com/views/DRGcostanalysis/DRGcostanalysis?:showVizHome=no",
    picture: asset("/tableau/drg-cost-analysis.webp"),
    alt: `Tableau dashboard "DRG cost analysis: what treatment costs, and why" with three charts: the full cost of the ${GROUPS_HALF} largest disease groups, the mean cost of one case by area of the hospital, and the mean cost of one case by level of complications.`,
    workbook: "bi/dashboards/drg_cost_analysis/drg_cost_analysis.twbx",
    more: { href: "/cost/", label: "How the cost is worked out" },
  },
  {
    key: "beds", topic: "Beds",
    question: "When and where do the beds run short?",
    answer: `On an average night ${fmt.pct(inUse, 0)} of the beds are in use. The average hides the winter: ${short}.`,
    findings: [
      `${beds.fullest} is the fullest department: ${fmt.pct(beds.tight, 0)} or more in ${words(beds.tight_months)} months of the year.`,
      `For the emergency patients of the next four weeks it gives a range for each day. In ${words(FORECAST.tests)} tests ${fmt.pct(FORECAST.inRange, 0)} of the days fell inside it.`,
    ],
    use: [
      "Click a department: the months and the key figures change to this department. Click it again for the whole hospital.",
      "Point at a key figure to read how it is defined.",
    ],
    decision: "Which months and departments to plan for first, and how many emergency patients to staff for.",
    view: "https://public.tableau.com/views/Operationsoverview_17974395499810/Operationsoverview?:showVizHome=no",
    picture: asset("/tableau/operations-overview.webp"),
    alt: `Tableau dashboard "Operations overview: when and where the beds run short". Five key figures; the share of beds in use by month, with ${beds.short_months.map((m) => m.month).join(" and ")} at 90% or more; the same share by department and month, with ${beds.fullest.toLowerCase()} at 85% or more in ${words(beds.tight_months)} months; and the emergency patients expected on each of 28 days.`,
    workbook: "bi/dashboards/operations_overview/operations_overview.twbx",
    more: { href: "/decisions/d1/", label: "How the hospital is doing" },
  },
];

export function dashboard(key: Dashboard["key"]): Dashboard {
  return DASHBOARDS.find((d) => d.key === key)!;
}
