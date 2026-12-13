import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

// Full-stack E2E: the production bundle served by the real FastAPI backend from one origin, offline.
// No provider keys and no deployment ledger are configured, so paid or live calls are impossible.
const port = Number(process.env.E2E_PORT ?? 8765);
const external = process.env.E2E_BASE_URL;
const baseURL = external ?? `http://127.0.0.1:${port}`;
const offline = {
  NVIDIA_API_KEY: "",
  NVIDIA_CALL_LIMIT: "0",
  OPENAI_API_KEY: "",
  COINGECKO_API_KEY: "",
  HELIUS_API_KEY: "",
  PAYDAY_DEPLOYMENT_TOKEN: "",
  PAYDAY_DEPLOYMENT_LEDGER: "",
  PAYDAY_DEPLOYMENT_ID: "",
  PAYDAY_JUDGE_INVITATION: "",
};

export default defineConfig({
  testDir: "e2e",
  globalTimeout: 120_000,
  timeout: 30_000,
  expect: { timeout: 10_000 },
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0, // a retried pass is reported as flaky in the job summary
  workers: process.env.CI ? 2 : undefined,
  reporter: process.env.CI
    ? [["github"], ["list"], ["html", { open: "never" }], ["json", { outputFile: "test-results/e2e.json" }]]
    : [["list"]],
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    serviceWorkers: "block",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "mobile", use: { ...devices["Pixel 7"] }, grep: /@responsive/ },
  ],
  webServer: external
    ? undefined
    : {
        command: `uv run --no-sync uvicorn payday.main:app --host 127.0.0.1 --port ${port}`,
        cwd: "../backend",
        url: `${baseURL}/api/health`,
        timeout: 60_000,
        reuseExistingServer: !process.env.CI,
        stdout: "ignore",
        stderr: "pipe",
        env: {
          ...offline,
          PAYDAY_STATIC_DIR: "../frontend/dist",
          // Outside test-results/, which Playwright clears while the server may hold the file open.
          PAYDAY_M5_LEDGER: join(tmpdir(), `payday-e2e-${port}`, "m5-usage.sqlite3"),
        },
      },
});
