import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { BookOpen, Upload } from "lucide-react";
import { getMySyllabus, updateTopicProgress, type Topic, type TopicStatus } from "../api/syllabus";
import SyllabusImportPanel from "../components/SyllabusImportPanel";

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

function groupByModule(topics: Topic[]): { module: string | null; topics: Topic[] }[] {
  const groups: { module: string | null; topics: Topic[] }[] = [];
  for (const topic of topics) {
    const last = groups[groups.length - 1];
    if (last && last.module === topic.module) {
      last.topics.push(topic);
    } else {
      groups.push({ module: topic.module, topics: [topic] });
    }
  }
  return groups;
}

export default function Syllabus() {
  const queryClient = useQueryClient();
  const [showImport, setShowImport] = useState(false);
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

  if (isLoading) return <div className="p-8 text-slate-500">Loading syllabus...</div>;
  if (isError || !data)
    return (
      <div className="p-8 text-red-600">
        Could not load syllabus. Make sure your enrollment has subjects assigned.
      </div>
    );

  return (
    <div className="mx-auto max-w-3xl p-8">
      <div className="mb-6 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <BookOpen className="h-6 w-6 text-indigo-600" />
          <h1 className="text-2xl font-bold text-slate-900">Syllabus</h1>
        </div>
        <button
          data-tour="import-syllabus"
          onClick={() => setShowImport(true)}
          className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-semibold text-white hover:bg-indigo-700"
        >
          <Upload className="h-4 w-4" />
          Import Syllabus
        </button>
      </div>

      {showImport && <SyllabusImportPanel onClose={() => setShowImport(false)} />}

      <div className="mb-6 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
        <div className="h-2 w-full rounded-full bg-slate-100">
          <div
            className="h-2 rounded-full bg-indigo-600"
            style={{ width: `${data.overall_completion_percent}%` }}
          />
        </div>
        <p className="mt-1 text-sm text-slate-600">{data.overall_completion_percent}% complete overall</p>
      </div>

      <div className="space-y-6">
        {data.subjects.map((subject) => (
          <div key={subject.id} className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
            <h2 className="mb-3 font-semibold text-slate-900">
              {subject.name} <span className="text-sm font-normal text-slate-500">({subject.code})</span>
            </h2>
            <div className="space-y-4">
              {groupByModule(subject.topics).map((group, groupIndex) => (
                <div key={groupIndex}>
                  {group.module && (
                    <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-indigo-500">
                      {group.module}
                    </p>
                  )}
                  <ul className="space-y-2">
                    {group.topics.map((topic) => (
                      <li key={topic.id} className="flex items-center justify-between gap-4">
                        <div>
                          <p className="text-sm font-medium">{topic.title}</p>
                          {topic.description && (
                            <p className="text-xs text-slate-500">{topic.description}</p>
                          )}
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
        ))}
      </div>
    </div>
  );
}
