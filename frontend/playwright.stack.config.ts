import { defineConfig, devices } from "@playwright/test";

/**
 * The product journey against the local compose stack (`make up-sandbox`: API, worker with local
 * Docker sandboxes, replayed model calls) and a Vite dev server in front of it. `make e2e-stack`.
 */
const WEB_PORT = 5197;
const API = process.env.RDX_STACK_API ?? "http://localhost:8000";

export default defineConfig({
  testDir: "./e2e",
  testMatch: /product\.spec\.ts/,
  workers: 1,
  retries: 0,
  timeout: 20 * 60_000,
  reporter: [["list"]],
  use: {
    ...devices["Desktop Chrome"],
    baseURL: `http://localhost:${WEB_PORT}`,
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
  },
  webServer: {
    command: `pnpm exec vite --port ${WEB_PORT} --strictPort`,
    env: { VITE_API_TARGET: API },
    url: `http://localhost:${WEB_PORT}`,
    reuseExistingServer: false,
  },
});
