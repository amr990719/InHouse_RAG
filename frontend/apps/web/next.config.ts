import path from "node:path";
import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone",
  // Development only: lets the dev server work through a Cloudflare quick tunnel (new hostname each time).
  allowedDevOrigins: ["*.trycloudflare.com"],
  outputFileTracingRoot: path.join(__dirname, "../.."), // monorepo root, so workspace packages are traced
  // Workspace packages ship TypeScript source.
  transpilePackages: [
    "@inhouse/ui-tokens",
    "@inhouse/api-client",
    "@inhouse/store",
    "@inhouse/auth",
  ],
};

export default config;
