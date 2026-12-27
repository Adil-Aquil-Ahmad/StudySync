const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const Module = require("node:module");

// Load src/config.js with a stand-in for Electron: a keyring that cannot decrypt, as when
// the StudySync guard starts the app outside the desktop session.
function loadConfigModule(dir) {
  const fake = {
    app: { getPath: () => dir },
    safeStorage: {
      isEncryptionAvailable: () => true,
      encryptString: (v) => Buffer.from(`sealed:${v}`),
      decryptString: () => {
        throw new Error("Error while decrypting the ciphertext provided to safeStorage.decryptString.");
      },
    },
  };
  const original = Module._load;
  Module._load = function (request, ...rest) {
    if (request === "electron") return fake;
    return original.call(this, request, ...rest);
  };
  try {
    delete require.cache[require.resolve("../src/config")];
    return require("../src/config");
  } finally {
    Module._load = original;
  }
}

test("a key the keyring cannot read does not stop StudySync starting, and is kept", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "ss-config-"));
  const file = path.join(dir, "studysync-config.json");
  fs.writeFileSync(
    file,
    JSON.stringify({ setupDone: true, geminiKeys: ["enc:c2VhbGVk", "raw:g-plain"], youtubeKeys: ["raw:y1"] }),
  );
  const config = loadConfigModule(dir);

  const loaded = config.load();
  assert.strictEqual(loaded.setupDone, true);
  assert.deepStrictEqual(loaded.geminiKeys, ["g-plain"]);
  assert.deepStrictEqual(loaded.youtubeKeys, ["y1"]);

  // Saving must not throw the unreadable key away.
  config.save(loaded);
  const stored = JSON.parse(fs.readFileSync(file, "utf8"));
  assert.ok(stored.geminiKeys.includes("enc:c2VhbGVk"));
  if (process.platform === "linux") assert.ok(stored.geminiKeys.includes("raw:g-plain"));
});
