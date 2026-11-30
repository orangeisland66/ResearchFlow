import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
export default defineConfig({
  testDir: "./tests/e2e",
  workers: 1,
  timeout: 90000,
  use: {
    baseURL: process.env.E2E_BASE_URL || "http://127.0.0.1:8011",
    channel: existsSync("/usr/bin/google-chrome") ? "chrome" : undefined,
    viewport: { width: 1440, height: 1050 },
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: "sh ../scripts/run_e2e_server.sh",
        url: "http://127.0.0.1:8011/health",
        reuseExistingServer: !process.env.CI,
      },
});
