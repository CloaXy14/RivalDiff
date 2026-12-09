import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: "*.spec.ts",
  timeout: 60_000,
  expect: {
    timeout: 15_000,
  },
  reporter: "list",
  outputDir: "/tmp/rivaldiff-playwright-results",
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://localhost:5173",
    acceptDownloads: true,
    trace: "on-first-retry",
  },
});
