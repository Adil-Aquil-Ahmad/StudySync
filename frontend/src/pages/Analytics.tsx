import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { BarChart3, AlertTriangle, ArrowRight } from "lucide-react";
import { getMyAnalytics, type TopicAnalytics } from "../api/analytics";
import { listMyAttempts } from "../api/quiz";

function TopicRow({ topic }: { topic: TopicAnalytics }) {
  const barColor =
    topic.classification === "weak"
      ? "bg-red-500"
      : topic.classification === "strong"
        ? "bg-emerald-500"
        : "bg-slate-300";

  return (
    <div className="flex items-center gap-3 py-2">
      <div className="w-40 truncate text-sm font-medium">{topic.topic_title}</div>
      <div className="h-2 flex-1 rounded-full bg-slate-100">
        <div className={`h-2 rounded-full ${barColor}`} style={{ width: `${topic.accuracy_percent}%` }} />
      </div>
      <div className="w-24 text-right text-sm text-slate-600">
        {topic.classification === "insufficient_data" ? "No data yet" : `${topic.accuracy_percent}%`}
        {topic.classification === "weak" && " ⚠️"}
      </div>
    </div>
  );
}

export default function Analytics() {
  const { data, isLoading, isError } = useQuery({ queryKey: ["analytics", "me"], queryFn: getMyAnalytics });
  const { data: attempts } = useQuery({ queryKey: ["quizzes", "attempts", "me"], queryFn: listMyAttempts });

  if (isLoading) return <div className="p-8 text-slate-500">Loading analytics...</div>;
  if (isError || !data) return <div className="p-8 text-red-600">Could not load analytics.</div>;

  if (data.topics.length === 0) {
    return (
      <div className="p-8 text-slate-600">
        No quiz attempts yet. Take a quiz to see your topic-wise performance here.
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-2xl p-8">
      <div className="mb-6 flex items-center gap-2">
        <BarChart3 className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Performance Analytics</h1>
      </div>

      {data.weak_topics.length > 0 && (
        <div className="mb-6 rounded-2xl border border-red-100 bg-red-50 p-4">
          <h2 className="mb-2 flex items-center gap-1.5 font-semibold text-red-800">
            <AlertTriangle className="h-4 w-4" />
            Needs attention
          </h2>
          {data.weak_topics.map((t) => (
            <TopicRow key={t.topic_id} topic={t} />
          ))}
        </div>
      )}

      <div className="mb-6 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
        <h2 className="mb-2 font-semibold text-slate-900">All topics</h2>
        {data.topics.map((t) => (
          <TopicRow key={t.topic_id} topic={t} />
        ))}
      </div>

      {attempts && attempts.length > 0 && (
        <div className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
          <h2 className="mb-2 font-semibold text-slate-900">Recent attempts</h2>
          <p className="mb-3 text-xs text-slate-500">Review your answers for revision.</p>
          <ul className="space-y-2">
            {attempts.map((attempt) => (
              <li key={attempt.id}>
                <Link
                  to={`/quiz/attempts/${attempt.id}`}
                  className="flex items-center justify-between rounded-xl border border-slate-100 px-3 py-2 text-sm transition-colors hover:border-indigo-200"
                >
                  <span className="text-slate-700">{attempt.quiz_title}</span>
                  <span className="flex items-center gap-2">
                    {attempt.score !== null && (
                      <span className="font-semibold text-indigo-600">{attempt.score}%</span>
                    )}
                    <ArrowRight className="h-4 w-4 text-indigo-600" />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
