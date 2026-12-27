const test = require("node:test");
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { execFileSync, spawnSync } = require("node:child_process");
const systemLock = require("../src/systemlock");

const HELPER = path.join(__dirname, "..", "build", "linux", "studysync-lockctl");
const LOCK = { pinHash: "scrypt:aa:bb", minutes: 45, students: ["kid"] };

// Same as config.hashPin (which needs Electron to load).
function hashPin(pin) {
  const salt = crypto.randomBytes(16);
  return `scrypt:${salt.toString("hex")}:${crypto.scryptSync(pin, salt, 32).toString("hex")}`;
}

test("a student account takes the PIN, minutes and override from the system lock", () => {
  const own = { setupDone: false, pinHash: "mine", minutes: 5, overrideDay: "2027-01-05", geminiKeys: ["k"] };
  const merged = systemLock.merge(own, LOCK, { kid: "2027-01-04" }, "kid");
  assert.equal(merged.setupDone, true);
  assert.equal(merged.pinHash, "scrypt:aa:bb");
  assert.equal(merged.minutes, 45);
  assert.equal(merged.overrideDay, "2027-01-04"); // a forged day in the user's file is ignored
  assert.deepEqual(merged.geminiKeys, ["k"]);
  assert.equal(systemLock.merge(own, LOCK, {}, "kid").overrideDay, undefined);
});

test("other accounts and machines without a lock keep their own settings", () => {
  const own = { setupDone: true, pinHash: "mine" };
  assert.deepEqual(systemLock.merge(own, LOCK, {}, "parent"), own);
  assert.deepEqual(systemLock.merge(own, null, null, "kid"), own);
  assert.equal(systemLock.available("darwin", () => true), false);
  assert.equal(systemLock.available("linux", () => false), false);
  assert.equal(systemLock.available("linux", () => true), true);
});

test("the user's file never stores what the system lock owns", () => {
  const merged = systemLock.merge({ jwtSecret: "s", build: "lite" }, LOCK, { kid: "2027-01-04" }, "kid");
  assert.deepEqual(systemLock.strip(merged), { jwtSecret: "s", build: "lite", setupDone: true });
  assert.deepEqual(systemLock.strip({ pinHash: "x" }), { pinHash: "x" });
});

const pythonHasScrypt = spawnSync("python3", ["-c", "import hashlib; hashlib.scrypt"]).status === 0;

test("the lock helper sets the lock, demands the PIN to change it, and records overrides", { skip: !pythonHasScrypt }, () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "lockctl-"));
  const env = { ...process.env, STUDYSYNC_LOCK_DIR: path.join(dir, "etc"), STUDYSYNC_STATE_DIR: path.join(dir, "var") };
  delete env.PKEXEC_UID;
  const user = os.userInfo().username;
  const run = (cmd, payload) => {
    const r = spawnSync("python3", ["-I", HELPER, cmd], { input: JSON.stringify(payload), env, encoding: "utf8" });
    return { code: r.status, ...JSON.parse(r.stdout.trim()) };
  };
  const lockFile = path.join(dir, "etc", "lock.json");

  // First setup: anyone at the computer may create the lock.
  assert.equal(run("set", { pin: "05111409", minutes: 90 }).ok, true);
  let lock = JSON.parse(fs.readFileSync(lockFile, "utf8"));
  assert.deepEqual([lock.minutes, lock.students], [90, [user]]);

  // A PIN hashed by the app (Node) is understood by the helper (Python) and back.
  const fromApp = hashPin("05111409");
  fs.writeFileSync(lockFile, JSON.stringify({ ...lock, pinHash: fromApp }));
  assert.equal(run("override", { pin: "05111409" }).ok, true);
  const overrides = JSON.parse(fs.readFileSync(path.join(dir, "var", "override.json"), "utf8"));
  assert.equal(overrides[user], new Date().toLocaleDateString("en-CA"));

  // Without the right PIN nothing changes: no new PIN, no new minutes, no override.
  const wrong = run("set", { pin: "0000", minutes: 5, newPin: "1111" });
  assert.deepEqual([wrong.ok, wrong.code], [false, 1]);
  assert.equal(run("override", { pin: "9999" }).ok, false);
  lock = JSON.parse(fs.readFileSync(lockFile, "utf8"));
  assert.deepEqual([lock.pinHash, lock.minutes], [fromApp, 90]);

  // The right PIN can change it; the new PIN hash is one the app can check.
  assert.equal(run("set", { pin: "05111409", minutes: 30, newPin: "2468" }).ok, true);
  lock = JSON.parse(fs.readFileSync(lockFile, "utf8"));
  const [, salt, hash] = lock.pinHash.split(":");
  assert.equal(crypto.scryptSync("2468", Buffer.from(salt, "hex"), 32).toString("hex"), hash);
  assert.equal(lock.minutes, 30);
  fs.rmSync(dir, { recursive: true, force: true });
});
