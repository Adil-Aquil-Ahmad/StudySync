// Must come first: pdf.mjs calls these APIs during rendering.
import "./pdfPolyfills";
import { GlobalWorkerOptions } from "pdfjs-dist";
import PdfWorker from "./pdfWorker?worker";

/**
 * Point pdf.js at our own worker entry rather than the stock one, so the polyfills
 * are installed before any document is parsed. Import this once, before getDocument.
 *
 * Guarded because test environments (jsdom) have no real Worker: throwing here would
 * take down every test that merely imports a component rendering a PDF.
 */
try {
  if (typeof Worker !== "undefined") {
    GlobalWorkerOptions.workerPort = new PdfWorker();
  }
} catch {
  // Leave pdf.js on its default worker resolution; rendering degrades, tests still run.
}

/**
 * Where pdf.js finds its decoders and data (served by the pdfjs-assets Vite plugin).
 * Without wasmUrl, JPEG 2000 images - most photos in NCERT books - are silently
 * skipped and a page shows its text and watermark but no pictures.
 */
const PDFJS_BASE = `${import.meta.env.BASE_URL}pdfjs/`;
export const PDF_ASSET_OPTIONS = {
  wasmUrl: `${PDFJS_BASE}wasm/`,
  iccUrl: `${PDFJS_BASE}iccs/`,
  cMapUrl: `${PDFJS_BASE}cmaps/`,
  cMapPacked: true,
  standardFontDataUrl: `${PDFJS_BASE}standard_fonts/`,
} as const;
