import { LineChart } from "@/components/charts/Charts";
import { Legend } from "@/components/ui";
import { C } from "@/lib/chart";
import { FORECAST, LAST_FORECAST, WAIT_OPTIONS } from "@/lib/decisions";
import { date, fmt } from "@/lib/format";
import data from "@data/decisions.json";

// The pictures of the three questions on the overview; the page of each question shows the same one,
// wider and a little higher.

/** Forecast and actual emergency visits, day by day, over the latest four weeks tested. */
export function ForecastPicture({ height = 280 }: { height?: number }) {
  const xy = (k: "actual" | "sarimax" | "sarimax_lo95" | "sarimax_hi95") => LAST_FORECAST.map((r) => [r.date, r[k]] as [string, number]);
  return (
    <>
      <Legend items={[
        { label: "Forecast", color: C.s1, kind: "line" }, { label: "Expected range", color: "rgba(37,125,224,0.22)", kind: "box" },
        { label: "What really came", color: C.ink, kind: "line" },
      ]} />
      <div className="mt-2">
        <LineChart y="int" height={height} xFormat="day" xSplit={3}
          series={[{ name: "Forecast", color: C.s1, data: xy("sarimax") }, { name: "What really came", color: C.ink, data: xy("actual"), width: 2.5 }]}
          bands={[{ name: "Expected range", color: "rgba(37,125,224,0.14)", lower: xy("sarimax_lo95"), upper: xy("sarimax_hi95") }]}
          label={`Line chart of emergency visits by day for four weeks from ${date(FORECAST.origin)}: the forecast with its expected range, and the visits that really came.`} />
      </div>
    </>
  );
}

/** Mean wait for surgery under four plans, as plain HTML bars; the recommended plan in full colour.
 *  `stacked`: from xl up, where the overview sets three cards side by side, the names stand above the bars. */
export function WaitPicture({ stacked = false }: { stacked?: boolean }) {
  const max = Math.max(...WAIT_OPTIONS.map((o) => o.mean));
  return (
    <ul className="space-y-5 pt-1 sm:space-y-4">
      {WAIT_OPTIONS.map((o) => {
        const pick = o.key === "booking_fill_95";
        return (
          <li key={o.key} className={`grid gap-x-4 gap-y-1.5 sm:grid-cols-[14rem_1fr] sm:items-center ${stacked ? "xl:grid-cols-1" : ""}`}
            title={o.key === "baseline" ? `${o.label}: ${fmt.num(o.mean, 1)} days` : `${o.label}: ${fmt.num(o.mean, 1)} days, ${fmt.signed(o.difference, 1)} against today (95% interval ${fmt.signed(o.ci_low, 1)} to ${fmt.signed(o.ci_high, 1)})`}>
            <span className={`text-sm leading-tight ${pick ? "font-semibold text-ink" : "text-body"}`}>{o.label}</span>
            <span className="relative mr-20 block h-7">
              <span className="absolute inset-y-0 left-0 rounded-r-[4px]" style={{ width: `${(100 * o.mean) / max}%`, background: pick ? C.s1 : C.greyLight }} />
              <span className={`absolute inset-y-0 flex items-center whitespace-nowrap pl-2.5 text-sm tnum ${pick ? "font-semibold" : "font-medium"} text-ink`} style={{ left: `${(100 * o.mean) / max}%` }}>
                {fmt.num(o.mean, 1)} days
              </span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** Share of the appointments that were missed, by month: the clinics with reminders against the others. */
export function RemindersPicture({ height = 280 }: { height?: number }) {
  const rows = data.d6.monthly as { group: string; period: string; missed_rate: number }[];
  const of = (group: string) => rows.filter((r) => r.group === group).map((r) => [r.period, r.missed_rate] as [string, number]);
  return (
    <>
      <Legend items={[{ label: "Four clinics with reminders", color: C.s1, kind: "line" }, { label: "Six other clinics", color: C.grey, kind: "line" }]} />
      <div className="mt-2">
        <LineChart y="pct1" height={height} showSymbols yMin={0} xFormat="mon" refsX={[{ value: data.d6.programme.start, label: "start" }]}
          series={[{ name: "Four clinics with reminders", color: C.s1, data: of("reminders"), width: 2.5 }, { name: "Six other clinics", color: C.grey, data: of("comparison") }]}
          label="Line chart of the share of outpatient appointments missed by month, in the four clinics that send reminders from July and in the six others; from July the four clinics stay below the others." />
      </div>
    </>
  );
}
