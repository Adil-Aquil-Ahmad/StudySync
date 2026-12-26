import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import axios from "axios";
import { Lock, Loader2 } from "lucide-react";
import { createDailyQuiz, getLockState } from "../api/studyLock";

function minutes(seconds: number): number {
  return Math.ceil(seconds / 60);
}

/**
 * Tells a locked student what stands between them and an unlocked machine:
 * minutes still to study, then today's quiz. Shown only while the lock holds.
 */
export default function StudyLockBanner() {
  const navigate = useNavigate();
  const [error, setError] = useState<string | null>(null);
  const { data: state } = useQuery({
    queryKey: ["study-lock", "today"],
    queryFn: getLockState,
    refetchInterval: 20_000,
  });

  const quizMutation = useMutation({
    mutationFn: createDailyQuiz,
    onSuccess: (data) => navigate(`/quiz/${data.quiz_id}`),
    onError: (err) =>
      setError(
        axios.isAxiosError(err) && err.response?.data?.detail
          ? String(err.response.data.detail)
          : "Could not create today's quiz. Try again in a moment.",
      ),
  });

  if (!state || !state.should_lock) return null;

  const done = state.required_seconds - state.remaining_seconds;
  const percent = state.required_seconds ? Math.min(100, Math.round((done / state.required_seconds) * 100)) : 0;

  return (
    <div className="border-b border-indigo-100 bg-indigo-50 px-6 py-2.5 text-sm text-indigo-900">
      <div className="flex flex-wrap items-center gap-3">
        <Lock className="h-4 w-4 shrink-0" />
        {state.phase === "quiz" ? (
          <>
            <span>
              Study time done. Score {state.quiz_pass_percent}% or more on today&apos;s quiz to unlock.
            </span>
            <button
              type="button"
              onClick={() => {
                setError(null);
                quizMutation.mutate();
              }}
              disabled={quizMutation.isPending}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {quizMutation.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {quizMutation.isPending ? "Preparing quiz..." : "Take today's quiz"}
            </button>
          </>
        ) : (
          <>
            <span>
              Study {minutes(state.remaining_seconds)} more minute{minutes(state.remaining_seconds) === 1 ? "" : "s"} to
              unlock{state.quiz_required ? ", then pass a short quiz on what you studied" : ""}.
            </span>
            <div className="h-1.5 w-40 overflow-hidden rounded-full bg-indigo-100" aria-label={`${percent}% of today's study time`}>
              <div className="h-full rounded-full bg-indigo-500" style={{ width: `${percent}%` }} />
            </div>
            <span className="text-xs text-indigo-700">
              {minutes(done)} / {minutes(state.required_seconds)} min
            </span>
          </>
        )}
      </div>
      {error && <p className="mt-1 text-xs text-red-700">{error}</p>}
    </div>
  );
}
