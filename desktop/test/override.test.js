/** Node's built-in test runner: the override is plain crypto, no Electron needed. */
const test = require("node:test");
const assert = require("node:assert");
const { verifyOverrideCode, hashCode, DEFAULT_OVERRIDE_HASH } = require("../src/override");

test("the configured override code unlocks", () => {
  assert.strictEqual(verifyOverrideCode("05112005"), true);
});

test("surrounding whitespace is forgiven", () => {
  assert.strictEqual(verifyOverrideCode("  05112005  "), true);
});

test("a wrong code is refused", () => {
  assert.strictEqual(verifyOverrideCode("05112006"), false);
  assert.strictEqual(verifyOverrideCode("00000000"), false);
});

test("empty, null and undefined are refused", () => {
  for (const value of ["", null, undefined, "   "]) {
    assert.strictEqual(verifyOverrideCode(value), false, `${value} must not unlock`);
  }
});

test("a prefix of the real code is refused", () => {
  assert.strictEqual(verifyOverrideCode("0511"), false);
  assert.strictEqual(verifyOverrideCode("051120050"), false);
});

test("the plaintext code is not present in the source", () => {
  const source = require("node:fs").readFileSync(require.resolve("../src/override"), "utf8");
  assert.ok(!source.includes("05112005"), "the code must be stored hashed, never in the clear");
});

test("the shipped hash is the sha256 of the configured code", () => {
  assert.strictEqual(hashCode("05112005"), DEFAULT_OVERRIDE_HASH);
});

test("the code can be changed by configuration without editing source", () => {
  const original = process.env.STUDYSYNC_OVERRIDE_HASH;
  process.env.STUDYSYNC_OVERRIDE_HASH = hashCode("different-code");
  try {
    assert.strictEqual(verifyOverrideCode("different-code"), true);
    assert.strictEqual(verifyOverrideCode("05112005"), false);
  } finally {
    if (original === undefined) delete process.env.STUDYSYNC_OVERRIDE_HASH;
    else process.env.STUDYSYNC_OVERRIDE_HASH = original;
  }
});
