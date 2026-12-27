// Content packs: a file made on a stronger computer holding an account's books, question
// bank, quizzes, papers and concept maps (see backend/app/services/pack_service.py).
// Copying one into Downloads, the home folder or a USB stick is enough: StudySync finds
// it at start and offers to load it, so a weak PC never has to do that work itself.
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");

const SUFFIX = ".studysync-pack";

/** Where a parent is likely to put the file. USB sticks mount under /media/<user>/<label>
 *  on Linux Mint and Ubuntu, and /run/media/<user>/<label> on some other systems. */
function searchFolders({ home = os.homedir(), downloads = path.join(home, "Downloads"), user = os.userInfo().username, extra = [] } = {}) {
  const folders = [downloads, home, path.join(home, "Desktop"), ...extra];
  for (const root of [path.join("/media", user), path.join("/run/media", user)]) {
    for (const drive of listDir(root)) folders.push(path.join(root, drive));
  }
  return [...new Set(folders)];
}

function listDir(folder) {
  try {
    return fs.readdirSync(folder);
  } catch {
    return [];
  }
}

/** Every pack directly inside the folders (not deeper: a home folder can be huge). */
function findPacks(folders) {
  const found = [];
  const seen = new Set();
  for (const folder of folders) {
    for (const name of listDir(folder)) {
      if (!name.endsWith(SUFFIX)) continue;
      const file = path.join(folder, name);
      try {
        const stat = fs.statSync(file);
        if (!stat.isFile()) continue;
        const key = packKey(name, stat);
        if (seen.has(key)) continue; // the same file copied to two places
        seen.add(key);
        found.push({ file, key, name, size: stat.size });
      } catch {
        // unreadable: skip it
      }
    }
  }
  return found;
}

/** Identifies one pack across copies, so a loaded pack is not offered again. */
function packKey(name, stat) {
  return `${name}:${stat.size}`;
}

/** The packs not yet loaded or declined on this machine. */
function newPacks(folders, config) {
  const handled = new Set([...(config.loadedPacks || []), ...(config.declinedPacks || [])]);
  return findPacks(folders).filter((pack) => !handled.has(pack.key));
}

/** A readable summary of a pack's manifest for the confirmation dialog. */
function describe(manifest) {
  const books = (manifest.books || []).map((b) => `• ${b.name} (${b.chapters} chapters)`).join("\n");
  const c = manifest.counts || {};
  const lines = [
    manifest.account?.email ? `Account: ${manifest.account.email}` : "",
    books,
    `${c.bank_questions || 0} question-bank questions, ${c.quizzes || 0} quizzes, ${c.papers || 0} question papers, ${c.concepts || 0} concept-map ideas.`,
  ];
  return lines.filter(Boolean).join("\n\n");
}

module.exports = { SUFFIX, searchFolders, findPacks, newPacks, packKey, describe };
