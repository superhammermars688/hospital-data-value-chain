import type { Metadata, Viewport } from "next";
import { Inter, Source_Serif_4 } from "next/font/google";
import "./globals.css";
import OpenOnHash from "@/components/OpenOnHash";
import { SiteFooter, SiteHeader } from "@/components/Site";
import { asset, SITE } from "@/lib/site";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
// Headlines and key figures. Both fonts are downloaded at build time and served with the pages.
const serif = Source_Serif_4({ subsets: ["latin"], weight: ["600"], variable: "--font-serif", display: "swap" });

const noindex = "noindex, nofollow";

export const metadata: Metadata = {
  metadataBase: new URL(SITE.url),
  title: { default: `${SITE.title} · synthetic data`, template: `%s · ${SITE.title}` },
  description:
    "One year in an invented hospital, from the patient's visit to the manager's decision: what treatment costs, " +
    "why, and what a change would do. All data is synthetic.",
  authors: [{ name: SITE.author, url: SITE.authorUrl }],
  alternates: { canonical: "./" },
  openGraph: {
    siteName: SITE.title, url: "./", type: "website", locale: "en_GB",
    images: [{ url: "/share.png", width: 1280, height: 640, alt: "How a hospital's data becomes a decision: the five steps and the cost of the largest disease groups" }],
  },
  twitter: { card: "summary_large_image" },
  // As on the author's own site: these search engines are asked to stay away.
  other: { baiduspider: noindex, sogouspider: noindex, "360spider": noindex, bytespider: noindex, yisouspider: noindex },
  icons: { icon: asset("/favicon.svg") },
};

export const viewport: Viewport = { themeColor: "#0b1b33", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-GB" className={`${inter.variable} ${serif.variable}`}>
      <body className="min-h-screen bg-paper font-sans text-body">
        <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded focus:bg-white focus:px-3 focus:py-2 focus:text-accent">
          Skip to content
        </a>
        <SiteHeader />
        <main id="main">{children}</main>
        <SiteFooter />
        <OpenOnHash />
      </body>
    </html>
  );
}
