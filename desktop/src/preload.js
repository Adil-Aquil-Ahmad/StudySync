const { contextBridge, ipcRenderer } = require("electron");

/**
 * Bridge between the web app and the lock.
 *
 * The renderer owns authentication, so it performs the lock-state fetch and reports
 * the result back. The main process owns the window, so it decides what to do with
 * that result. Neither side can do the other's job, which keeps the token out of the
 * main process and the window controls out of the page.
 */
contextBridge.exposeInMainWorld("studyLock", {
  isDesktop: true,

  /** Main asks the page for the current lock state. */
  onPollRequest: (handler) => {
    ipcRenderer.on("lock:poll", () => handler());
  },

  /** Page hands the freshly fetched state back to main. */
  reportState: (state) => ipcRenderer.send("lock:state", state),

  /** Page reports it could not reach the backend, so main can fail open. */
  reportUnreachable: () => ipcRenderer.send("lock:unreachable"),

  /** Page could not ask because nobody is signed in. */
  reportSignedOut: () => ipcRenderer.send("lock:signed-out"),

  /** Seconds since the last keyboard or mouse input, straight from the OS. */
  getIdleSeconds: () => ipcRenderer.invoke("lock:idle-seconds"),

  /** Tell the shell a study session started or ended, so it can hold the screen. */
  setSessionActive: (active) => ipcRenderer.send("lock:session", active),

  /** Main saw Escape and wants the page to show the override prompt. */
  onOverrideRequested: (handler) => {
    ipcRenderer.on("lock:override-requested", () => handler());
  },

  /** Main refused to open the prompt because of too many wrong attempts. */
  onOverrideBlocked: (handler) => {
    ipcRenderer.on("lock:override-blocked", (_event, msRemaining) => handler(msRemaining));
  },

  /** Offline fallback check, used when the backend cannot be reached. */
  verifyOverride: (code) => ipcRenderer.invoke("lock:verify-override", code),

  /** Released after a verified parent code; main drops the kiosk window. */
  releaseLock: (reason, code) => ipcRenderer.send("lock:release", reason, code),

  /** Whether a parent PIN ended today's lock. */
  isOverridden: () => ipcRenderer.invoke("lock:overridden"),

  /** Put today's lock back on after a parent override. */
  relock: () => ipcRenderer.invoke("lock:relock"),

  /** Main tells the page the lock turned on or off, for in-page messaging. */
  onLockChange: (handler) => {
    ipcRenderer.on("lock:changed", (_event, locked) => handler(locked));
  },
});

/** The machine's AI keys, for the Settings page. Keys come back masked; saving needs
 *  the parent PIN. */
contextBridge.exposeInMainWorld("desktopKeys", {
  list: () => ipcRenderer.invoke("keys:list"),
  check: (provider, key) => ipcRenderer.invoke("keys:check", provider, key),
  save: (payload) => ipcRenderer.invoke("keys:save", payload),
});
