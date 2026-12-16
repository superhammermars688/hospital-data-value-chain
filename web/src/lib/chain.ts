// The chain as the site tells it: five steps, each with the question its page answers, what
// happens there in one sentence, its methods with the place they come from, and the lesson from
// practice behind it. The home page sets them side by side; a step page opens with the same
// points at more length. How each step was checked against the truth (success criteria S2 to S6)
// is on the methods page.

import methods from "@data/methods.json";
import site from "@data/site.json";
import { curly, words } from "./format";

const L = site.layers;

/** Where a method comes from: the MSc at Leiden, or published work. */
export type Source = { label: string; leiden: boolean };

/** Courses of the MSc at Leiden, each by the start of its name. The list is the table in
 *  docs/project.md: a course that is not in it stops the build. */
export function leiden(courses: string[], label = courses.join(", ")): Source {
  for (const c of courses) {
    if (!methods.courses.some((x) => x.course.startsWith(c))) throw new Error(`${c} is not in the course table of docs/project.md`);
  }
  return { label: curly(label), leiden: true };
}

export function published(label: string): Source {
  return { label, leiden: false };
}

export type Step = {
  n: number;
  name: string;
  href: string;
  layers: string;
  question: string;
  /** What happens in this step, in one sentence without figures. */
  plain: string;
  /** The methods that matter most here, named in plain words. */
  methods: { name: string; source: Source }[];
  /** What working in hospitals teaches about this step. */
  practice: string;
  criterion: string;
};

/** "Thirteen hospital systems": the number of source systems as a word, for the start of a sentence. */
export const SYSTEMS = words(L.L2.systems, true);

export const STEPS: Step[] = [
  {
    n: 1, name: "Patients and systems", href: "/journey/", layers: "L1–L2",
    question: "What happened, and what did the systems record?",
    plain: `Patients arrive, are treated and go home. ${SYSTEMS} hospital systems record it.`,
    methods: [{ name: "A year simulated, event by event", source: published("Published research") }],
    practice: "Records contain errors, so these do too.",
    criterion: "S2",
  },
  {
    n: 2, name: "Integration", href: "/integration/", layers: "L3",
    question: "How do the systems talk to each other?",
    plain: "The systems send each other standard messages, so that data need not be typed twice.",
    methods: [{ name: "One post office for all messages", source: published("Open standards HL7 and FHIR") }],
    practice: "Agree on the data standard first, then connect the systems.",
    criterion: "S3",
  },
  {
    n: 3, name: "Data platform", href: "/platform/", layers: "L4",
    question: "Can the data be trusted?",
    plain: "All records meet in one place, where errors are found and marked.",
    methods: [
      { name: "A fingerprint for every record", source: leiden(["Advances in Data Mining"]) },
      { name: "Rules about time", source: leiden(["Master's thesis"]) },
    ],
    practice: "Define every figure once, before departments are compared.",
    criterion: "S4",
  },
  {
    n: 4, name: "DRG cost", href: "/cost/", layers: "L5",
    question: "What does treatment cost, and why?",
    plain: "Every euro spent is traced to the patients it was spent on, by disease group (DRG).",
    methods: [{ name: "Full costing, to the cent", source: published("Costing handbook of German hospitals (InEK)") }],
    practice: "Follow the cost in three levels: department, activity, disease.",
    criterion: "S5",
  },
  {
    n: 5, name: "Decisions", href: "/decisions/", layers: "L6",
    question: "What should management do?",
    plain: "Managers look ahead, test a change and check that it worked.",
    methods: [
      { name: "What would have happened anyway", source: leiden(["Causal Inference"]) },
      {
        name: "A search for the best plan",
        source: leiden(["Evolutionary Algorithms", "Multicriteria Optimization", "Data-driven Optimisation"], "Evolutionary Algorithms, Multicriteria and Data\u2011driven Optimisation"),
      },
    ],
    practice: "Choose what helps patients, and show what it asks of the staff.",
    criterion: "S6",
  },
];

export function step(n: number): Step {
  return STEPS[n - 1];
}
