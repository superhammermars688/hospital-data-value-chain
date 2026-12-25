// Site-wide constants. Every number shown on the site comes from the JSON files in
// web/data/, written by `hdvc export-web`; nothing here is a result.

export const SITE = {
  title: "Hospital Data Value Chain",
  tagline: "A synthetic European hospital, from the patient’s arrival to the board report",
  author: "Leo Zhu",
  authorUrl: "https://www.leojune688.dev",
  url: "https://www.leojune688.dev/hospital",
  repo: "https://github.com/superhammermars688/hospital-data-value-chain",
  licenceCode: "MIT",
  licenceContent: "CC BY 4.0",
};

// The label of the header button and of the home-page section it opens: what the data is, and where the method comes from.
export const BASIS = { label: "Synthetic data and Methodology", id: "data-and-methodology" } as const;

// The five steps of the chain first, then the dashboards, then the reference pages. Step pages are
// numbered in the navigation, so the order of the chain is visible on every page. The reference pages
// are not in the header: its button leads to them through the section BASIS on the home page.
/** The place of the dashboards in the header: after the five steps, without a number. */
export const DASHBOARDS_ITEM = 6;
export const NAV = [
  { href: "/journey/", label: "Patients", layer: "L1–L2", step: 1 },
  { href: "/integration/", label: "Integration", layer: "L3", step: 2 },
  { href: "/platform/", label: "Data platform", layer: "L4", step: 3 },
  { href: "/cost/", label: "DRG cost", layer: "L5", step: 4 },
  { href: "/decisions/", label: "Decisions", layer: "L6", step: 5 },
  { href: "/dashboards/", label: "Tableau", layer: "", step: 6 },
  { href: "/methods/", label: "Methods", layer: "", step: 0 },
  { href: "/privacy/", label: "Data and privacy", layer: "", step: 0 },
] as const;

/** Address of a file in public/. Next.js adds the base path to pages and scripts, not to plain images. */
export function asset(path: string): string {
  return `${process.env.NEXT_PUBLIC_BASE_PATH ?? ""}${path}`;
}

/**
 * Is the repository public? While it is private, no page links to it or sends a reader there: the methods
 * are then read on the methods page. Set it to true on the day the repository becomes public.
 */
export const CODE_PUBLIC: boolean = false;

export function repoFile(path: string): string {
  return `${SITE.repo}/blob/main/${path}`;
}
