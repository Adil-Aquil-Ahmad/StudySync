const $ = (id) => document.getElementById(id);
const build = () => document.querySelector("input[name=build]:checked").value;

window.setup.systemInfo().then((info) => {
  $("sysinfo").textContent = `This PC: ${info.ramGb} GB memory${info.gpu ? `, ${info.gpu}` : ""}.`;
  $(`rec-${info.recommended}`).classList.remove("hidden");
  document.querySelector(`input[name=build][value=${info.recommended}]`).checked = true;
  updateKeysHint();
});

function updateKeysHint() {
  $("keys-hint").textContent = build() === "nemotron"
    ? "Optional with Nemotron: a key is used as a backup when the local model is busy. Gemini: aistudio.google.com/apikey, Groq: console.groq.com/keys."
    : "Add at least one. Both are free: a Gemini key from aistudio.google.com/apikey, a Groq key from console.groq.com/keys.";
}
document.querySelectorAll("input[name=build]").forEach((r) => r.addEventListener("change", updateKeysHint));

document.querySelectorAll("[data-check]").forEach((button) => {
  button.addEventListener("click", async () => {
    const provider = button.dataset.check;
    const status = $(`${provider}-status`);
    const key = $(provider).value.trim();
    if (!key) { status.textContent = "Paste a key first."; status.className = "status bad"; return; }
    status.textContent = "Checking..."; status.className = "status";
    const result = await window.setup.checkKey(provider, key);
    status.textContent = result.message;
    status.className = `status ${result.ok ? "ok" : "bad"}`;
  });
});

$("finish").addEventListener("click", async () => {
  const status = $("finish-status");
  const gemini = $("gemini").value.trim();
  const groq = $("groq").value.trim();
  const pin = $("pin").value;
  const fail = (msg) => { status.textContent = msg; status.className = "status bad"; };

  if (build() === "lite" && !gemini && !groq) return fail("Lite needs at least one AI key.");
  const minutes = Number($("minutes").value);
  if (!Number.isInteger(minutes) || minutes < 5 || minutes > 720) return fail("Minutes per day must be a whole number from 5 to 720.");
  if (pin.length < 4) return fail("The PIN must be at least 4 characters.");
  if (pin !== $("pin2").value) return fail("The two PINs do not match.");

  $("finish").disabled = true;
  status.textContent = "Starting StudySync..."; status.className = "status";
  const result = await window.setup.finish({ build: build(), geminiKey: gemini, groqKey: groq, pin, minutes });
  if (!result.ok) { $("finish").disabled = false; fail(result.message); }
});
