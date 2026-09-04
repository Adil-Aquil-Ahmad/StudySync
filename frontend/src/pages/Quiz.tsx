import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { FileText, ArrowRight } from "lucide-react";
import { listQuizzes } from "../api/quiz";

export default function Quiz() {
  const { data, isLoading, isError } = useQuery({ queryKey: ["quizzes"], queryFn: listQuizzes });

  if (isLoading) return <div className="p-8 text-slate-500">Loading quizzes...</div>;
  if (isError || !data) return <div className="p-8 text-red-600">Could not load quizzes.</div>;

  return (
    <div className="mx-auto max-w-2xl p-8">
      <div className="mb-6 flex items-center gap-2">
        <FileText className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Quizzes</h1>
      </div>
      <ul className="space-y-3">
        {data.map((quiz) => (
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
              <ArrowRight className="h-4 w-4 text-indigo-600" />
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
