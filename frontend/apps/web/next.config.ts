import path from "node:path";
import type { NextConfig } from "next";

const config: NextConfig = {
  output: "standalone",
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
