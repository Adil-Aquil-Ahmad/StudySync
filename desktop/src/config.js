const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { app, safeStorage } = require("electron");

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
    return { setupDone: false };
  }
  const config = { ...stored };
  for (const field of SECRET_FIELDS) config[field] = decrypt(stored[field]);
  return config;
}

function save(config) {
  const stored = { ...config };
  for (const field of SECRET_FIELDS) stored[field] = encrypt(config[field]);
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
