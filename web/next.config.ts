import type { NextConfig } from "next";

// A static site: every page is rendered at build time from the JSON files in data/,
// which `hdvc export-web` writes. There is no server.
const config: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: { unoptimized: true },
  poweredByHeader: false,
  reactStrictMode: true,
};

export default config;
