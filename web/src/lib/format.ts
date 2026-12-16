// Number and date formatting, shared by server pages and client charts.
// British English conventions; a true minus sign for negative values.

const cache = new Map<string, Intl.NumberFormat>();
function nf(digits: number, compact = false): Intl.NumberFormat {
  const key = `${digits}|${compact}`;
  let f = cache.get(key);
  if (!f) {
    f = new Intl.NumberFormat("en-GB", compact
      ? { notation: "compact", maximumFractionDigits: digits, minimumFractionDigits: digits }
      : { maximumFractionDigits: digits, minimumFractionDigits: digits });
    cache.set(key, f);
  }
  return f;
}

const MINUS = "−";
// A sign only where the shown digits are not all zero: −0.002 shown with one decimal is "0.0", not "−0.0".
const isZero = (digits: string) => !/[1-9]/.test(digits);
const sign = (x: number, s: string) => (x < 0 && !isZero(s) ? MINUS + s : s);
const plus = (x: number, s: string) => (isZero(s) ? s : x > 0 ? "+" + s : x < 0 ? MINUS + s : s);

export const fmt = {
  int: (x: number) => sign(x, nf(0).format(Math.abs(x))),
  num: (x: number, d = 1) => sign(x, nf(d).format(Math.abs(x))),
  signed: (x: number, d = 1) => plus(x, nf(d).format(Math.abs(x))),
  pct: (x: number, d = 1) => sign(x, `${nf(d).format(Math.abs(100 * x))}%`),
  signedPct: (x: number, d = 1) => plus(x, `${nf(d).format(Math.abs(100 * x))}%`),
  pp: (x: number, d = 1) => plus(x, `${nf(d).format(Math.abs(100 * x))} pp`),
  eur: (x: number, d = 0) => sign(x, `€${nf(d).format(Math.abs(x))}`),
  signedEur: (x: number, d = 0) => plus(x, `€${nf(d).format(Math.abs(x))}`),
  eurM: (x: number, d = 1) => sign(x, `€${nf(d).format(Math.abs(x) / 1e6)}M`),
  eurK: (x: number, d = 0) => sign(x, `€${nf(d).format(Math.abs(x) / 1e3)}k`),
  compact: (x: number, d = 1) => sign(x, nf(d, true).format(Math.abs(x))),
  hours: (x: number, d = 1) => `${nf(d).format(x)} h`,
  days: (x: number, d = 1) => `${nf(d).format(x)} days`,
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2025-03-04" or "2025-03-04T10:15:00" -> "4 Mar 2025" */
export function date(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${d} ${MONTHS[m - 1]} ${y}`;
}

/** "2025-03-01" -> "Mar 2025" */
export function month(iso: string): string {
  const [y, m] = iso.slice(0, 7).split("-").map(Number);
  return `${MONTHS[m - 1]} ${y}`;
}

/** 1,459,907 -> "1.46 million", 9,275,560,503 -> "9.28 billion"; below a million the full number. */
export function million(x: number, d = 2): string {
  if (Math.abs(x) >= 1e9) return `${nf(d).format(x / 1e9)} billion`;
  return Math.abs(x) >= 1e6 ? `${nf(d).format(x / 1e6)} million` : nf(0).format(x);
}

/** "hospital's" -> "hospital’s": the typographic apostrophe, for text that comes from the documents. */
export function curly(s: string): string {
  return s.replace(/(\w)'(?=\w)/g, "$1’").replace(/s'(?=[\s,.;:)]|$)/g, "s’");
}

const WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
  "thirteen", "fourteen", "fifteen"];

/** 13 -> "thirteen", as a number in a sentence; above fifteen the figure itself. */
export function words(n: number, capital = false): string {
  const w = WORDS[n] ?? fmt.int(n);
  return capital ? w[0].toUpperCase() + w.slice(1) : w;
}

export type FmtKey =
  | "int" | "num1" | "num2" | "num3" | "pct0" | "pct1" | "signedPct1" | "pp1" | "eur" | "eur2" | "eurK" | "eurM"
  | "signedEur" | "h1" | "d1" | "min0" | "s2";

/** Formatters by name, so that server pages can tell client charts how to format values. */
export function fmtBy(key: FmtKey, x: number | null | undefined): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "–";
  switch (key) {
    case "int": return fmt.int(x);
    case "num1": return fmt.num(x, 1);
    case "num2": return fmt.num(x, 2);
    case "num3": return fmt.num(x, 3);
    case "pct0": return fmt.pct(x, 0);
    case "pct1": return fmt.pct(x, 1);
    case "signedPct1": return fmt.signedPct(x, 1);
    case "pp1": return fmt.pp(x, 1);
    case "eur": return fmt.eur(x);
    case "eur2": return fmt.eur(x, 2);
    case "eurK": return fmt.eurK(x, 0);
    case "eurM": return fmt.eurM(x, 1);
    case "signedEur": return fmt.signedEur(x);
    case "h1": return fmt.hours(x, 1);
    case "d1": return fmt.days(x, 1);
    case "min0": return `${fmt.int(x)} min`;
    case "s2": return `${fmt.num(x, 2)} s`;
  }
}
