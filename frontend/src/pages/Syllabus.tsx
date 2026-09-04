import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { getMySyllabus, updateTopicProgress, type TopicStatus } from "../api/syllabus";

const STATUS_LABEL: Record<TopicStatus, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  completed: "Completed",
};

const STATUS_COLOR: Record<TopicStatus, string> = {
  not_started: "bg-slate-100 text-slate-600",
  in_progress: "bg-amber-100 text-amber-700",
  completed: "bg-emerald-100 text-emerald-700",
};

export default function Syllabus() {
  const queryClient = useQueryClient();
  const { data, isLoading, isError } = useQuery({
    queryKey: ["syllabus", "me"],
    queryFn: getMySyllabus,
  });

  const mutation = useMutation({
    mutationFn: ({ topicId, status }: { topicId: number; status: TopicStatus }) =>
      updateTopicProgress(topicId, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["syllabus", "me"] });
    },
  });

  if (isLoading) return <div className="p-8">Loading syllabus...</div>;
  if (isError || !data)
    return (
      <div className="p-8 text-red-600">
        Could not load syllabus. Make sure your enrollment has subjects assigned.
      </div>
    );

  return (
    <div className="mx-auto max-w-3xl p-8">
      <div className="mb-6">
        <h1 className="text-2xl font-semibold">Syllabus</h1>
        <div className="mt-2 h-2 w-full rounded-full bg-slate-200">
          <div
            className="h-2 rounded-full bg-slate-900"
            style={{ width: `${data.overall_completion_percent}%` }}
          />
        </div>
        <p className="mt-1 text-sm text-slate-600">{data.overall_completion_percent}% complete overall</p>
      </div>

      <div className="space-y-6">
        {data.subjects.map((subject) => (
          <div key={subject.id} className="rounded-lg border bg-white p-4 shadow-sm">
            <h2 className="mb-3 font-medium">
              {subject.name} <span className="text-sm text-slate-500">({subject.code})</span>
            </h2>
            <ul className="space-y-2">
              {subject.topics.map((topic) => (
                <li key={topic.id} className="flex items-center justify-between gap-4">
                  <div>
                    <p className="text-sm font-medium">{topic.title}</p>
                    {topic.description && <p className="text-xs text-slate-500">{topic.description}</p>}
                  </div>
                  <select
                    id={`topic-status-${topic.id}`}
                    name={`topic-status-${topic.id}`}
                    aria-label={`Status for ${topic.title}`}
                    className={`rounded px-2 py-1 text-xs font-medium ${STATUS_COLOR[topic.status]}`}
                    value={topic.status}
                    onChange={(e) =>
                      mutation.mutate({ topicId: topic.id, status: e.target.value as TopicStatus })
                    }
                  >
                    {(Object.keys(STATUS_LABEL) as TopicStatus[]).map((status) => (
                      <option key={status} value={status}>
                        {STATUS_LABEL[status]}
                      </option>
                    ))}
                  </select>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </div>
  );
}
