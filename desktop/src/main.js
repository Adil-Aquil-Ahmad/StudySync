const { app, BrowserWindow, globalShortcut, ipcMain, powerMonitor, dialog } = require("electron");
const path = require("node:path");
const crypto = require("node:crypto");
const os = require("node:os");
const { verifyOverrideCode } = require("./override");
const machineConfig = require("./config");
const systemLock = require("./systemlock");
const { startServer, stopServer, callServer } = require("./server");
const aiKeys = require("./keys");
const contentPacks = require("./packs");

/**
 * Development: `npm run dev` sets STUDYSYNC_URL to the Vite server and the shell just
 * wraps it. Installed builds leave it unset and run their own local server instead.
 */
const DEV_URL = process.env.STUDYSYNC_URL || "";

let config = { setupDone: false };

// Lets a test run keep its config and database away from a real install.
if (process.env.STUDYSYNC_USER_DATA) app.setPath("userData", process.env.STUDYSYNC_USER_DATA);
let setupWindow = null;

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

// An error nobody catches during start-up would leave StudySync running with no window,
// holding the one-StudySync slot. Log it, and quit if there is still no window.
process.on("unhandledRejection", (error) => {
  process.stdout.write(`[studysync] unexpected error: ${error && error.stack ? error.stack : error}\n`);
  if (!mainWindow && !setupWindow) {
    quitting = true;
    app.quit();
  }
});

let mainWindow = null;
let appUrl = DEV_URL;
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
const WATCHDOG_ANSWER_TIMEOUT_MS = 90 * 1000;
// Opened by hand while a guard launch was still starting its server.
let showWhenReady = false;

function createWindow(url) {
  mainWindow = new BrowserWindow({
    width: 1280,
    height: 860,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      // A guard launch starts hidden; throttling a hidden page could delay the lock
      // answer it is waiting for.
      backgroundThrottling: false,
    },
  });

  mainWindow.loadURL(url);
  appUrl = url;
  mainWindow.once("ready-to-show", () => {
    if (!WATCHDOG || showWhenReady) mainWindow.show();
  });
  // Ask for the lock state as soon as the page can answer: a poll sent while the page
  // was still loading is lost, and a guard launch waits for this answer.
  mainWindow.webContents.on("did-finish-load", () => {
    if (mainWindow && !mainWindow.isDestroyed()) setTimeout(() => mainWindow?.webContents.send("lock:poll"), 1500);
  });
  if (watchdogPending) {
    // Never sit hidden: with no answer in time, hold the screen as on the sign-in page.
    // The parent PIN still works offline, so this cannot trap the computer.
    setTimeout(() => {
      if (!watchdogPending || !mainWindow || mainWindow.isDestroyed()) return;
      watchdogPending = false;
      process.stdout.write("[lock] guard launch got no lock answer in time; holding the screen\n");
      remoteShouldLock = Boolean(config.setupDone) && !overriddenToday();
      if (!remoteShouldLock) { quitting = true; app.quit(); return; }
      mainWindow.show();
      applyLock(desiredLock());
    }, WATCHDOG_ANSWER_TIMEOUT_MS);
  }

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
    if (locked && !quitting) createWindow(appUrl);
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

/** Local calendar day, e.g. "2026-12-26". */
function today() {
  return new Date().toLocaleDateString("en-CA");
}

/** A parent PIN ends the lock for the rest of the day: across polls, relaunches and
 *  watchdog restarts. Saved with the machine config so a restart does not undo it. */
function overriddenToday() {
  return config.overrideDay === today();
}

function rememberOverride(code) {
  config = { ...config, overrideDay: today() };
  if (config.systemLock) {
    // The override is kept by the root helper, which checks the PIN again; the
    // student's own settings file cannot end the lock.
    systemLock.run("override", { pin: String(code ?? "") })
      .then((result) => { if (!result.ok) process.stdout.write(`[lock] override not saved: ${result.message}\n`); });
    return;
  }
  if (config.setupDone) machineConfig.save(config);
}

function desiredLock() {
  // A session the student starts by hand still locks; only the enforced lock ends.
  return (remoteShouldLock && !overriddenToday()) || sessionActive;
}

ipcMain.on("lock:state", (_event, state) => {
  consecutiveUnreachable = 0;
  remoteShouldLock = Boolean(state && state.should_lock);
  if (watchdogPending) {
    watchdogPending = false;
    process.stdout.write(`[lock] guard launch: should_lock=${remoteShouldLock} overridden=${overriddenToday()}\n`);
    if (!remoteShouldLock || overriddenToday()) {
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

// Nobody signed in. An installed PC keeps the lock on the sign-in page - otherwise
// signing out would be the way to skip study. The parent PIN still works offline.
// Development runs (no setup) keep failing open.
ipcMain.on("lock:signed-out", () => {
  consecutiveUnreachable = 0;
  if (watchdogPending) {
    watchdogPending = false;
    if (!config.setupDone || overriddenToday()) { quitting = true; app.quit(); return; }
    mainWindow.show();
  }
  remoteShouldLock = Boolean(config.setupDone);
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
  // An installed machine has its own parent PIN from setup; the built-in code is a
  // development fallback only and is refused once a PIN exists.
  const accepted = config.pinHash ? machineConfig.verifyPin(code, config.pinHash) : verifyOverrideCode(code);
  if (accepted) {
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

ipcMain.on("lock:release", (_event, _reason, code) => {
  // The page sends this only after a verified parent PIN (server or offline).
  rememberOverride(code);
  // Clear both reasons: releasing only one would let the next poll re-lock instantly.
  remoteShouldLock = false;
  sessionActive = false;
  applyLock(false);
});

ipcMain.handle("lock:idle-seconds", () => powerMonitor.getSystemIdleTime());

/** Whether a parent PIN ended today's lock, so the page can offer "Lock again". */
ipcMain.handle("lock:overridden", () => overriddenToday());

/**
 * Put today's lock back after a parent PIN ended it, e.g. after a parent used the PC for
 * a moment. Needs no PIN: it only ever makes the lock stricter.
 */
ipcMain.handle("lock:relock", async () => {
  if (config.systemLock) {
    const result = await systemLock.run("relock", {});
    if (!result.ok) return { ok: false, message: result.message };
    config = machineConfig.load();
  } else {
    config = { ...config };
    delete config.overrideDay;
    if (config.setupDone) machineConfig.save(config);
  }
  // Hold the screen now; the next poll confirms whether today is still unfinished.
  remoteShouldLock = true;
  applyLock(desiredLock());
  if (mainWindow && !mainWindow.isDestroyed()) mainWindow.webContents.send("lock:poll");
  return { ok: true, message: "The study lock is back on." };
});

// One StudySync at a time. A second launch (the watchdog, or a double-click) just
// brings the running one forward.
const isPrimaryInstance = app.requestSingleInstanceLock();
if (!isPrimaryInstance) {
  app.quit();
} else {
  app.on("second-instance", () => {
    // Opened by hand: someone wants the window, so stop waiting and show it (the lock
    // still decides whether it holds the screen). Still starting: show it when ready.
    watchdogPending = false;
    if (!mainWindow || mainWindow.isDestroyed()) {
      showWhenReady = true;
      return;
    }
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.show();
    mainWindow.focus();
  });
}

app.whenReady().then(() => {
  if (!isPrimaryInstance) return;
  // Relaunch at every login, and re-arm on a machine that is never rebooted. Installed
  // builds only: a development run must not add itself to the developer's login items.
  // Windows is the target platform; elsewhere the shell is for development.
  if (app.isPackaged && process.platform === "win32") {
    app.setLoginItemSettings({ openAtLogin: true, openAsHidden: false });
  }

  if (DEV_URL) {
    createWindow(DEV_URL);
    startPolling();
  } else {
    try {
      config = machineConfig.load();
    } catch (error) {
      // Never sit running with no window: that holds the one-StudySync slot, so neither
      // the guard nor a hand launch could start a working copy.
      process.stdout.write(`[config] could not load settings: ${error.message}\n`);
      quitting = true;
      app.quit();
      return;
    }
    if (config.setupDone) boot();
    else openSetup();
  }

  // A machine left on across days must still re-check at the new local day.
  powerMonitor.on("resume", startPolling);
  powerMonitor.on("unlock-screen", startPolling);

  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0 && appUrl) createWindow(appUrl);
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
  stopServer();
});


// ---------------------------------------------------------------- local server + setup

/** Start the local server and open the app. If the server cannot start, say so and do
 *  not lock - a machine must never be held by an app that is not working. */
/** Start the server and keep its port for next time (see freePort). */
async function startLocalServer() {
  const url = await startServer(config, (line) => process.stdout.write(line));
  const port = Number(new URL(url).port);
  if (port && config.port !== port) {
    config = { ...config, port };
    machineConfig.save(config);
  }
  return url;
}

/**
 * Offer any content pack lying in Downloads, the home folder or on a USB stick. Loading
 * one adds an account's books and prepared material; it unlocks nothing, since every
 * account on this machine keeps the parent's study lock.
 */
async function offerContentPacks(url) {
  for (const pack of contentPacks.newPacks(contentPacks.searchFolders(), config)) {
    const info = await callServer(url, "/api/packs/inspect", { path: pack.file });
    process.stdout.write(`[packs] found ${pack.file} (${info.status})\n`);
    if (info.status !== 200) continue;
    const { response } = await dialog.showMessageBox(mainWindow, {
      type: "question",
      title: "Content pack found",
      message: `Load the StudySync content pack "${pack.name}"?`,
      detail: `${contentPacks.describe(info.body)}\n\nEverything in it works without an AI key.`,
      buttons: ["Load it", "Not now", "Never for this file"],
      defaultId: 0,
      cancelId: 1,
    });
    if (response === 2) {
      config = { ...config, declinedPacks: [...(config.declinedPacks || []), pack.key] };
      machineConfig.save(config);
    }
    if (response !== 0) continue;

    const result = await callServer(url, "/api/packs/import", { path: pack.file });
    if (result.status !== 200) {
      await dialog.showMessageBox(mainWindow, {
        type: "error",
        title: "Content pack not loaded",
        message: "StudySync could not load that content pack.",
        detail: String(result.body?.detail || `Error ${result.status}`),
      });
      continue;
    }
    config = { ...config, loadedPacks: [...(config.loadedPacks || []), pack.key] };
    machineConfig.save(config);
    const added = result.body.added || {};
    const skipped = (result.body.skipped_books || []).length;
    await dialog.showMessageBox(mainWindow, {
      type: "info",
      title: "Content pack loaded",
      message: `Loaded ${added.subject || 0} books for ${result.body.email}.`,
      detail: `${result.body.created_account ? "Sign in with that email and the password the account was given." : "They were added to the existing account."}${skipped ? `\n${skipped} books it already had were left as they were.` : ""}${result.body.moved_to ? `\nMoved up to ${result.body.moved_to}. Earlier books and results are kept under "Earlier classes".` : ""}`,
    });
    if (mainWindow) mainWindow.reload();
  }
}

async function boot() {
  if (!config.jwtSecret) {
    // Settings folder deleted on a locked Linux machine: the lock comes from the system,
    // the rest starts fresh.
    config = { ...config, jwtSecret: crypto.randomBytes(32).toString("hex") };
    machineConfig.save(config);
  }
  try {
    const url = await startLocalServer();
    createWindow(url);
    startPolling();
    offerContentPacks(url).catch((error) => process.stdout.write(`[packs] ${error.message}\n`));
  } catch (error) {
    quitting = true;
    process.stdout.write(`[server] did not start: ${error && error.message ? error.message : error}\n`);
    if (WATCHDOG && !showWhenReady) {
      // A guard launch must not sit on an error box nobody asked for: that kept the
      // process alive, so the guard never retried and opening StudySync by hand did
      // nothing. Quit; the guard tries again shortly.
      app.quit();
      return;
    }
    await dialog.showMessageBox({
      type: "error",
      title: "StudySync could not start",
      message: "The StudySync server did not start, so the study lock is off for now.",
      detail: String(error && error.message ? error.message : error),
    });
    app.quit();
  }
}

function openSetup() {
  setupWindow = new BrowserWindow({
    width: 760,
    height: 860,
    title: "Set up StudySync",
    webPreferences: {
      preload: path.join(__dirname, "setup", "setup-preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  setupWindow.setMenuBarVisibility(false);
  setupWindow.loadFile(path.join(__dirname, "setup", "setup.html"));
  setupWindow.on("closed", () => { setupWindow = null; });
}

ipcMain.handle("setup:system-info", () => {
  const ramGb = Math.round(os.totalmem() / 1024 ** 3);
  // Nemotron needs room for the model next to everything else; 16 GB is the floor.
  return { ramGb, gpu: "", recommended: ramGb >= 16 ? "nemotron" : "lite" };
});

/** Ask the provider whether a key works. The key goes only to that provider. */
ipcMain.handle("setup:check-key", (_event, provider, key) => checkKey(provider, key));

/** Content packs waiting to be loaded: with one, AI keys become optional. */
ipcMain.handle("setup:packs", () => contentPacks.newPacks(contentPacks.searchFolders(), config).map((p) => p.name));

async function checkKey(provider, key) {
  try {
    const response = provider === "gemini"
      ? await fetch(`https://generativelanguage.googleapis.com/v1beta/models?key=${encodeURIComponent(key)}`)
      : provider === "youtube"
        // One cheap read (1 quota unit) that any working Data API key may make.
        ? await fetch(`https://www.googleapis.com/youtube/v3/videos?part=id&id=dQw4w9WgXcQ&key=${encodeURIComponent(key)}`)
        : await fetch("https://api.groq.com/openai/v1/models", { headers: { Authorization: `Bearer ${key}` } });
    if (response.ok) return { ok: true, message: "Key works." };
    if (response.status === 400 || response.status === 401 || response.status === 403) {
      return { ok: false, message: "That key was rejected. Check it was copied in full." };
    }
    if (response.status === 429) return { ok: true, message: "Key is valid, but its free limit is used up for today." };
    return { ok: false, message: `The provider answered ${response.status}. Try again shortly.` };
  } catch {
    return { ok: false, message: "Could not reach the provider. Check the internet connection." };
  }
}

ipcMain.handle("setup:finish", async (_event, payload) => {
  if (systemLock.available()) {
    // Linux: the lock is saved system-wide, where the student cannot reset it. If this
    // computer already has a lock, the PIN must be that parent PIN.
    const saved = await systemLock.run("set", { pin: String(payload.pin || ""), minutes: payload.minutes });
    if (!saved.ok) return { ok: false, message: saved.message };
  }
  const next = {
    setupDone: true,
    build: payload.build === "nemotron" ? "nemotron" : "lite",
    geminiKeys: aiKeys.keyLists({ geminiKeys: payload.geminiKeys, geminiKey: payload.geminiKey }).gemini,
    groqKeys: aiKeys.keyLists({ groqKeys: payload.groqKeys, groqKey: payload.groqKey }).groq,
    minutes: Math.min(720, Math.max(5, Number(payload.minutes) || 60)),
    pinHash: machineConfig.hashPin(payload.pin),
    jwtSecret: crypto.randomBytes(32).toString("hex"),
  };
  machineConfig.save(next);
  config = machineConfig.load();
  try {
    const url = await startLocalServer();
    createWindow(url);
    startPolling();
    if (setupWindow) setupWindow.close();
    offerContentPacks(url).catch((error) => process.stdout.write(`[packs] ${error.message}\n`));
    return { ok: true };
  } catch (error) {
    return { ok: false, message: `StudySync could not start: ${error.message}` };
  }
});


// ---------------------------------------------------------------- AI keys (Settings page)

/** Masked keys only: the page can tell keys apart but never read one back. */
ipcMain.handle("keys:list", () => ({ ...aiKeys.publicKeys(config), build: config.build || "lite" }));

ipcMain.handle("keys:check", (_event, provider, key) =>
  aiKeys.PROVIDERS.includes(provider) ? checkKey(provider, String(key || "").trim()) : { ok: false, message: "Unknown provider." },
);

/**
 * Change the keys. Needs the parent PIN, because removing the keys is otherwise a way to
 * make the AI parts stop working. The server reads keys only at start, so it restarts
 * on the same port and the page reloads, which keeps the student signed in.
 */
ipcMain.handle("keys:save", async (_event, payload) => {
  if (!config.setupDone) return { ok: false, message: "Finish setup first." };
  if (!machineConfig.verifyPin(String(payload?.pin ?? ""), config.pinHash)) {
    return { ok: false, message: "That parent PIN is not right." };
  }
  const next = aiKeys.applyEdits(config, payload);
  const hasPack = (config.loadedPacks || []).length > 0;
  if ((config.build || "lite") === "lite" && !hasPack && next.gemini.length + next.groq.length === 0) {
    return { ok: false, message: "Keep at least one key: without one the AI parts cannot work." };
  }
  config = { ...config, geminiKeys: next.gemini, groqKeys: next.groq, youtubeKeys: next.youtube };
  delete config.geminiKey;
  delete config.groqKey;
  delete config.youtubeKey;
  machineConfig.save(config);

  setTimeout(async () => {
    try {
      await stopServer();
      const url = await startLocalServer();
      if (mainWindow) mainWindow.loadURL(url);
      appUrl = url;
    } catch (error) {
      dialog.showErrorBox("StudySync could not restart", String(error && error.message ? error.message : error));
    }
  }, 400);
  return {
    ok: true,
    message: `Saved ${next.gemini.length} Gemini, ${next.groq.length} Groq and ${next.youtube.length} YouTube key${next.youtube.length === 1 ? "" : "s"}. Restarting…`,
  };
});
