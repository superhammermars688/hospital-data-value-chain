// The answers to the eight management questions (decisions.json, written by `hdvc export-web`).
// Each answer is written once: the home page, the overview and the page of the question read it here.

import data from "@data/decisions.json";
import { elapsed } from "./cohort";
import { fmt, words } from "./format";

const { d1, d2, d3, d4, d5, d6, d7, d8 } = data;

// ---------------------------------------------------------------- D3 forecast

export type ForecastDay = { series: string; fold: number; date: string; actual: number; sarimax: number; sarimax_lo95: number; sarimax_hi95: number };
const backtest = (d3.backtest as unknown as ForecastDay[]).filter((r) => r.series === "ed_visits");

/** Emergency visits by day under the latest of the test forecasts. */
export const LAST_FORECAST = backtest.filter((r) => r.fold === d3.origins.length);
// The axis of the picture marks every seventh day of the month; the text under it calls these dates Mondays.
if (LAST_FORECAST.some((r) => Number(r.date.slice(8, 10)) % 7 === 1 && new Date(`${r.date.slice(0, 10)}T12:00:00Z`).getUTCDay() !== 1)) throw new Error("the dates marked under the forecast are no longer Mondays");
export const FORECAST = {
  origin: d3.origins[d3.origins.length - 1], tests: d3.origins.length,
  error: (d3.summary as { series: string; model: string; mae: number }[]).find((r) => r.series === "ed_visits" && r.model === "SARIMAX")!.mae,
  perDay: backtest.reduce((a, r) => a + r.actual, 0) / backtest.length,
  inRange: backtest.filter((r) => r.sarimax_lo95 <= r.actual && r.actual <= r.sarimax_hi95).length / backtest.length,
};

// ---------------------------------------------------------------- D5 and D8 waiting for surgery

type Scenario = { scenario: string; measure: string; mean: number; difference: number; ci_low: number; ci_high: number };

/** A measure under a scenario: the whole year simulated again, three runs. */
function scenario(key: string, measure: string): Scenario {
  const r = (d8.summary as Scenario[]).find((x) => x.scenario === key && x.measure === measure);
  if (!r) throw new Error(`no ${measure} of scenario ${key} in decisions.json`);
  return r;
}
/** The mean wait for surgery under a scenario, in days. */
export const surgeryWait = (key: string) => scenario(key, "theatre_specialty_wait_mean_d");
export const WAIT_OPTIONS = [
  { key: "baseline", label: "As it is today" },
  { key: "booking_fill_95", label: "Today’s sessions, booked fuller" },
  { key: "theatre_plus_room", label: "One more theatre room" },
  { key: "theatre_minus_room", label: "One theatre room fewer" },
].map((o) => ({ ...surgeryWait(o.key), ...o }));
/** Days of waiting saved by booking today's sessions fuller, without a session more. */
export const FULLER_SAVES = -surgeryWait("booking_fill_95").difference;
/** Overtime of all theatres together in hours a week, today and with the fuller booking. */
export const OVERTIME = { today: scenario("baseline", "theatre_overtime_h_week").mean, fuller: scenario("booking_fill_95", "theatre_overtime_h_week") };
// "Hardly changes" stands on the website only while the simulation finds no clear difference.
if (!(OVERTIME.fuller.ci_low < 0 && OVERTIME.fuller.ci_high > 0)) throw new Error("the overtime of the fuller booking differs clearly: rewrite the answer to D8");

type Front = { sessions: number; booking_fill: number; wait: number; cost: number };
const front = d5.shortest_wait_by_sessions as Front[];
/** The quick queueing model: the shortest mean wait for a number of weekly sessions. */
export const waitBySessions = (sessions: number) => front.find((r) => r.sessions === sessions)!;
const oneMore = waitBySessions(d5.current.sessions).wait - waitBySessions(d5.current.sessions + 1).wait;

// Where the theatres are not overloaded, how far the quick model is from the simulation, in days.
export const MODEL_GAP = Math.max(...(d8.d5_check as { d5_predicted_wait_d: number | null; simulated_wait_d: number }[])
  .filter((r) => r.d5_predicted_wait_d !== null).map((r) => Math.abs(r.d5_predicted_wait_d! - r.simulated_wait_d)));

// ---------------------------------------------------------------- the answers

const kpi = (key: string) => (d1.indicators as { indicator: string; value: number }[]).find((r) => r.indicator === key)!.value;
const b = d2.budget;

const tens = (x: number) => fmt.int(Math.round(x / 10) * 10);
/** A share as a count out of 100, for a sentence: 0.045 -> "4.5". */
const outOf100 = (x: number) => fmt.num(100 * x, 1);

/** The months with 90% of the beds or more in use: "90% in January and 92% in February". */
const shortMonths = d1.beds.short_months.map((m) => `${fmt.pct(m.share, 0)} in ${m.month}`).join(" and ");
if (!shortMonths) throw new Error(`no month reaches ${fmt.pct(d1.beds.short, 0)} any more: rewrite the answer to D1`);

/** A figure and the rest of the sentence that it starts; `also` answers the question a reader asks next. */
export type Answer = { value: string; text: string; also?: { label: string; text: string } };

export const ANSWERS: Record<string, Answer> = {
  d1: {
    value: fmt.pct(kpi("bed_occupancy"), 0),
    text: `of the beds were in use on average, but ${shortMonths}. ${d1.beds.fullest} had ${fmt.pct(d1.beds.tight, 0)} or more in ${words(d1.beds.tight_months)} months.`,
    also: { label: "Why it matters.", text: `From about ${fmt.pct(d1.beds.tight, 0)} on, a hospital risks having no free bed for the next emergency patient.` },
  },
  d2: {
    value: fmt.signedPct(b.total / b.budget, 2),
    text: `over the budget of ${fmt.eurM(b.budget)}. Most of the ${fmt.eur(b.total)} comes from giving more care than planned.`,
  },
  d3: {
    value: `${fmt.int(FORECAST.error)} patients`,
    text: `is how far the forecast misses on an average day with ${fmt.int(FORECAST.perDay)} emergency visits. It looks four weeks ahead, early enough to plan the staff.`,
    also: { label: "And on a busy day?", text: `The forecast also gives a range. On ${fmt.pct(FORECAST.inRange, 0)} of the days tested, the visits stayed inside it.` },
  },
  d4: {
    value: fmt.signedPct(d4.objective_optimised / d4.objective_current - 1, 1),
    text: "is all that the best weekly schedule takes off the peak loads. Emergencies fill the medical wards, and no theatre schedule moves those.",
  },
  d5: {
    value: `${fmt.num(oneMore, 1)} days`,
    text: `less waiting is all that one more theatre session a week buys, for ${fmt.eur(d5.session_cost)}, once today’s sessions are well filled.`,
  },
  d6: {
    value: fmt.signedPct(d6.plain.relative_effect, 0),
    text: `missed appointments in the four clinics that send a reminder: ${outOf100(d6.plain.missed_share)} in 100 instead of ${outOf100(d6.plain.missed_share_without)}. In half a year about ${tens(d6.plain.kept)} more visits took place.`,
    also: { label: "And privacy?", text: "The message gives only the time and the place, and goes only to patients who agreed to it." },
  },
  d7: {
    value: fmt.pct(d7.hip_fracture.within_target, 0),
    text: `of operated hip fractures reach the theatre within ${fmt.int(d7.hip_fracture.target_hours)} hours. The slowest steps are paperwork: coding a signed letter takes a median of ${elapsed(d7.bottlenecks[0].median_hours)}.`,
  },
  d8: {
    value: `${fmt.num(FULLER_SAVES, 1)} days`,
    text: `less waiting for surgery if today’s theatre sessions are booked fuller. A whole extra theatre room would save only a little more, ${fmt.num(-surgeryWait("theatre_plus_room").difference, 1)} days.`,
    also: { label: "And the staff?", text: `Overtime hardly changes: ${fmt.num(OVERTIME.fuller.mean, 1)} hours a week over all theatres instead of ${fmt.num(OVERTIME.today, 1)}, no clear difference.` },
  },
};
