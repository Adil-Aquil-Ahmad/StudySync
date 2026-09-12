import { useParams, Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, FileText } from "lucide-react";
import { getAttempt } from "../api/quiz";
import QuizResultsView from "../components/QuizResultsView";

export default function QuizAttemptReview() {
  const { attemptId } = useParams<{ attemptId: string }>();
  const id = Number(attemptId);

  const {
    data: result,
    isLoading,
    isError,
  } = useQuery({
    queryKey: ["quiz-attempt", id],
    queryFn: () => getAttempt(id),
    enabled: !Number.isNaN(id),
  });

  if (isLoading) return <div className="p-8 text-slate-500">Loading attempt...</div>;
  if (isError || !result) return <div className="p-8 text-red-600">Could not load this attempt.</div>;

  return (
    <div className="mx-auto max-w-2xl p-8">
      <Link to="/analytics" className="mb-4 flex items-center gap-1 text-sm font-medium text-indigo-600">
        <ArrowLeft className="h-4 w-4" /> Back to performance
      </Link>
      <div className="mb-6 flex items-center gap-2">
        <FileText className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Attempt Review</h1>
      </div>
      <p className="mb-4 text-lg text-slate-700">
        Score: <span className="font-bold text-indigo-600">{result.score}%</span>
      </p>
      <QuizResultsView result={result} />
    </div>
  );
}
