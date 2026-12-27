import { useEffect, useRef, useState } from "react";
import { Lock, ShieldAlert } from "lucide-react";
import { unlockWithParentCode } from "../api/studyLock";
import { useStudyLock } from "../hooks/useStudyLock";
import { registerParentGate, type ParentGateReason } from "../lib/parentGate";

/**
 * The way out of the study lock.
 *
 * Pressing Escape in the desktop shell opens this. The code is checked against the
 * backend first so the override is recorded for the parent, and against the shell's
 * local copy if the backend cannot be reached - an escape hatch that only works
 * online is no escape hatch at all.
 */
export default function StudyLockOverride() {
  // Mounts the poll responder. Without this the shell asks for the lock state and
  // nothing ever answers, so the lock silently never engages.
  useStudyLock();

  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<ParentGateReason>("unlock");
  // Set when another part of the app is waiting on the code (logging out, say).
  const resolverRef = useRef<((approved: boolean) => void) | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    registerParentGate((nextReason, resolve) => {
      resolverRef.current = resolve;
      setReason(nextReason);
      setCode("");
      setError(null);
      setOpen(true);
    });
  }, []);

  useEffect(() => {
    const bridge = window.studyLock;
    if (!bridge) return;
    bridge.onOverrideRequested?.(() => {
      resolverRef.current = null;
      setReason("unlock");
      setCode("");
      setError(null);
      setOpen(true);
    });
    bridge.onOverrideBlocked?.((msRemaining) => {
      setOpen(true);
      setError(`Too many attempts. Try again in ${Math.ceil(msRemaining / 1000)}s.`);
    });
  }, []);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  /** The backend is preferred but must never be able to hang the dialog: if it has
   *  not answered quickly, fall through to the shell's own check. Being locked out
   *  with a spinner is the worst possible outcome here. */
  const BACKEND_TIMEOUT_MS = 4000;

  async function submit() {
    const bridge = window.studyLock;
    if (!bridge || busy) return;
    setBusy(true);
    setError(null);

    let releasedByBackend = false;
    try {
      await Promise.race([
        unlockWithParentCode(code),
        new Promise((_resolve, reject) =>
          setTimeout(() => reject(new Error("backend timeout")), BACKEND_TIMEOUT_MS),
        ),
      ]);
      releasedByBackend = true;
    } catch {
      // Wrong code, unreachable backend, or too slow - the shell decides below.
    }

    if (releasedByBackend) {
      approve();
      setBusy(false);
      return;
    }

    try {
      const result = await bridge.verifyOverride!(code);
      if (result.ok) {
        approve();
      } else {
        setError(result.reason);
      }
    } catch {
      setError("Could not verify that code.");
    } finally {
      setBusy(false);
    }
  }

  function approve() {
    // Only release the screen when the code was asked for to unlock it; approving a
    // logout must not quietly unlock the machine as a side effect.
    if (reason === "unlock") window.studyLock?.releaseLock("parent code", code);
    resolverRef.current?.(true);
    resolverRef.current = null;
    setOpen(false);
  }

  function dismiss() {
    resolverRef.current?.(false);
    resolverRef.current = null;
    setOpen(false);
  }

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-slate-900/70 p-4">
      <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-2xl">
        <div className="mb-3 flex items-center gap-2">
          <Lock className="h-5 w-5 text-indigo-600" />
          <h2 className="text-base font-bold text-slate-900">
            {reason === "logout" ? "Parent code required to log out" : "Parent override"}
          </h2>
        </div>
        <p className="mb-4 text-sm text-slate-500">
          {reason === "logout"
            ? "Only a parent can sign out of StudySync. Enter the override code to continue."
            : "Today's study goal has not been reached. Enter the override code to close StudySync early."}
        </p>

        <input
          ref={inputRef}
          type="password"
          inputMode="numeric"
          autoComplete="off"
          value={code}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") submit();
            if (e.key === "Escape") dismiss();
          }}
          placeholder="Override code"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-center text-lg tracking-widest focus:outline-none focus:ring-2 focus:ring-indigo-200"
        />

        {error && (
          <p className="mt-2 flex items-center gap-1.5 text-sm text-rose-600">
            <ShieldAlert className="h-4 w-4 shrink-0" /> {error}
          </p>
        )}

        <div className="mt-4 flex gap-2">
          <button
            type="button"
            onClick={submit}
            disabled={busy || !code.trim()}
            className="flex-1 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {busy ? "Checking…" : "Unlock"}
          </button>
          <button
            type="button"
            onClick={dismiss}
            className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            {reason === "logout" ? "Cancel" : "Keep studying"}
          </button>
        </div>

        <p className="mt-3 text-center text-xs text-slate-400">
          Overrides are recorded and shown to your parent.
        </p>
      </div>
    </div>
  );
}
