import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import axios from "axios";
import { FileText, ArrowRight, Sparkles } from "lucide-react";
import { generateQuiz, listQuizzes, listMyAttempts, type AttemptSummary } from "../api/quiz";
import { getMySyllabus } from "../api/syllabus";
import { flattenTopics, getRecommendedTopics } from "../utils/topics";

export default function Quiz() {
  const navigate = useNavigate();
  const [topicId, setTopicId] = useState<string>("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const { data, isLoading, isError } = useQuery({ queryKey: ["quizzes"], queryFn: listQuizzes });
  const { data: attempts } = useQuery({ queryKey: ["quizzes", "attempts", "me"], queryFn: listMyAttempts });
  const { data: syllabus } = useQuery({ queryKey: ["syllabus", "me"], queryFn: getMySyllabus });
  const topics = flattenTopics(syllabus);
  const recommended = getRecommendedTopics(topics);
  const recommendedIds = new Set(recommended.map((t) => t.id));
  const remaining = topics.filter((t) => !recommendedIds.has(t.id));

  const latestAttemptByQuiz = new Map<number, AttemptSummary>();
  for (const attempt of attempts ?? []) {
    if (!latestAttemptByQuiz.has(attempt.quiz_id)) {
      latestAttemptByQuiz.set(attempt.quiz_id, attempt);
    }
  }

  const mutation = useMutation({
    mutationFn: () => generateQuiz(Number(topicId)),
    onSuccess: (quiz) => {
      setErrorMessage(null);
      navigate(`/quiz/${quiz.id}`);
    },
    onError: (error) => {
      if (axios.isAxiosError(error) && error.response?.data?.detail) {
        setErrorMessage(error.response.data.detail as string);
      } else {
        setErrorMessage("Something went wrong generating that quiz.");
      }
    },
  });

  if (isLoading) return <div className="p-8 text-slate-500">Loading quizzes...</div>;
  if (isError || !data) return <div className="p-8 text-red-600">Could not load quizzes.</div>;

  return (
    <div className="mx-auto max-w-2xl p-8">
      <div className="mb-6 flex items-center gap-2">
        <FileText className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Quizzes</h1>
      </div>

      <form
        className="mb-6 flex flex-col gap-3 rounded-2xl border border-slate-100 bg-white p-4 sm:flex-row"
        onSubmit={(e) => {
          e.preventDefault();
          if (topicId) mutation.mutate();
        }}
      >
        <select
          id="quiz-topic"
          name="quiz-topic"
          className="flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          value={topicId}
          onChange={(e) => setTopicId(e.target.value)}
        >
          <option value="">Select a topic to generate a quiz</option>
          {recommended.length > 0 && (
            <optgroup label="Recommended">
              {recommended.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.subjectName} — {t.title}
                </option>
              ))}
            </optgroup>
          )}
          {remaining.length > 0 && (
            <optgroup label="All topics">
              {remaining.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.subjectName} — {t.title}
                  {t.status === "completed" ? " (completed)" : ""}
                </option>
              ))}
            </optgroup>
          )}
        </select>
        <button
          type="submit"
          className="flex shrink-0 items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          disabled={mutation.isPending || !topicId}
        >
          <Sparkles className="h-4 w-4" />
          {mutation.isPending ? "Generating..." : "Generate Quiz"}
        </button>
      </form>

      {errorMessage && (
        <div className="mb-6 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">
          {errorMessage}
          <button
            type="button"
            onClick={() => mutation.mutate()}
            className="ml-3 font-semibold underline hover:no-underline"
          >
            Retry
          </button>
        </div>
      )}

      <ul className="space-y-3">
        {data.map((quiz) => {
          const attempt = latestAttemptByQuiz.get(quiz.id);
          return (
            <li key={quiz.id}>
              <Link
                to={`/quiz/${quiz.id}`}
                className="flex items-center justify-between rounded-2xl border border-slate-100 bg-white p-4 shadow-sm transition-colors hover:border-indigo-200"
              >
                <div>
                  <p className="font-semibold text-slate-900">{quiz.title}</p>
                  <span className="text-xs uppercase tracking-wide text-slate-500">
                    {quiz.type.replace("_", " ")}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  {attempt && attempt.score !== null && (
                    <span
                      className={`rounded-full px-3 py-1 text-xs font-semibold ${
                        attempt.score >= 80
                          ? "bg-emerald-50 text-emerald-700"
                          : attempt.score >= 50
                            ? "bg-amber-50 text-amber-700"
                            : "bg-red-50 text-red-700"
                      }`}
                    >
                      Score: {attempt.score}%
                    </span>
                  )}
                  <span className="text-sm font-medium text-indigo-600">
                    {attempt ? "Retake" : "Start"}
                  </span>
                  <ArrowRight className="h-4 w-4 text-indigo-600" />
                </div>
              </Link>
            </li>
          );
        })}
      </ul>
      {data.length === 0 && <p className="text-sm text-slate-500">No quizzes yet — generate one above.</p>}
    </div>
  );
}
