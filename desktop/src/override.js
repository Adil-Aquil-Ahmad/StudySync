const crypto = require("node:crypto");

/**
 * Local escape hatch for the study lock.
 *
 * The backend unlock endpoint is the primary route, but it is useless exactly when
 * an escape matters most - when the machine is offline or the server is down. So the
 * shell keeps its own override that works with no network at all.
 *
 * Stored as a hash, not plaintext: the source of this app ships to the machine the
 * child uses, and a readable password in a source file is no password at all. Set
 * STUDYSYNC_OVERRIDE_HASH (sha256 hex) to change it without touching the code.
 */
const DEFAULT_OVERRIDE_HASH = "8b1c8803ecabdf00aea5b9c2d2069155e138d76966f8b2bbcb3c259ded57b967";

function overrideHash() {
  return (process.env.STUDYSYNC_OVERRIDE_HASH || DEFAULT_OVERRIDE_HASH).trim().toLowerCase();
}

function hashCode(code) {
  return crypto.createHash("sha256").update(String(code ?? "").trim()).digest("hex");
}

/** Constant-time compare so the check cannot be probed character by character. */
function verifyOverrideCode(code) {
  const expected = Buffer.from(overrideHash(), "utf8");
  const actual = Buffer.from(hashCode(code), "utf8");
  if (expected.length !== actual.length) return false;
  return crypto.timingSafeEqual(expected, actual);
}

module.exports = { verifyOverrideCode, hashCode, DEFAULT_OVERRIDE_HASH };
