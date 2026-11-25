import "@testing-library/jest-dom/vitest";

// Node 22+ ships its own experimental `localStorage` global. Without a
// --localstorage-file it is a broken stub, and it shadows jsdom's
// implementation, so tests that touch localStorage crash on newer Node.
// Install a simple in-memory Storage when the global one isn't usable.
function installMemoryStorage(name: "localStorage" | "sessionStorage") {
  try {
    const existing = globalThis[name];
    if (existing && typeof existing.clear === "function") return;
  } catch {
    // accessing the Node stub can throw; fall through and replace it
  }
  const store = new Map<string, string>();
  const storage: Storage = {
    get length() {
      return store.size;
    },
    clear: () => store.clear(),
    getItem: (key) => (store.has(key) ? store.get(key)! : null),
    key: (index) => Array.from(store.keys())[index] ?? null,
    removeItem: (key) => void store.delete(key),
    setItem: (key, value) => void store.set(key, String(value)),
  };
  Object.defineProperty(globalThis, name, { value: storage, configurable: true, writable: true });
  if (typeof window !== "undefined" && window !== globalThis) {
    Object.defineProperty(window, name, { value: storage, configurable: true, writable: true });
  }
}

installMemoryStorage("localStorage");
installMemoryStorage("sessionStorage");
