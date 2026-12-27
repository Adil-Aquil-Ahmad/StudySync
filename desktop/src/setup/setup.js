const $ = (id) => document.getElementById(id);
const build = () => document.querySelector("input[name=build]:checked").value;

window.setup.systemInfo().then((info) => {
  $("sysinfo").textContent = `This PC: ${info.ramGb} GB memory${info.gpu ? `, ${info.gpu}` : ""}.`;
  $(`rec-${info.recommended}`).classList.remove("hidden");
  document.querySelector(`input[name=build][value=${info.recommended}]`).checked = true;
  updateKeysHint();
});

let packNames = [];
window.setup.packs().then((names) => {
  packNames = names;
  if (!names.length) return;
  const note = $("pack-note");
  note.textContent = `Content pack found (${names.join(", ")}). It is loaded when setup finishes, and works without AI keys, so keys are optional.`;
  note.classList.remove("hidden");
  updateKeysHint();
});

function updateKeysHint() {
  if (packNames.length) {
    $("keys-hint").textContent = "Optional: a key adds new AI quizzes and the AI mentor. Gemini: aistudio.google.com/apikey, Groq: console.groq.com/keys.";
    return;
  }
  $("keys-hint").textContent = build() === "nemotron"
    ? "Optional with Nemotron: a key is used as a backup when the local model is busy. Gemini: aistudio.google.com/apikey, Groq: console.groq.com/keys."
    : "Add at least one. Both are free: a Gemini key from aistudio.google.com/apikey, a Groq key from console.groq.com/keys.";
}
document.querySelectorAll("input[name=build]").forEach((r) => r.addEventListener("change", updateKeysHint));

const PLACEHOLDER = { gemini: "Google Gemini API key", groq: "Groq API key" };

/** One key input with its own Check button; extra rows can be removed again. */
function addKeyRow(provider, removable) {
  const list = $(`${provider}-list`);
  const wrap = document.createElement("div");
  const row = document.createElement("div");
  row.className = "row";
  const input = document.createElement("input");
  input.type = "password";
  input.autocomplete = "off";
  input.placeholder = PLACEHOLDER[provider];
  input.dataset.provider = provider;
  const check = document.createElement("button");
  check.type = "button";
  check.className = "secondary";
  check.textContent = "Check";
  const status = document.createElement("p");
  status.className = "status";
  check.addEventListener("click", async () => {
    const key = input.value.trim();
    if (!key) { status.textContent = "Paste a key first."; status.className = "status bad"; return; }
    status.textContent = "Checking..."; status.className = "status";
    const result = await window.setup.checkKey(provider, key);
    status.textContent = result.message;
    status.className = `status ${result.ok ? "ok" : "bad"}`;
  });
  row.append(input, check);
  if (removable) {
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "remove";
    remove.title = "Remove this key";
    remove.textContent = "×";
    remove.addEventListener("click", () => wrap.remove());
    row.append(remove);
  }
  wrap.append(row, status);
  list.append(wrap);
  input.focus();
}

for (const provider of ["gemini", "groq"]) addKeyRow(provider, false);
document.querySelectorAll("[data-add]").forEach((button) => {
  button.addEventListener("click", () => addKeyRow(button.dataset.add, true));
});

function keysFor(provider) {
  return [...document.querySelectorAll(`input[data-provider=${provider}]`)]
    .map((input) => input.value.trim())
    .filter(Boolean);
}

$("finish").addEventListener("click", async () => {
  const status = $("finish-status");
  const geminiKeys = keysFor("gemini");
  const groqKeys = keysFor("groq");
  const pin = $("pin").value;
  const fail = (msg) => { status.textContent = msg; status.className = "status bad"; };

  if (build() === "lite" && !packNames.length && !geminiKeys.length && !groqKeys.length) {
    return fail("Lite needs at least one AI key (or a content pack).");
  }
  const minutes = Number($("minutes").value);
  if (!Number.isInteger(minutes) || minutes < 5 || minutes > 720) return fail("Minutes per day must be a whole number from 5 to 720.");
  if (pin.length < 4) return fail("The PIN must be at least 4 characters.");
  if (pin !== $("pin2").value) return fail("The two PINs do not match.");

  $("finish").disabled = true;
  status.textContent = "Starting StudySync..."; status.className = "status";
  const result = await window.setup.finish({ build: build(), geminiKeys, groqKeys, pin, minutes });
  if (!result.ok) { $("finish").disabled = false; fail(result.message); }
});
