import { CheckCircle2, XCircle, HelpCircle } from "lucide-react";
import type { AttemptResult } from "../api/quiz";

export default function QuizResultsView({ result }: { result: AttemptResult }) {
  return (
    <ul className="space-y-3">
      {result.results.map((r) => (
        <li key={r.question_id} className="rounded-xl border border-slate-100 bg-white p-4 shadow-sm">
          <div className="mb-2 flex items-start gap-2">
            {r.pending_review ? (
              <HelpCircle className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
            ) : r.is_correct ? (
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-500" />
            ) : (
              <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-500" />
            )}
            <p className="text-sm font-medium text-slate-800">{r.question_text}</p>
          </div>
          <p className="ml-6 text-sm text-slate-600">
            Your answer: <span className="font-medium text-slate-800">{r.student_answer}</span>
          </p>
          {!r.pending_review && !r.is_correct && r.correct_answer && (
            <p className="ml-6 text-sm text-slate-600">
              Correct answer: <span className="font-medium text-emerald-700">{r.correct_answer}</span>
            </p>
          )}
          <p className="ml-6 mt-1 text-xs text-slate-400">
            {r.pending_review
              ? "Grading in progress..."
              : r.is_correct
                ? "Correct"
                : r.awarded_fraction !== null && r.awarded_fraction > 0
                  ? `Partially correct (${Math.round(r.awarded_fraction * 100)}%)`
                  : "Incorrect"}
          </p>
        </li>
      ))}
    </ul>
  );
}
