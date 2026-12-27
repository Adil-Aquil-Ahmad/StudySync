const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");
const http = require("node:http");
const { app } = require("electron");
const { keyEnvironment } = require("./keys");

/**
 * Runs the local StudySync server (backend + SQLite) that the Lite and Nemotron builds
 * ship with. Packaged builds run the PyInstaller binary from resources/server; during
 * development the repo's backend runs under its own virtualenv.
 */

let child = null;

function tryPort(port) {
  return new Promise((resolve, reject) => {
    const probe = net.createServer();
    probe.unref();
    probe.on("error", reject);
    probe.listen(port, "127.0.0.1", () => {
      const { port: chosen } = probe.address();
      probe.close(() => resolve(chosen));
    });
  });
}

/**
 * The same port every time when it is free. The page's address includes the port, and
 * the browser keeps the student's sign-in per address: a new port on every start meant
 * signing in again after every restart.
 */
async function freePort(preferred) {
  if (preferred) {
    try {
      return await tryPort(preferred);
    } catch {
      /* taken by something else: fall back to any free port */
    }
  }
  return tryPort(0);
}

function serverCommand() {
  if (app.isPackaged) {
    const exe = process.platform === "win32" ? "studysync-server.exe" : "studysync-server";
    return { command: path.join(process.resourcesPath, "server", exe), args: [], cwd: process.resourcesPath };
  }
  const backend = path.resolve(__dirname, "..", "..", "backend");
  const python = process.platform === "win32"
    ? path.join(backend, ".venv", "Scripts", "python.exe")
    : path.join(backend, ".venv", "bin", "python");
  return { command: python, args: [path.join(backend, "desktop_server.py")], cwd: backend };
}

function staticDir() {
  return app.isPackaged
    ? path.join(process.resourcesPath, "web")
    : path.resolve(__dirname, "..", "..", "frontend", "dist");
}

function waitForHealth(port, timeoutMs = 60_000) {
  const deadline = Date.now() + timeoutMs;
  return new Promise((resolve, reject) => {
    const attempt = () => {
      const req = http.get({ host: "127.0.0.1", port, path: "/__health", timeout: 2000 }, (res) => {
        res.resume();
        if (res.statusCode === 200) return resolve();
        retry();
      });
      req.on("error", retry);
      req.on("timeout", () => req.destroy());
    };
    const retry = () => {
      if (child && child.exitCode !== null) return reject(new Error(`Server exited (code ${child.exitCode}).`));
      if (Date.now() > deadline) return reject(new Error("Server did not start in time."));
      setTimeout(attempt, 400);
    };
    attempt();
  });
}

/** AI settings from the setup wizard, passed to the server as environment variables. */
function aiEnvironment(config) {
  const env = {
    ...keyEnvironment(config),
    LOCAL_LLM_BASE_URL: "",
    PREFER_LOCAL_LLM: "false",
  };
  if (config.build === "nemotron") {
    env.LOCAL_LLM_BASE_URL = config.localBaseUrl || "http://127.0.0.1:11434/v1";
    env.LOCAL_LLM_MODEL = config.localModel || "nemotron-mini";
    env.PREFER_LOCAL_LLM = "true";
  }
  return env;
}

// Only this shell may ask the server to load a content pack: a fresh secret per start,
// never shown to the page (see backend/app/api/routes/packs.py).
let desktopToken = "";

async function startServer(config, log = () => {}) {
  if (child) throw new Error("Server already running.");
  desktopToken = crypto.randomBytes(24).toString("hex");
  const port = await freePort(config.port);
  const dataRoot = path.join(app.getPath("userData"), "data");
  fs.mkdirSync(dataRoot, { recursive: true });
  const dbPath = path.join(dataRoot, "studysync.db").replace(/\\/g, "/");

  const { command, args, cwd } = serverCommand();
  child = spawn(command, args, {
    cwd,
    windowsHide: true,
    env: {
      ...process.env,
      ...aiEnvironment(config),
      DATABASE_URL: `sqlite:///${dbPath}`,
      STUDYSYNC_DATA_DIR: path.join(dataRoot, "files"),
      STUDYSYNC_PORT: String(port),
      // The server exits by itself if this shell is killed (see watch_parent).
      STUDYSYNC_PARENT_PID: String(process.pid),
      STUDYSYNC_STATIC_DIR: staticDir(),
      // A random secret per machine, so tokens from one install mean nothing on another.
      JWT_SECRET_KEY: config.jwtSecret,
      // Every account made on this machine starts with the parent's lock, same PIN.
      STUDYSYNC_DESKTOP_PIN_HASH: config.pinHash || "",
      STUDYSYNC_DEFAULT_MINUTES: String(config.minutes || 60),
      STUDYSYNC_TIMEZONE: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
      STUDYSYNC_DESKTOP_TOKEN: desktopToken,
      CORS_ORIGINS: `["http://127.0.0.1:${port}"]`,
    },
  });
  child.stdout.on("data", (chunk) => log(String(chunk)));
  child.stderr.on("data", (chunk) => log(String(chunk)));
  const started = child;
  child.on("exit", (code) => {
    log(`[studysync] server exited with code ${code}\n`);
    if (child === started) child = null;
  });

  await waitForHealth(port);
  return `http://127.0.0.1:${port}`;
}

/** Stop the server. Resolves once it has exited (or after a few seconds regardless),
 *  so a restart can take the same port again. */
function stopServer() {
  const running = child;
  if (!running) return Promise.resolve();
  child = null;
  return new Promise((resolve) => {
    const timer = setTimeout(resolve, 5000);
    running.once("exit", () => {
      clearTimeout(timer);
      resolve();
    });
    try {
      running.kill();
    } catch {
      clearTimeout(timer);
      resolve();
    }
  });
}

/** POST JSON to the running server as the shell. Resolves { status, body }. */
async function callServer(url, pathname, body) {
  const response = await fetch(new URL(pathname, url), {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-StudySync-Desktop": desktopToken },
    body: JSON.stringify(body),
  });
  let data = null;
  try {
    data = await response.json();
  } catch {
    // no body
  }
  return { status: response.status, body: data };
}

module.exports = { startServer, stopServer, aiEnvironment, callServer };
