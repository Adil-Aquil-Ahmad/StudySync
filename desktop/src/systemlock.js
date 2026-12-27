const fs = require("node:fs");
const os = require("node:os");
const { execFile } = require("node:child_process");

/**
 * The Linux system-wide study lock. The parent PIN, the daily minutes and today's
 * parent override live in root-owned files that the student's account can read but
 * not change, so deleting the app's settings folder no longer resets the lock. They
 * are changed only through the studysync-lockctl helper (run with pkexec), which
 * checks the parent PIN itself.
 */
const PATHS = {
  lock: "/etc/studysync/lock.json",
  override: "/var/lib/studysync/override.json",
  helper: "/opt/StudySync/resources/linux/studysync-lockctl",
};

// Settings the system lock owns: never taken from (or written to) the user's file.
const SYSTEM_FIELDS = ["pinHash", "minutes", "overrideDay", "systemLock"];

function readJson(file) {
  try {
    return JSON.parse(fs.readFileSync(file, "utf8"));
  } catch {
    return null;
  }
}

/** Installed on Linux with the helper: the system lock is how the lock is kept. */
function available(platform = process.platform, exists = fs.existsSync) {
  return platform === "linux" && exists(PATHS.helper);
}

/** The user's config with the system lock laid over it, if this account is a student. */
function merge(config, lock, overrides, user) {
  if (!lock || !lock.pinHash || !Array.isArray(lock.students) || !lock.students.includes(user)) return config;
  const merged = { ...config, setupDone: true, pinHash: lock.pinHash, minutes: lock.minutes, systemLock: true };
  const day = overrides && overrides[user];
  if (day) merged.overrideDay = day;
  else delete merged.overrideDay;
  return merged;
}

function apply(config, user = os.userInfo().username) {
  if (!available()) return config;
  return merge(config, readJson(PATHS.lock), readJson(PATHS.override), user);
}

/** What goes into the user's own file: everything except what the system lock owns. */
function strip(config) {
  if (!config.systemLock) return config;
  const own = { ...config };
  for (const field of SYSTEM_FIELDS) delete own[field];
  return own;
}

/** Run the helper: "set" ({pin, minutes, newPin?}) or "override" ({pin}). */
function run(command, payload) {
  return new Promise((resolve) => {
    const child = execFile("pkexec", [PATHS.helper, command], { timeout: 120000 }, (error, stdout) => {
      try {
        const answer = JSON.parse(String(stdout).trim().split("\n").pop());
        resolve({ ok: Boolean(answer.ok), message: String(answer.message || "") });
      } catch {
        resolve({ ok: false, message: error ? `Could not save the study lock (${error.code ?? error.message}).` : "No answer from the lock helper." });
      }
    });
    child.stdin.end(JSON.stringify(payload));
  });
}

module.exports = { PATHS, available, merge, apply, strip, run };
