const test = require("node:test");
const assert = require("node:assert");
const { keyLists, maskKey, publicKeys, applyEdits, keyEnvironment } = require("../src/keys");

test("old single-key configs become lists", () => {
  assert.deepStrictEqual(keyLists({ geminiKey: "g-old", groqKey: "" }), { gemini: ["g-old"], groq: [], youtube: [] });
  assert.deepStrictEqual(
    keyLists({ geminiKeys: ["g1", "g2"], geminiKey: "g1", groqKeys: [" q1 ", "", "q1"] }),
    { gemini: ["g1", "g2"], groq: ["q1"], youtube: [] },
  );
});

test("the settings page only ever sees masked keys", () => {
  const shown = publicKeys({ geminiKeys: ["AIzaSyABCDEFGHIJKL9Qk2"], groqKeys: ["gsk_1234567890abcd"] });
  assert.deepStrictEqual(shown.gemini, [{ id: 0, masked: "AIza…9Qk2" }]);
  assert.strictEqual(JSON.stringify(shown).includes("ABCDEFGH"), false);
  assert.strictEqual(maskKey("short"), "••••");
});

test("edits keep, reorder, remove and add keys", () => {
  const config = { geminiKeys: ["g1", "g2", "g3"], groqKeys: ["q1"] };
  const next = applyEdits(config, {
    gemini: [{ keep: 2 }, { key: "g4" }, { keep: 0 }],
    groq: [],
  });
  assert.deepStrictEqual(next, { gemini: ["g3", "g4", "g1"], groq: [], youtube: [] });
});

test("bad entries are dropped instead of breaking the list", () => {
  const next = applyEdits({ geminiKeys: ["g1"] }, {
    gemini: [{ keep: 9 }, { key: "  " }, { key: "has space" }, { key: "a,b" }, null, { keep: 0 }],
    groq: [{ key: "q1" }, { key: "q1" }],
  });
  assert.deepStrictEqual(next, { gemini: ["g1"], groq: ["q1"], youtube: [] });
});

test("the server gets every key in order", () => {
  const env = keyEnvironment({ geminiKeys: ["g1", "g2"], groqKeys: ["q1"] });
  assert.strictEqual(env.GEMINI_API_KEYS, "g1,g2");
  assert.strictEqual(env.GROQ_API_KEYS, "q1");
  assert.strictEqual(env.GEMINI_API_KEY, "");
});

test("YouTube keys are kept and passed to the server like the AI keys", () => {
  const next = applyEdits({ youtubeKeys: ["y1"] }, { youtube: [{ keep: 0 }, { key: "y2" }] });
  assert.deepStrictEqual(next.youtube, ["y1", "y2"]);
  assert.strictEqual(keyEnvironment({ youtubeKeys: next.youtube }).YOUTUBE_API_KEYS, "y1,y2");
});
