/**
 * Polyfills for the JS APIs pdfjs-dist 6 expects but Electron 33 (Chromium 130)
 * does not provide. Without these, opening a PDF fails with errors like
 * "hashOriginal.toHex is not a function" or "getOrInsertComputed is not a function".
 *
 * Must be imported before pdf.js runs, in BOTH the renderer and the worker - a worker
 * has its own global scope and cannot see the renderer's patches.
 *
 * The real fix is an Electron on Chromium 140+; these keep the current build working.
 */
const HEX = "0123456789abcdef";

type MapWithInsert = Map<unknown, unknown> & {
  getOrInsert?: (key: unknown, value: unknown) => unknown;
  getOrInsertComputed?: (key: unknown, compute: (key: unknown) => unknown) => unknown;
};

function define(target: object, name: string, value: unknown): void {
  if (typeof (target as Record<string, unknown>)[name] !== "function") {
    Object.defineProperty(target, name, { value, writable: true, configurable: true });
  }
}

define(Uint8Array.prototype, "toHex", function toHex(this: Uint8Array): string {
  let out = "";
  for (let i = 0; i < this.length; i += 1) {
    out += HEX[this[i] >> 4] + HEX[this[i] & 15];
  }
  return out;
});

define(Map.prototype, "getOrInsert", function getOrInsert(
  this: MapWithInsert,
  key: unknown,
  value: unknown,
) {
  if (!this.has(key)) this.set(key, value);
  return this.get(key);
});

define(Map.prototype, "getOrInsertComputed", function getOrInsertComputed(
  this: MapWithInsert,
  key: unknown,
  compute: (key: unknown) => unknown,
) {
  if (!this.has(key)) this.set(key, compute(key));
  return this.get(key);
});

export {};
