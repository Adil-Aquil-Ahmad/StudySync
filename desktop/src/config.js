const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { app, safeStorage } = require("electron");
const systemLock = require("./systemlock");

/**
 * The machine's StudySync settings, kept in the user's app-data folder - never in the
 * installer, so every student brings their own AI keys.
 *
 * API keys are encrypted with the OS keychain (DPAPI) on Windows. On Linux they are kept
 * in this file, readable only by the account (mode 600): the desktop keyring cannot be
 * reached when the StudySync guard starts the app outside the desktop session, and a
 * key that cannot be read there crashed the start-up. The
 * parent PIN is stored only as a salted scrypt hash; it unlocks the screen offline,
 * when the server cannot be asked.
 */

const FILE = () => path.join(app.getPath("userData"), "studysync-config.json");
const SECRET_FIELDS = ["geminiKey", "groqKey"];
// Any number of keys per provider; each one is encrypted on its own.
const SECRET_LISTS = ["geminiKeys", "groqKeys", "youtubeKeys"];
// Encrypted keys this run could not read (keyring unreachable): kept as they are, so
// saving does not throw them away, and used again once they can be read.
const UNREADABLE = Symbol("unreadable");

function useKeychain() {
  return process.platform !== "linux" && safeStorage.isEncryptionAvailable();
}

function encrypt(value) {
  if (!value) return "";
  if (useKeychain()) {
    return "enc:" + safeStorage.encryptString(value).toString("base64");
  }
  return "raw:" + value;
}

/** The key, or null when it is encrypted and the keychain cannot be reached now. Never
 *  throws: an unreadable key must not stop StudySync (and its lock) from starting. */
function decrypt(value) {
  if (!value) return "";
  if (value.startsWith("enc:")) {
    try {
      return safeStorage.decryptString(Buffer.from(value.slice(4), "base64"));
    } catch (error) {
      process.stdout.write(`[config] a saved key could not be read now (${error.message}); skipping it\n`);
      return null;
    }
  }
  if (value.startsWith("raw:")) return value.slice(4);
  return value;
}

function load() {
  let stored = {};
  try {
    stored = JSON.parse(fs.readFileSync(FILE(), "utf8"));
  } catch {
    // No settings of their own (new account, or the folder was deleted): a student
    // account on a locked Linux machine is still locked.
    return systemLock.apply({ setupDone: false });
  }
  const config = { ...stored };
  const unreadable = {};
  for (const field of SECRET_FIELDS) {
    const value = decrypt(stored[field]);
    if (value === null) unreadable[field] = [stored[field]];
    config[field] = value || "";
  }
  for (const field of SECRET_LISTS) {
    const raw = Array.isArray(stored[field]) ? stored[field] : [];
    const values = raw.map(decrypt);
    unreadable[field] = [...(unreadable[field] || []), ...raw.filter((_v, i) => values[i] === null)];
    config[field] = values.filter(Boolean);
  }
  // Configs from before multiple keys: fold the single keys into the lists.
  const { keyLists } = require("./keys");
  const lists = keyLists(config);
  config.geminiKeys = lists.gemini;
  config.groqKeys = lists.groq;
  delete config.geminiKey;
  delete config.groqKey;
  const result = systemLock.apply(config);
  Object.defineProperty(result, UNREADABLE, { value: unreadable, enumerable: false });
  return result;
}

function save(config) {
  const stored = systemLock.strip({ ...config });
  for (const field of SECRET_FIELDS) {
    if (config[field]) stored[field] = encrypt(config[field]);
    else delete stored[field];
  }
  const unreadable = config[UNREADABLE] || {};
  for (const field of SECRET_LISTS) {
    const legacy = field === "geminiKeys" ? unreadable.geminiKey : field === "groqKeys" ? unreadable.groqKey : null;
    stored[field] = [...(config[field] || []).map(encrypt), ...(unreadable[field] || []), ...(legacy || [])];
  }
  fs.mkdirSync(path.dirname(FILE()), { recursive: true });
  fs.writeFileSync(FILE(), JSON.stringify(stored, null, 2), { mode: 0o600 });
}

function hashPin(pin) {
  const salt = crypto.randomBytes(16);
  const hash = crypto.scryptSync(String(pin), salt, 32);
  return `scrypt:${salt.toString("hex")}:${hash.toString("hex")}`;
}

function verifyPin(pin, stored) {
  if (!stored || !stored.startsWith("scrypt:")) return false;
  const [, saltHex, hashHex] = stored.split(":");
  const expected = Buffer.from(hashHex, "hex");
  const actual = crypto.scryptSync(String(pin ?? ""), Buffer.from(saltHex, "hex"), expected.length);
  return crypto.timingSafeEqual(expected, actual);
}

module.exports = { load, save, hashPin, verifyPin };
