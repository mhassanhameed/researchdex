import { defineConfig, devices } from "@playwright/test";

const database = process.env.RDX_E2E_DATABASE_URL;
if (!database) throw new Error("Run the browser tests with `make e2e`.");

const WEB_PORT = 5199;
const API_PORT = 8010;
// A second API and web server with the fake off. Their Studies are real, on recordings.
const REAL_WEB_PORT = 5198;
const REAL_API_PORT = 8011;
const redis = process.env.RDX_E2E_REDIS_URL ?? "redis://localhost:6379/14";

const backendEnv = {
  APP_ENV: "test",
  DATABASE_URL: database,
  REDIS_URL: redis,
  CORS_ORIGINS: `http://localhost:${WEB_PORT},http://localhost:${REAL_WEB_PORT}`,
  FAKE_PIPELINE_ENABLED: "true",
  FAKE_STEP_SECONDS: "0.2",
  RECONCILER_TICK_SECONDS: "1",
  LOG_LEVEL: "WARNING",
};

const phone = { viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true };
const tablet = { viewport: { width: 810, height: 1080 }, isMobile: true, hasTouch: true };

export default defineConfig({
  testDir: "./e2e",
  // The offline demo journey needs the demo build and runs under playwright.demo.config.ts
  // (`make e2e-demo`); against the live app it can never pass.
  testIgnore: /(demo|product)\.spec\.ts/,
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 90_000,
  reporter: [["list"]],
  use: { baseURL: `http://localhost:${WEB_PORT}`, trace: "retain-on-failure" },
  // Stage 7 (your choice): Chromium and WebKit, at phone and tablet sizes; no Firefox.
  projects: [
    { name: "chromium-phone", use: { ...devices["Desktop Chrome"], ...phone } },
    { name: "webkit-phone", use: { ...devices["iPhone 13"], ...phone } },
    { name: "chromium-tablet", use: { ...devices["Desktop Chrome"], ...tablet } },
    { name: "webkit-tablet", use: { ...devices["iPad (gen 7)"] } },
  ],
  webServer: [
    {
      name: "api",
      command: `uv run uvicorn app.main:create_app --factory --port ${API_PORT}`,
      cwd: "../backend",
      env: backendEnv,
      url: `http://localhost:${API_PORT}/health/live`,
      reuseExistingServer: false,
    },
    {
      name: "api-real",
      command: `uv run uvicorn app.main:create_app --factory --port ${REAL_API_PORT}`,
      cwd: "../backend",
      env: { ...backendEnv, FAKE_PIPELINE_ENABLED: "false" },
      url: `http://localhost:${REAL_API_PORT}/health/live`,
      reuseExistingServer: false,
    },
    {
      name: "worker",
      command: "uv run python -m app.worker",
      cwd: "../backend",
      env: backendEnv,
      reuseExistingServer: false,
    },
    {
      name: "web",
      command: `pnpm exec vite --port ${WEB_PORT} --strictPort`,
      env: { VITE_API_TARGET: `http://localhost:${API_PORT}` },
      url: `http://localhost:${WEB_PORT}`,
      reuseExistingServer: false,
    },
    {
      name: "web-real",
      command: `pnpm exec vite --port ${REAL_WEB_PORT} --strictPort`,
      env: { VITE_API_TARGET: `http://localhost:${REAL_API_PORT}` },
      url: `http://localhost:${REAL_WEB_PORT}`,
      reuseExistingServer: false,
    },
  ],
});
