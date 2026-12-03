import { defineConfig, devices } from "@playwright/test";

// The console against a real gateway (AURA Assurance's disposable stack), not the mock in
// tests/e2e. Run with: npx playwright test -c live/playwright.config.ts
const port = process.env.PLAYWRIGHT_APP_PORT || "3100";
const baseURL = `http://localhost:${port}`;
const apiUrl = process.env.AURA_API_URL || "http://127.0.0.1:18000";

// The same allowlist the orchestrator applies: these tests only ever sign in to a local stack.
if (!["127.0.0.1", "localhost"].includes(new URL(apiUrl).hostname)) {
  throw new Error(`refusing to run live console tests against ${apiUrl}`);
}

export default defineConfig({
  testDir: ".",
  testMatch: "*.live.spec.ts",
  timeout: 60_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  outputDir: process.env.PLAYWRIGHT_OUTPUT_DIR || "../test-results/live",
  use: { baseURL, trace: "retain-on-failure", screenshot: "only-on-failure", video: "retain-on-failure" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] } },
  ],
  webServer: {
    command: `npx next start --port ${port}`,
    cwd: "..",
    url: `${baseURL}/login`,
    timeout: 120_000,
    reuseExistingServer: false,
    env: { AURA_API_URL: apiUrl },
  },
});
