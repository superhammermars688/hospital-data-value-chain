import type { NextConfig } from "next";

// A static site: every page is rendered at build time from the JSON files in data/,
// which `hdvc export-web` writes. There is no server.
// The public site lives below a path of the author's site; vercel.json sets NEXT_PUBLIC_BASE_PATH
// for it. Without the variable the site is built for the root, as for a local preview.
const config: NextConfig = {
  output: "export",
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
  trailingSlash: true,
  images: { unoptimized: true },
  poweredByHeader: false,
  reactStrictMode: true,
};

export default config;
