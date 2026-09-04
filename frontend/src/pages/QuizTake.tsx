import { useState } from "react";
import { useParams } from "react-router-dom";
import { useQuery, useMutation } from "@tanstack/react-query";
import { CheckCircle2, XCircle, HelpCircle } from "lucide-react";
import { getQuiz, submitAttempt, type AttemptResult } from "../api/quiz";

export default function QuizTake() {
  const { quizId } = useParams<{ quizId: string }>();
  const id = Number(quizId);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<AttemptResult | null>(null);

  const { data: quiz, isLoading, isError } = useQuery({
    queryKey: ["quiz", id],
    queryFn: () => getQuiz(id),
    enabled: !Number.isNaN(id),
  });

  const mutation = useMutation({
    mutationFn: () =>
      submitAttempt(
        id,
        Object.entries(answers).map(([questionId, answer]) => ({
          question_id: Number(questionId),
          answer,
        })),
      ),
    onSuccess: (data) => setResult(data),
  });

  if (isLoading) return <div className="p-8 text-slate-500">Loading quiz...</div>;
  if (isError || !quiz) return <div className="p-8 text-red-600">Could not load quiz.</div>;

  if (result) {
    return (
      <div className="mx-auto max-w-2xl p-8">
        <h1 className="mb-2 text-2xl font-bold text-slate-900">Results</h1>
        <p className="mb-4 text-lg text-slate-700">
          Score: <span className="font-bold text-indigo-600">{result.score}%</span>
        </p>
        <ul className="space-y-2">
          {result.results.map((r) => (
            <li
              key={r.question_id}
              className="flex items-center gap-2 rounded-xl border border-slate-100 bg-white p-3 text-sm shadow-sm"
            >
              {r.is_correct === null ? (
                <HelpCircle className="h-4 w-4 shrink-0 text-slate-400" />
              ) : r.is_correct ? (
                <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-500" />
              ) : (
                <XCircle className="h-4 w-4 shrink-0 text-red-500" />
              )}
              {r.is_correct === null
                ? "Pending manual review"
                : r.is_correct
                  ? "Correct"
                  : `Incorrect (correct answer: ${r.correct_answer})`}
            </li>
          ))}
        </ul>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl p-8">
      <h1 className="mb-4 text-2xl font-bold text-slate-900">{quiz.title}</h1>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          mutation.mutate();
        }}
      >
        {quiz.questions.map((q) => (
          <div key={q.id} className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
            <p className="mb-2 text-sm font-medium text-slate-800">{q.text}</p>
            {q.type === "mcq" && q.options ? (
              <div className="space-y-1">
                {q.options.map((opt) => (
                  <label key={opt} className="flex items-center gap-2 text-sm text-slate-700">
                    <input
                      type="radio"
                      name={`q-${q.id}`}
                      value={opt}
                      checked={answers[q.id] === opt}
                      onChange={() => setAnswers((prev) => ({ ...prev, [q.id]: opt }))}
                      className="accent-indigo-600"
                    />
                    {opt}
                  </label>
                ))}
              </div>
            ) : (
              <input
                id={`q-${q.id}`}
                name={`q-${q.id}`}
                type={q.type === "numerical" ? "number" : "text"}
                className="w-full rounded-lg border border-slate-200 px-2 py-1 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
                value={answers[q.id] ?? ""}
                onChange={(e) => setAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))}
              />
            )}
          </div>
        ))}
        <button
          type="submit"
          className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? "Submitting..." : "Submit"}
        </button>
      </form>
    </div>
  );
}
