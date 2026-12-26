/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
  },
  // The PDF worker (src/pdfWorker) imports pdf.js, which code-splits; the default
  // "iife" worker format cannot, so production builds failed.
  worker: {
    format: "es",
  },
  // pdf.js uses top-level await. Every browser the app supports (and Electron's
  // Chromium) handles ES2022.
  build: {
    target: "es2022",
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    globals: true,
  },
});
