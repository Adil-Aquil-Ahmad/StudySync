import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { getAttempt, getQuiz, submitAttempt, type AttemptResult, type TopicCompletionPrompt } from "../api/quiz";
import { updateTopicProgress } from "../api/syllabus";
import { useStudySession } from "../contexts/StudySessionContext";
import QuizResultsView from "../components/QuizResultsView";

export default function QuizTake() {
  const { quizId } = useParams<{ quizId: string }>();
  const id = Number(quizId);
  const queryClient = useQueryClient();
  const { logActivity } = useStudySession();
  const startedAtRef = useRef(Date.now());
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [result, setResult] = useState<AttemptResult | null>(null);
  const [pendingPrompts, setPendingPrompts] = useState<TopicCompletionPrompt[]>([]);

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
    onSuccess: (data) => {
      setResult(data);
      setPendingPrompts(data.eligible_for_completion);
      logActivity({
        type: "quiz",
        title: quiz?.title ?? "Quiz",
        reference_id: String(id),
        score: data.score,
        duration_seconds: Math.round((Date.now() - startedAtRef.current) / 1000),
      });
    },
  });

  const completeTopicMutation = useMutation({
    mutationFn: (topicId: number) => updateTopicProgress(topicId, "completed"),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["syllabus", "me"] });
      queryClient.invalidateQueries({ queryKey: ["goals", "me"] });
      setPendingPrompts((prev) => prev.slice(1));
    },
  });

  const hasPendingGrading = result ? result.results.some((r) => r.pending_review) : false;

  const { data: polledAttempt } = useQuery({
    queryKey: ["quiz-attempt", result?.attempt_id],
    queryFn: () => getAttempt(result!.attempt_id),
    enabled: hasPendingGrading,
    refetchInterval: 3000,
  });

  useEffect(() => {
    if (!polledAttempt) return;
    setResult(polledAttempt);
    if (polledAttempt.eligible_for_completion.length > 0) {
      setPendingPrompts((prev) => (prev.length > 0 ? prev : polledAttempt.eligible_for_completion));
    }
  }, [polledAttempt]);

  if (isLoading) return <div className="p-8 text-slate-500">Loading quiz...</div>;
  if (isError || !quiz) return <div className="p-8 text-red-600">Could not load quiz.</div>;

  if (result) {
    return (
      <div className="mx-auto max-w-2xl p-8">
        <h1 className="mb-2 text-2xl font-bold text-slate-900">Results</h1>
        <p className="mb-1 text-lg text-slate-700">
          Score: <span className="font-bold text-indigo-600">{result.score}%</span>
        </p>
        {hasPendingGrading && (
          <p className="mb-4 flex items-center gap-1.5 text-sm text-slate-500">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Grading your written answers — score will update automatically.
          </p>
        )}
        <div className="mt-4">
          <QuizResultsView result={result} />
        </div>

        {pendingPrompts.length > 0 && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
            <div className="w-full max-w-sm rounded-2xl bg-white p-6 shadow-xl">
              <p className="mb-4 text-sm text-slate-700">
                You scored {result.score}% — mark{" "}
                <span className="font-semibold">{pendingPrompts[0].title}</span> as completed?
              </p>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setPendingPrompts((prev) => prev.slice(1))}
                  className="rounded-lg px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100"
                >
                  Not yet
                </button>
                <button
                  type="button"
                  onClick={() => completeTopicMutation.mutate(pendingPrompts[0].topic_id)}
                  disabled={completeTopicMutation.isPending}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  Mark completed
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl p-8">
      <h1 className="mb-4 text-2xl font-bold text-slate-900">{quiz.title}</h1>
      {quiz.difficulty_reason && (
        <div className="-mt-2 mb-4 rounded-lg border border-indigo-100 bg-indigo-50 px-3 py-2 text-sm text-indigo-900">
          <p>{quiz.difficulty_reason}</p>
          {quiz.target_mix && (
            <p className="mt-0.5 text-xs text-indigo-700">
              {quiz.target_mix.easy} easy · {quiz.target_mix.medium} medium · {quiz.target_mix.hard} hard
            </p>
          )}
        </div>
      )}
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
