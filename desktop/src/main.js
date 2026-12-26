const { app, BrowserWindow, globalShortcut, ipcMain, powerMonitor, dialog } = require("electron");
const path = require("node:path");
const { verifyOverrideCode } = require("./override");

/** Where the web app lives. Dev points at Vite; production at the deployed app. */
const APP_URL = process.env.STUDYSYNC_URL || "http://localhost:5173";

const POLL_INTERVAL_MS = 20_000;

/** How often to drag focus back while locked. Short enough that switching away with
 *  Mission Control or Cmd+Tab is not worth the trouble. */
const REFOCUS_INTERVAL_MS = 400;

/**
 * If the page cannot reach the backend this many times in a row, the lock releases.
 * A child must never be held by a machine that has simply lost its connection - the
 * lock failing open is far less harmful than a lockout nobody can clear.
 */
const UNREACHABLE_TOLERANCE = 3;

/** The key that opens the override prompt while the lock is on. */
const OVERRIDE_SHORTCUT = "Escape";

/** Wrong attempts before the prompt refuses to reopen for a while, so the code
 *  cannot be brute forced by a bored child. */
const MAX_OVERRIDE_ATTEMPTS = 5;
const OVERRIDE_COOLDOWN_MS = 60_000;

/** Shortcuts a child would reach for first. Not exhaustive by design - this is a
 *  deterrent, not a cage, and Task Manager will still win. */
const BLOCKED_SHORTCUTS = [
  "Alt+F4", "CommandOrControl+W", "CommandOrControl+Q",
  "CommandOrControl+Shift+W", "CommandOrControl+M", "F11",
];

/**
 * Started by the Windows scheduled task every minute (see build/installer.nsh). If
 * StudySync is already running, the single-instance lock below ends this copy at once.
 * Otherwise it opens hidden, asks the backend whether today is done, and either takes
 * the screen or quits without the student ever seeing it.
 */
const WATCHDOG = process.argv.includes("--watchdog");

let mainWindow = null;
let pollTimer = null;
let locked = false;
let consecutiveUnreachable = 0;
let quitting = false;
// The daily goal says to lock, OR a study session is running. Either one holds the
// screen; both have to be clear before it releases.
let remoteShouldLock = false;
let sessionActive = false;
let failedOverrides = 0;
let overrideBlockedUntil = 0;
let refocusTimer = null;
// A watchdog launch waits for its first lock answer before showing anything.
let watchdogPending = WATCHDOG;

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 860,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.loadURL(APP_URL);
  mainWindow.once("ready-to-show", () => {
    if (!WATCHDOG) mainWindow.show();
  });

  // While locked, a close request is refused rather than honoured.
  mainWindow.on("close", (event) => {
    if (locked && !quitting) {
      event.preventDefault();
      mainWindow.focus();
    }
  });

  // If the window dies while the lock is on, bring it back.
  mainWindow.on("closed", () => {
    mainWindow = null;
    if (locked && !quitting) createWindow();
  });

  mainWindow.on("blur", () => {
    if (locked && mainWindow) mainWindow.focus();
  });

  // Cmd+H / "Hide Others" would otherwise park the lock out of sight.
  mainWindow.on("hide", () => {
    if (locked && mainWindow && !quitting) mainWindow.show();
  });

  mainWindow.on("minimize", (event) => {
    if (!locked) return;
    event.preventDefault();
    mainWindow.restore();
  });
}

/**
 * Keeps the lock window in front.
 *
 * macOS cannot really be stopped from switching apps - Mission Control, Cmd+Tab and a
 * trackpad swipe are all system level. Instead of pretending to block them, the window
 * follows the student to every Space and takes focus straight back, so switching away
 * gains nothing.
 */
function startRefocus() {
  stopRefocus();
  refocusTimer = setInterval(() => {
    if (!locked || !mainWindow || mainWindow.isDestroyed()) return;
    if (mainWindow.isMinimized()) mainWindow.restore();
    if (!mainWindow.isVisible()) mainWindow.show();
    if (!mainWindow.isFocused()) {
      app.focus({ steal: true });
      mainWindow.focus();
      mainWindow.moveTop();
    }
  }, REFOCUS_INTERVAL_MS);
}

function stopRefocus() {
  if (refocusTimer) clearInterval(refocusTimer);
  refocusTimer = null;
}

function applyLock(shouldLock) {
  if (!mainWindow || shouldLock === locked) return;
  locked = shouldLock;

  // Follow the student onto whichever Space they switch to.
  mainWindow.setVisibleOnAllWorkspaces(shouldLock, { visibleOnFullScreen: true });

  if (process.platform === "darwin") {
    // Simple fullscreen deliberately, not setKiosk: kiosk gives the window its own
    // Space, which is precisely what makes Mission Control an easy way out.
    mainWindow.setSimpleFullScreen(shouldLock);
    if (shouldLock) app.dock?.hide();
    else app.dock?.show();
  } else {
    mainWindow.setKiosk(shouldLock);
  }

  mainWindow.setAlwaysOnTop(shouldLock, "screen-saver");
  mainWindow.setClosable(!shouldLock);
  mainWindow.setMinimizable(!shouldLock);
  mainWindow.setSkipTaskbar(shouldLock);

  if (shouldLock) {
    mainWindow.focus();
    for (const accelerator of BLOCKED_SHORTCUTS) {
      // Registering with a no-op handler swallows the shortcut.
      try { globalShortcut.register(accelerator, () => {}); } catch { /* best effort */ }
    }
    // Escape is the deliberate way out: it opens the override prompt.
    try { globalShortcut.register(OVERRIDE_SHORTCUT, requestOverride); } catch { /* best effort */ }
    startRefocus();
  } else {
    globalShortcut.unregisterAll();
    stopRefocus();
  }

  mainWindow.webContents.send("lock:changed", shouldLock);
}

function startPolling() {
  if (pollTimer) clearInterval(pollTimer);
  const poll = () => {
    if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send("lock:poll");
  };
  poll();
  pollTimer = setInterval(poll, POLL_INTERVAL_MS);
}

function desiredLock() {
  return remoteShouldLock || sessionActive;
}

ipcMain.on("lock:state", (_event, state) => {
  consecutiveUnreachable = 0;
  remoteShouldLock = Boolean(state && state.should_lock);
  if (watchdogPending) {
    watchdogPending = false;
    if (!remoteShouldLock) {
      // Today is done or the lock is off: the student closed StudySync legitimately.
      quitting = true;
      app.quit();
      return;
    }
    // StudySync was closed (or killed) while today is not done: take the screen back.
    mainWindow.show();
  }
  applyLock(desiredLock());

  // Re-assert the current state on every poll, not only when it changes. IPC events
  // are not replayed, so a page that mounted after the first change would otherwise
  // never learn the screen is locked and would never auto-start a session.
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send("lock:changed", locked);
  }
});

// A study session the student starts by hand locks the screen for its duration, so
// "focus time" actually means focus rather than a timer running in a background tab.
ipcMain.on("lock:session", (_event, active) => {
  sessionActive = Boolean(active);
  applyLock(desiredLock());
});

ipcMain.on("lock:unreachable", () => {
  consecutiveUnreachable += 1;
  if (watchdogPending && consecutiveUnreachable >= UNREACHABLE_TOLERANCE) {
    // No backend, no lock: a watchdog must never hold a machine it cannot check.
    quitting = true;
    app.quit();
    return;
  }
  if (consecutiveUnreachable >= UNREACHABLE_TOLERANCE && locked) {
    // Only the backend-driven lock fails open; a session the student started is
    // still theirs to end, so it is left alone.
    remoteShouldLock = false;
    applyLock(desiredLock());
  }
});

function requestOverride() {
  if (!locked || !mainWindow || mainWindow.isDestroyed()) return;
  if (Date.now() < overrideBlockedUntil) {
    mainWindow.webContents.send("lock:override-blocked", overrideBlockedUntil - Date.now());
    return;
  }
  mainWindow.webContents.send("lock:override-requested");
}

/** Offline fallback check. The page tries the backend first; this is what keeps the
 *  escape hatch working when the backend cannot be reached. */
ipcMain.handle("lock:verify-override", (_event, code) => {
  if (Date.now() < overrideBlockedUntil) {
    return { ok: false, reason: "Too many attempts. Try again shortly." };
  }
  if (verifyOverrideCode(code)) {
    failedOverrides = 0;
    return { ok: true, reason: "Override accepted." };
  }
  failedOverrides += 1;
  if (failedOverrides >= MAX_OVERRIDE_ATTEMPTS) {
    overrideBlockedUntil = Date.now() + OVERRIDE_COOLDOWN_MS;
    failedOverrides = 0;
    return { ok: false, reason: "Too many attempts. Try again in a minute." };
  }
  return { ok: false, reason: "Incorrect override code." };
});

ipcMain.on("lock:release", (_event, _reason) => {
  // Clear both reasons: releasing only one would let the next poll re-lock instantly.
  remoteShouldLock = false;
  sessionActive = false;
  applyLock(false);
});

ipcMain.handle("lock:idle-seconds", () => powerMonitor.getSystemIdleTime());

// One StudySync at a time. A second launch (the watchdog, or a double-click) just
// brings the running one forward.
const isPrimaryInstance = app.requestSingleInstanceLock();
if (!isPrimaryInstance) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    if (watchdogPending) return; // still deciding whether to show at all
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.show();
    mainWindow.focus();
  });
}

app.whenReady().then(() => {
  if (!isPrimaryInstance) return;
  // Relaunch at every login, and re-arm on a machine that is never rebooted.
  app.setLoginItemSettings({ openAtLogin: true, openAsHidden: false });

  createWindow();
  startPolling();

  // A machine left on across days must still re-check at the new local day.
  powerMonitor.on("resume", startPolling);
  powerMonitor.on("unlock-screen", startPolling);

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("before-quit", (event) => {
  if (!locked) { quitting = true; return; }
  event.preventDefault();
  dialog.showMessageBox(mainWindow, {
    type: "info",
    title: "Study time is not finished",
    message: "Today's study goal has not been reached yet.",
    detail: "Finish the remaining study time, or ask a parent to enter the unlock code.",
    buttons: ["OK"],
  });
});

app.on("window-all-closed", () => {
  if (!locked && process.platform !== "darwin") app.quit();
});

app.on("will-quit", () => {
  globalShortcut.unregisterAll();
  stopRefocus();
});
