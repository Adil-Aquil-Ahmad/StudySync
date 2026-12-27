import { useEffect, useState } from "react";
import { KeyRound, Loader2, Plus, Trash2 } from "lucide-react";

type Provider = "gemini" | "groq" | "youtube";
const PROVIDERS: Provider[] = ["gemini", "groq", "youtube"];

interface MaskedKey {
  id: number;
  masked: string;
}

interface KeyList {
  gemini: MaskedKey[];
  groq: MaskedKey[];
  youtube?: MaskedKey[];
  build: string;
}

type Entry =
  | { kind: "saved"; id: number; masked: string }
  | { kind: "new"; uid: number; key: string; status?: string };

interface DesktopKeysBridge {
  list: () => Promise<KeyList>;
  check: (provider: Provider, key: string) => Promise<{ ok: boolean; message: string }>;
  save: (payload: {
    pin: string;
    gemini: ({ keep: number } | { key: string })[];
    groq: ({ keep: number } | { key: string })[];
    youtube: ({ keep: number } | { key: string })[];
  }) => Promise<{ ok: boolean; message: string }>;
}

declare global {
  interface Window {
    desktopKeys?: DesktopKeysBridge;
  }
}

const LABELS: Record<Provider, { name: string; help: string; placeholder: string }> = {
  gemini: { name: "Google Gemini", help: "aistudio.google.com/apikey", placeholder: "Paste a Gemini API key" },
  groq: { name: "Groq", help: "console.groq.com/keys", placeholder: "Paste a Groq API key" },
  youtube: {
    name: "YouTube (for Videos)",
    help: "console.cloud.google.com → enable \u201cYouTube Data API v3\u201d → Credentials → API key",
    placeholder: "Paste a YouTube Data API key",
  },
};

let nextUid = 1;

/**
 * The desktop app's AI keys. Any number per provider; StudySync tries them in order and
 * moves on when one runs out for the day. Keys are shown masked, and saving needs the
 * parent PIN. Only shown in the desktop app, where the keys live on this computer.
 */
export default function AiKeysSettings() {
  const bridge = typeof window !== "undefined" ? window.desktopKeys : undefined;
  const [entries, setEntries] = useState<Record<Provider, Entry[]> | null>(null);
  const [pin, setPin] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (!bridge) return;
    bridge.list().then((list) =>
      setEntries({
        gemini: list.gemini.map((k) => ({ kind: "saved", id: k.id, masked: k.masked })),
        groq: list.groq.map((k) => ({ kind: "saved", id: k.id, masked: k.masked })),
        youtube: (list.youtube ?? []).map((k) => ({ kind: "saved", id: k.id, masked: k.masked })),
      }),
    );
  }, [bridge]);

  if (!bridge) return null;

  const update = (provider: Provider, change: (list: Entry[]) => Entry[]) =>
    setEntries((current) => (current ? { ...current, [provider]: change(current[provider]) } : current));

  const check = async (provider: Provider, uid: number, key: string) => {
    update(provider, (list) => list.map((e) => (e.kind === "new" && e.uid === uid ? { ...e, status: "Checking…" } : e)));
    const result = await bridge.check(provider, key);
    update(provider, (list) =>
      list.map((e) =>
        e.kind === "new" && e.uid === uid ? { ...e, status: (result.ok ? "✓ " : "✗ ") + result.message } : e,
      ),
    );
  };

  const save = async () => {
    if (!entries) return;
    setSaving(true);
    setMessage(null);
    const payloadFor = (provider: Provider) =>
      entries[provider]
        .map((e) => (e.kind === "saved" ? { keep: e.id } : { key: e.key.trim() }))
        .filter((e) => !("key" in e) || e.key);
    try {
      const result = await bridge.save({
        pin,
        gemini: payloadFor("gemini"),
        groq: payloadFor("groq"),
        youtube: payloadFor("youtube"),
      });
      setMessage({ ok: result.ok, text: result.message });
      if (result.ok) setPin("");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm" data-testid="ai-keys">
      <div className="mb-1 flex items-center gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-50">
          <KeyRound className="h-5 w-5 text-indigo-600" />
        </div>
        <div>
          <p className="font-semibold text-slate-900">AI and YouTube keys</p>
          <p className="text-sm text-slate-500">
            Free keys run out each day. Add several: StudySync moves to the next one, and if every AI key is used up,
            quizzes come from the question bank. The Videos page needs a YouTube key.
          </p>
        </div>
      </div>

      {!entries ? (
        <p className="mt-4 text-sm text-slate-500">Loading…</p>
      ) : (
        <div className="mt-4 space-y-5">
          {PROVIDERS.map((provider) => (
            <div key={provider}>
              <div className="mb-2 flex items-center justify-between">
                <p className="text-sm font-semibold text-slate-800">
                  {LABELS[provider].name}{" "}
                  <span className="font-normal text-slate-400">— free key from {LABELS[provider].help}</span>
                </p>
                <button
                  type="button"
                  aria-label={`Add a ${LABELS[provider].name} key`}
                  onClick={() => update(provider, (list) => [...list, { kind: "new", uid: nextUid++, key: "" }])}
                  className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-50"
                >
                  <Plus className="h-3.5 w-3.5" /> Add key
                </button>
              </div>
              {entries[provider].length === 0 && (
                <p className="text-xs text-slate-400">No {LABELS[provider].name} keys.</p>
              )}
              <ul className="space-y-2">
                {entries[provider].map((entry, index) => (
                  <li key={entry.kind === "saved" ? `s${entry.id}` : `n${entry.uid}`} className="flex flex-col gap-1">
                    <div className="flex items-center gap-2">
                      <span className="w-5 text-right text-xs text-slate-400">{index + 1}.</span>
                      {entry.kind === "saved" ? (
                        <span className="flex-1 rounded-lg bg-slate-50 px-3 py-2 font-mono text-sm text-slate-700">
                          {entry.masked}
                        </span>
                      ) : (
                        <>
                          <input
                            type="password"
                            autoComplete="off"
                            value={entry.key}
                            placeholder={LABELS[provider].placeholder}
                            onChange={(e) =>
                              update(provider, (list) =>
                                list.map((x) =>
                                  x.kind === "new" && x.uid === entry.uid
                                    ? { ...x, key: e.target.value, status: undefined }
                                    : x,
                                ),
                              )
                            }
                            className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
                          />
                          <button
                            type="button"
                            disabled={!entry.key.trim()}
                            onClick={() => check(provider, entry.uid, entry.key.trim())}
                            className="rounded-lg border border-slate-300 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                          >
                            Check
                          </button>
                        </>
                      )}
                      <button
                        type="button"
                        aria-label="Remove this key"
                        onClick={() => update(provider, (list) => list.filter((_, i) => i !== index))}
                        className="rounded p-2 text-slate-400 hover:bg-red-50 hover:text-red-600"
                      >
                        <Trash2 className="h-4 w-4" />
                      </button>
                    </div>
                    {entry.kind === "new" && entry.status && (
                      <p className="pl-7 text-xs text-slate-500">{entry.status}</p>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ))}

          <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">
            <input
              type="password"
              autoComplete="off"
              value={pin}
              onChange={(e) => setPin(e.target.value)}
              placeholder="Parent PIN"
              className="w-40 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="button"
              onClick={save}
              disabled={saving || !pin}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {saving && <Loader2 className="h-4 w-4 animate-spin" />}
              Save keys
            </button>
            <span className="text-xs text-slate-500">StudySync restarts for a moment to use the new keys.</span>
          </div>
          {message && (
            <p
              role="status"
              className={`rounded-lg px-3 py-2 text-sm ${message.ok ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800"}`}
            >
              {message.text}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
