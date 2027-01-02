import type { NextConfig } from "next";
// Keep an in-flight acceptance batch on its exact build while a corrected
// version is validated. Both output directories are fixed, never user paths.
const secondary = process.env.AC_VALIDATION_SLOT === "secondary";
const config: NextConfig = {
  ...(process.env.AC_VALIDATION_BUILD === "1"
    ? {
        distDir: secondary ? ".next-acceptance-secondary" : ".next-acceptance",
        typescript: {
          tsconfigPath: secondary
            ? "tsconfig.validation-secondary.json"
            : "tsconfig.validation.json",
        },
      }
    : {}),
  reactStrictMode: true,
  devIndicators: false,
  // Inputs, budgets and per-user jobs belong to the running installation.
  outputFileTracingExcludes: {
    "/*": [".agentic/**/*", ".env", ".env.*"],
  },
};
export default config;
