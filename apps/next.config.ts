import type { NextConfig } from "next";
const config: NextConfig = {
  reactStrictMode: true,
  devIndicators: false,
  // Inputs, budgets and per-user jobs belong to the running installation.
  outputFileTracingExcludes: {
    "/*": [".agentic/**/*", ".env", ".env.*"],
  },
};
export default config;
