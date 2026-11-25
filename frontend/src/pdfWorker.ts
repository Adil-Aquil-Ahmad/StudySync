/**
 * pdf.js worker entry with polyfills applied first.
 *
 * The worker has its own global scope, so patches made in the renderer are invisible
 * here. Importing the polyfills statically guarantees they are installed before the
 * dynamically imported worker code runs.
 */
import "./pdfPolyfills";

// @ts-expect-error - the worker bundle ships no type declarations
await import("pdfjs-dist/build/pdf.worker.mjs");
