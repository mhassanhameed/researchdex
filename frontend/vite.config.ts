/// <reference types="vitest/config" />
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { viteStaticCopy } from "vite-plugin-static-copy";

const target = process.env.VITE_API_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    // pdf.js needs these to draw PDFs that do not embed their fonts. Served by us, not a CDN.
    viteStaticCopy({
      targets: [
        { src: "node_modules/pdfjs-dist/standard_fonts/*", dest: "pdfjs/standard_fonts" },
        { src: "node_modules/pdfjs-dist/cmaps/*", dest: "pdfjs/cmaps" },
      ],
    }),
  ],
  resolve: {
    alias: [
      { find: "@", replacement: path.resolve(import.meta.dirname, "src") },
      // The legacy build of pdf.js carries its own polyfills: the default build needs
      // Promise.try and URL.parse (late 2024) and draws nothing on an older phone.
      { find: /^pdfjs-dist$/, replacement: "pdfjs-dist/legacy/build/pdf.mjs" },
    ],
  },
  server: {
    host: true,
    port: 5173,
    // Same origin in the browser, so session cookies and the WebSocket just work.
    proxy: { "/api": { target, ws: true } },
  },
  // Loaded lazily, so Vite would otherwise discover them mid-session and reload the page.
  optimizeDeps: {
    include: [
      "react-pdf",
      "echarts/core",
      "echarts/charts",
      "echarts/components",
      "echarts/renderers",
    ],
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
