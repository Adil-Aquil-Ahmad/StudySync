/// <reference types="vitest/config" />
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { cpSync, createReadStream, existsSync, statSync } from "node:fs";
import { join, normalize, resolve } from "node:path";
import type { Plugin } from "vite";

/**
 * pdf.js loads decoders and data at run time from folders it does not bundle:
 * wasm/ (JPEG 2000 and JBIG2 images - most textbook photos are JPEG 2000), iccs/
 * (colour profiles), cmaps/ and standard_fonts/. Serve them in dev and copy them into
 * the build under /pdfjs/, so pages render with their pictures, not text alone.
 */
function pdfjsAssets(): Plugin {
  const root = resolve(__dirname, "node_modules/pdfjs-dist");
  const folders = ["wasm", "iccs", "cmaps", "standard_fonts"];
  return {
    name: "pdfjs-assets",
    configureServer(server) {
      server.middlewares.use("/pdfjs", (req, res, next) => {
        const path = normalize(join(root, decodeURIComponent((req.url ?? "").split("?")[0])));
        const allowed = folders.some((f) => path.startsWith(join(root, f)));
        if (!allowed || !existsSync(path) || !statSync(path).isFile()) return next();
        if (path.endsWith(".wasm")) res.setHeader("Content-Type", "application/wasm");
        createReadStream(path).pipe(res);
      });
    },
    writeBundle(options) {
      const out = options.dir ?? resolve(__dirname, "dist");
      for (const folder of folders) cpSync(join(root, folder), join(out, "pdfjs", folder), { recursive: true });
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), pdfjsAssets()],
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
