import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

const frontendDir = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(frontendDir, "..");
const port = Number(process.env.SEISCANVAS_E2E_PORT ?? 8791);
const cli = process.env.SEISCANVAS_E2E_CLI ?? path.join(repoRoot, ".venv", "bin", "seiscanvas");
// The validation machine has Google Chrome; CI can set SEISCANVAS_E2E_CHANNEL=chromium
// after installing Playwright's managed Chromium.
const channel = process.env.SEISCANVAS_E2E_CHANNEL ?? "chrome";
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  outputDir: "./test-results",
  fullyParallel: false,
  workers: 1,
  timeout: 30_000,
  expect: {
    timeout: 10_000,
  },
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `"${cli}" web --no-browser --port ${port}`,
    url: `${baseURL}/api/health`,
    cwd: frontendDir,
    reuseExistingServer: false,
    timeout: 120_000,
    stdout: "pipe",
    stderr: "pipe",
  },
  projects: [
    {
      name: "desktop-1280x800",
      use: {
        browserName: "chromium",
        channel,
        viewport: { width: 1280, height: 800 },
        deviceScaleFactor: 1,
      },
    },
    {
      name: "desktop-1440x900-hidpi",
      use: {
        browserName: "chromium",
        channel,
        viewport: { width: 1440, height: 900 },
        deviceScaleFactor: 2,
      },
    },
  ],
});
