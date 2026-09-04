import { useQuery } from "@tanstack/react-query";
import { getMyAnalytics, type TopicAnalytics } from "../api/analytics";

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

  if (isLoading) return <div className="p-8">Loading analytics...</div>;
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
      <h1 className="mb-6 text-2xl font-semibold">Performance Analytics</h1>

      {data.weak_topics.length > 0 && (
        <div className="mb-6 rounded-lg border border-red-200 bg-red-50 p-4">
          <h2 className="mb-2 font-medium text-red-800">Needs attention</h2>
          {data.weak_topics.map((t) => (
            <TopicRow key={t.topic_id} topic={t} />
          ))}
        </div>
      )}

      <div className="rounded-lg border bg-white p-4 shadow-sm">
        <h2 className="mb-2 font-medium">All topics</h2>
        {data.topics.map((t) => (
          <TopicRow key={t.topic_id} topic={t} />
        ))}
      </div>
    </div>
  );
}
