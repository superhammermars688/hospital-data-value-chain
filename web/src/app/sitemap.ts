import type { MetadataRoute } from "next";
import { NAV, SITE } from "@/lib/site";
import { QUESTIONS } from "@/lib/questions";

export const dynamic = "force-static";

/** Every page of the site: the home page, the steps and reference pages, and one page per question. */
export default function sitemap(): MetadataRoute.Sitemap {
  const paths = ["/", ...NAV.map((n) => n.href), ...QUESTIONS.map((q) => `/decisions/${q.key}/`)];
  return paths.map((p) => ({ url: SITE.url + p }));
}
