const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { app, safeStorage } = require("electron");
const systemLock = require("./systemlock");

/**
 * The machine's StudySync settings, kept in the user's app-data folder - never in the
 * installer, so every student brings their own AI keys.
 *
 * API keys are encrypted with the OS keychain (DPAPI on Windows) when available. The
 * parent PIN is stored only as a salted scrypt hash; it unlocks the screen offline,
 * when the server cannot be asked.
 */

const FILE = () => path.join(app.getPath("userData"), "studysync-config.json");
const SECRET_FIELDS = ["geminiKey", "groqKey"];
// Any number of keys per provider; each one is encrypted on its own.
const SECRET_LISTS = ["geminiKeys", "groqKeys"];

function encrypt(value) {
  if (!value) return "";
  if (safeStorage.isEncryptionAvailable()) {
    return "enc:" + safeStorage.encryptString(value).toString("base64");
  }
  return "raw:" + value;
}

function decrypt(value) {
  if (!value) return "";
  if (value.startsWith("enc:")) return safeStorage.decryptString(Buffer.from(value.slice(4), "base64"));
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
  for (const field of SECRET_FIELDS) config[field] = decrypt(stored[field]);
  for (const field of SECRET_LISTS) {
    config[field] = Array.isArray(stored[field]) ? stored[field].map(decrypt).filter(Boolean) : [];
  }
  // Configs from before multiple keys: fold the single keys into the lists.
  const { keyLists } = require("./keys");
  const lists = keyLists(config);
  config.geminiKeys = lists.gemini;
  config.groqKeys = lists.groq;
  delete config.geminiKey;
  delete config.groqKey;
  return systemLock.apply(config);
}

function save(config) {
  const stored = systemLock.strip({ ...config });
  for (const field of SECRET_FIELDS) {
    if (config[field]) stored[field] = encrypt(config[field]);
    else delete stored[field];
  }
  for (const field of SECRET_LISTS) stored[field] = (config[field] || []).map(encrypt);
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
