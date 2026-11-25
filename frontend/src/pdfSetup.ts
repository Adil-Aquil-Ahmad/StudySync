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
