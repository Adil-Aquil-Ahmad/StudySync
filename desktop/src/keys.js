/**
 * The machine's keys: any number of Gemini and Groq keys, tried in order, and YouTube
 * Data API keys for the Videos page.
 *
 * Free keys run out daily, so a parent can add several and the server moves on to the
 * next one when one is used up. Plain functions with no Electron dependency, so the
 * rules are unit-tested directly.
 */

const PROVIDERS = ["gemini", "groq", "youtube"];
/** The providers that answer AI requests (YouTube only searches videos). */
const AI_PROVIDERS = ["gemini", "groq"];

function clean(list) {
  const seen = new Set();
  const out = [];
  for (const raw of Array.isArray(list) ? list : []) {
    const key = String(raw ?? "").trim();
    if (key && !seen.has(key) && !/[\s,]/.test(key)) {
      seen.add(key);
      out.push(key);
    }
  }
  return out;
}

/** The key lists from a stored config, upgrading the old one-key-each fields. */
function keyLists(config = {}) {
  return {
    gemini: clean([...(config.geminiKeys || []), config.geminiKey]),
    groq: clean([...(config.groqKeys || []), config.groqKey]),
    youtube: clean([...(config.youtubeKeys || []), config.youtubeKey]),
  };
}

/** "AIza…9Qk2": enough to tell keys apart, never enough to use one. */
function maskKey(key) {
  const value = String(key || "");
  if (value.length <= 8) return "••••";
  return `${value.slice(0, 4)}…${value.slice(-4)}`;
}

/** What the settings page may see: masked keys and their positions. */
function publicKeys(config) {
  const lists = keyLists(config);
  return Object.fromEntries(
    PROVIDERS.map((p) => [p, lists[p].map((key, index) => ({ id: index, masked: maskKey(key) }))]),
  );
}

/**
 * Apply the settings page's edit. Each entry either keeps an existing key by its
 * position ({ keep: 2 }) or adds a new one ({ key: "..." }), in the order wanted. The
 * page never sees the full keys, so it can only refer to existing ones this way.
 */
function applyEdits(config, edits) {
  const current = keyLists(config);
  const next = {};
  for (const provider of PROVIDERS) {
    const wanted = Array.isArray(edits?.[provider]) ? edits[provider] : [];
    next[provider] = clean(
      wanted.map((entry) => {
        if (entry && Number.isInteger(entry.keep)) return current[provider][entry.keep];
        if (entry && typeof entry.key === "string") return entry.key;
        return "";
      }),
    );
  }
  return next;
}

/** Environment for the server: every key, in order. */
function keyEnvironment(config) {
  const lists = keyLists(config);
  return {
    GEMINI_API_KEY: "",
    GEMINI_API_KEY_2: "",
    GEMINI_API_KEY_3: "",
    GEMINI_API_KEYS: lists.gemini.join(","),
    GROQ_API_KEY: "",
    GROQ_API_KEYS: lists.groq.join(","),
    YOUTUBE_API_KEY: "",
    YOUTUBE_API_KEYS: lists.youtube.join(","),
  };
}

module.exports = { keyLists, maskKey, publicKeys, applyEdits, keyEnvironment, PROVIDERS, AI_PROVIDERS };
