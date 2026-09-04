import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { listQuizzes } from "../api/quiz";

export default function Quiz() {
  const { data, isLoading, isError } = useQuery({ queryKey: ["quizzes"], queryFn: listQuizzes });

  if (isLoading) return <div className="p-8">Loading quizzes...</div>;
  if (isError || !data) return <div className="p-8 text-red-600">Could not load quizzes.</div>;

  return (
    <div className="mx-auto max-w-2xl p-8">
      <h1 className="mb-4 text-2xl font-semibold">Quizzes</h1>
      <ul className="space-y-2">
        {data.map((quiz) => (
          <li key={quiz.id} className="rounded-lg border bg-white p-4 shadow-sm">
            <Link to={`/quiz/${quiz.id}`} className="font-medium text-slate-900 underline">
              {quiz.title}
            </Link>
            <span className="ml-2 text-xs uppercase text-slate-500">{quiz.type.replace("_", " ")}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
