import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { Lock } from "lucide-react";
import { getStudyGoal, setStudyGoal } from "../api/studyLock";

const input =
  "w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200";

/** Parent controls for the desktop study lock. Every change after the first needs the parent PIN. */
export default function StudyLockSettings() {
  const queryClient = useQueryClient();
  const { data: goal } = useQuery({ queryKey: ["study-lock", "goal"], queryFn: getStudyGoal });

  const [minutes, setMinutes] = useState(60);
  const [enforced, setEnforced] = useState(false);
  const [requireQuiz, setRequireQuiz] = useState(true);
  const [passPercent, setPassPercent] = useState(60);
  const [currentPin, setCurrentPin] = useState("");
  const [newPin, setNewPin] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (!goal) return;
    setMinutes(goal.required_minutes);
    setEnforced(goal.enforced);
    setRequireQuiz(goal.require_quiz);
    setPassPercent(goal.quiz_pass_percent);
  }, [goal]);

  const save = useMutation({
    mutationFn: () =>
      setStudyGoal({
        required_minutes: minutes,
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
        enforced,
        require_quiz: requireQuiz,
        quiz_pass_percent: passPercent,
        ...(newPin ? { unlock_code: newPin } : {}),
        ...(currentPin ? { current_unlock_code: currentPin } : {}),
      }),
    onSuccess: () => {
      setMessage({ ok: true, text: "Study lock saved." });
      setCurrentPin("");
      setNewPin("");
      queryClient.invalidateQueries({ queryKey: ["study-lock"] });
    },
    onError: (err) =>
      setMessage({
        ok: false,
        text:
          axios.isAxiosError(err) && err.response?.data?.detail
            ? String(err.response.data.detail)
            : "Could not save the study lock.",
      }),
  });

  if (!goal) return null;

  return (
    <div className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm">
      <div className="mb-4 flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50">
          <Lock className="h-5 w-5 text-indigo-600" />
        </div>
        <div>
          <p className="font-semibold text-slate-900">Study lock (for parents)</p>
          <p className="text-sm text-slate-500">
            On the StudySync desktop app, the computer stays locked until today&apos;s study is done.
          </p>
        </div>
      </div>

      <form
        className="grid gap-3 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          setMessage(null);
          save.mutate();
        }}
      >
        <label className="text-sm text-slate-700">
          Study minutes per day
          <input type="number" min={5} max={720} className={input} value={minutes}
                 onChange={(e) => setMinutes(Number(e.target.value))} />
        </label>
        <label className="text-sm text-slate-700">
          Quiz pass mark (%)
          <input type="number" min={10} max={100} className={input} value={passPercent} disabled={!requireQuiz}
                 onChange={(e) => setPassPercent(Number(e.target.value))} />
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={requireQuiz} onChange={(e) => setRequireQuiz(e.target.checked)} />
          Also require a quiz on what was studied
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={enforced} onChange={(e) => setEnforced(e.target.checked)} />
          Lock is on
        </label>
        {goal.has_unlock_code && (
          <label className="text-sm text-slate-700">
            Current parent PIN (needed to save)
            <input type="password" className={input} value={currentPin} autoComplete="off"
                   onChange={(e) => setCurrentPin(e.target.value)} />
          </label>
        )}
        <label className="text-sm text-slate-700">
          {goal.has_unlock_code ? "New parent PIN (optional)" : "Set a parent PIN (at least 4 characters)"}
          <input type="password" className={input} value={newPin} autoComplete="new-password"
                 onChange={(e) => setNewPin(e.target.value)} />
        </label>
        <div className="flex items-center gap-3 sm:col-span-2">
          <button type="submit" disabled={save.isPending}
                  className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60">
            {save.isPending ? "Saving..." : "Save"}
          </button>
          {message && <p className={`text-sm ${message.ok ? "text-emerald-700" : "text-red-700"}`}>{message.text}</p>}
        </div>
      </form>
    </div>
  );
}
