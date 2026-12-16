// The eight management questions of step 5 (layer L6). Each has its own page, /decisions/dN/, which
// opens with the method behind the answer in plain words. The technical account is folded on that
// page and written out in docs/methods/L6_decisions.md.

import data from "@data/decisions.json";
import { leiden, published, step, type Source } from "./chain";
import { MIN_CELL } from "./cohort";
import { fmt, words } from "./format";

export type QuestionMethod = {
  title: string;
  /** What the method is and how it is used here, without technical terms. */
  text: string;
  source: Source;
  /** More about where it comes from. */
  before?: string;
  /** The names a specialist looks for. */
  terms: string;
};
export type QuestionInfo = { key: string; n: number; question: string; method: QuestionMethod };

const { d3, d4, d5, d6, d7, d8 } = data;
// The two methods that step 5 names on the home page belong to D6 and D5.
const [afterwards, search] = step(5).methods;
const four = d6.programme.clinics.length, six = d6.comparison_clinics.length;

// These words hold only while the results do.
if (d4.solver.status !== "Optimal" || d4.solver.mip_gap !== 0) throw new Error("the weekly schedule is no longer proven to be the best: rewrite the method of D4");
if (d3.best_by_mase.ed_visits !== "SARIMAX") throw new Error("the simpler forecast no longer wins: rewrite the method of D3");

export const QUESTIONS: QuestionInfo[] = [
  {
    key: "d1", n: 1, question: "How are we doing?",
    method: {
      title: "One definition for every figure",
      text: `Two departments that count a stay differently cannot be compared. So every figure is defined once: what is counted, from which record, over which period. All reports read the same table. A figure that rests on fewer than ${MIN_CELL} cases is hidden, so that nobody can be recognised.`,
      source: published("Published rules on privacy in statistics"),
      before: "They say how small a group may be before its figures are hidden (Hundepool et al., 2012).",
      terms: "metric dictionary, statistical disclosure control",
    },
  },
  {
    key: "d2", n: 2, question: "Where are we off budget, and why?",
    method: {
      title: "A budget that moves with the work",
      text: "More patients cost more, and that alone is no reason to worry. So the budget is first worked out again for the care that was really given. What is left between this new budget and the accounts is spending: dearer goods, more hours or more material than planned. That is where a manager should look.",
      source: published("Published textbook"),
      before: "Horngren, Datar and Rajan (2015) describe the method, the flexible budget.",
      terms: "flexible budget, volume variance, spending variance",
    },
  },
  {
    key: "d3", n: 3, question: "How many emergency patients will come?",
    method: {
      title: "Learn the rhythm, then look ahead",
      text: `Emergency visits follow a rhythm: Mondays are the busiest days, and winter is busier than summer. The method learns this rhythm from the past and continues it for ${words(d3.horizon_days / 7)} weeks. It also says how far it may be off. It was tested on ${words(d3.origins.length)} periods that were already over, and each time it saw only the days before.`,
      source: published("Published textbook"),
      before: "Hyndman and Athanasopoulos (2021) explain the method. A neural network, as taught in the Leiden courses, was tested too, and the simpler method won.",
      terms: "SARIMAX, temporal convolutional network, rolling origins",
    },
  },
  {
    key: "d4", n: 4, question: "Would a better weekly theatre schedule help?",
    method: {
      title: "The best week, and the proof that it is the best",
      text: "The day of an operation decides how full a ward is at the weekend. So the computer looks for the week that keeps the busiest day of every ward as calm as possible. It does not try every plan. It rules out whole groups of plans that cannot be better, until no better one can be left: that is the proof.",
      source: leiden(["Data-driven Optimisation"]),
      before: "There the same method planned routes for vehicles and drones.",
      terms: "integer programming, master surgical schedule",
    },
  },
  {
    key: "d5", n: 5, question: "What does shorter waiting cost?",
    method: {
      title: search.name,
      text: `A plan says how many theatre sessions each specialty gets and how full they are booked. A formula for queues works out the wait, the overtime and the cost of a plan. The search starts with ${fmt.int(d5.population)} plans, keeps the better ones, mixes and changes them, and repeats this ${fmt.int(d5.generations)} times. What remains are ${fmt.int(d5.front_size)} plans that no other plan beats on all three.`,
      source: leiden(["Evolutionary Algorithms", "Multicriteria Optimization"]),
      before: "There a search of this kind designed a cargo ship.",
      terms: "NSGA-II, Pareto front, queueing approximation",
    },
  },
  {
    key: "d6", n: 6, question: "Did reminders help patients keep their appointments?",
    method: {
      title: afterwards.name,
      text: `${words(four, true)} of the ${words(four + six)} clinics send a reminder from July. Perhaps fewer appointments would have been missed there anyway. The ${words(six)} other clinics, which carried on as before, show that. Only what changed beyond them counts as the effect. An effect of ${fmt.num(-100 * d6.s6.true_effect, 1)} percentage points was hidden in the simulation, and the method found ${fmt.num(-100 * d6.s6.estimate, 1)}.`,
      source: afterwards.source,
      before: "The idea comes from the course, the calculation from published work (Angrist and Pischke, 2009).",
      terms: "difference-in-differences, synthetic control, wild cluster bootstrap",
    },
  },
  {
    key: "d7", n: 7, question: "How do patients really move through the hospital?",
    method: {
      title: "The path, read from the records",
      text: `Ask how patients move through a hospital, and people describe the plan. The records show what happened. The steps of ${fmt.int(d7.cases)} stays and day cases are put in order of time. Then the computer counts which step follows which, and how long it takes. The slow places show up by themselves.`,
      source: published("Published research"),
      before: "The method is called process mining (van der Aalst, 2016).",
      terms: "event log, directly-follows graph, conformance checking",
    },
  },
  {
    key: "d8", n: 8, question: "What would make patients wait less?",
    method: {
      title: "Try it on the model first",
      text: `Nobody tries out a new theatre plan on real patients just to see. So the year of the hospital is simulated again with one thing changed, ${words(d8.replications)} times for each plan. The same emergencies and referrals arrive each time. A difference then comes from the change, not from other patients.`,
      source: published("Published textbook"),
      before: "Law (2015) explains how to compare plans fairly in a simulation.",
      terms: "discrete-event simulation, common random numbers",
    },
  },
];

export function question(key: string): QuestionInfo | undefined {
  return QUESTIONS.find((q) => q.key === key);
}
