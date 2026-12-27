const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { searchFolders, findPacks, newPacks, describe } = require("../src/packs");

function tree() {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "packs-"));
  fs.mkdirSync(path.join(home, "Downloads"));
  return home;
}

test("packs are found in Downloads, home and on USB sticks, once each", () => {
  const home = tree();
  const usb = fs.mkdtempSync(path.join(os.tmpdir(), "usb-"));
  fs.writeFileSync(path.join(home, "Downloads", "class6.studysync-pack"), "pack-bytes");
  fs.writeFileSync(path.join(usb, "class6.studysync-pack"), "pack-bytes"); // the same pack, copied
  fs.writeFileSync(path.join(home, "notes.pdf"), "x");
  fs.writeFileSync(path.join(home, "maths.studysync-pack"), "other");

  const found = findPacks(searchFolders({ home, user: "nobody-here", extra: [usb] }));
  assert.deepStrictEqual(found.map((p) => p.name).sort(), ["class6.studysync-pack", "maths.studysync-pack"]);
});

test("a loaded or declined pack is not offered again", () => {
  const home = tree();
  fs.writeFileSync(path.join(home, "a.studysync-pack"), "aaaa");
  fs.writeFileSync(path.join(home, "b.studysync-pack"), "bb");
  const folders = [home];
  const [a] = findPacks(folders).filter((p) => p.name.startsWith("a"));
  assert.deepStrictEqual(newPacks(folders, { loadedPacks: [a.key] }).map((p) => p.name), ["b.studysync-pack"]);
  assert.deepStrictEqual(newPacks(folders, { loadedPacks: [a.key], declinedPacks: ["b.studysync-pack:2"] }), []);
});

test("a missing folder is not an error", () => {
  assert.deepStrictEqual(findPacks(["/definitely/not/here"]), []);
});

test("the dialog summary names the account, books and counts", () => {
  const text = describe({
    account: { email: "kid@example.com" },
    books: [{ name: "Curiosity", chapters: 12 }],
    counts: { bank_questions: 900, quizzes: 12, papers: 8, concepts: 60 },
  });
  assert.match(text, /kid@example.com/);
  assert.match(text, /Curiosity \(12 chapters\)/);
  assert.match(text, /900 question-bank questions, 12 quizzes, 8 question papers/);
});
