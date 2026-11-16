import { defineConfig, devices } from "@playwright/test";

// Stage 7 Slice 4: the offline demo build (make e2e-demo), served as static files with no
// backend at all. Needs a bundle in public/demo (make demo-export) before the build.
const PORT = 4174;

export default defineConfig({
  testDir: "./e2e",
  testMatch: /demo\.spec\.ts/,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  reporter: [["list"]],
  use: { baseURL: `http://localhost:${PORT}`, trace: "retain-on-failure" },
  projects: [
    {
      name: "chromium-phone",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 375, height: 812 },
        isMobile: true,
        hasTouch: true,
      },
    },
    { name: "webkit-iphone", use: { ...devices["iPhone 13"] } },
    { name: "webkit-ipad", use: { ...devices["iPad (gen 7)"] } },
  ],
  webServer: {
    command: `pnpm exec vite preview --outDir dist-demo --port ${PORT} --strictPort`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: false,
  },
});
