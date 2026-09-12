import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Target, Plus } from "lucide-react";
import { listMyGoals, createGoal, getMySyllabus } from "../api/syllabus";
import { flattenTopics } from "../utils/topics";

export default function Goals() {
  const queryClient = useQueryClient();
  const [description, setDescription] = useState("");
  const [targetDate, setTargetDate] = useState("");
  const [selectedTopicIds, setSelectedTopicIds] = useState<number[]>([]);
  const [formError, setFormError] = useState<string | null>(null);

  const { data: goals, isLoading } = useQuery({ queryKey: ["goals", "me"], queryFn: listMyGoals });
  const { data: syllabus } = useQuery({ queryKey: ["syllabus", "me"], queryFn: getMySyllabus });
  const topics = flattenTopics(syllabus);
  const selectedTopics = topics.filter((t) => selectedTopicIds.includes(t.id));

  function toggleTopic(topicId: number) {
    setSelectedTopicIds((prev) =>
      prev.includes(topicId) ? prev.filter((id) => id !== topicId) : [...prev, topicId]
    );
  }

  function resolveDescription(): string {
    if (description.trim()) return description.trim();
    if (selectedTopics.length > 0) return `Study: ${selectedTopics.map((t) => t.title).join(", ")}`;
    return "";
  }

  const mutation = useMutation({
    mutationFn: (finalDescription: string) => createGoal(finalDescription, targetDate, selectedTopicIds),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["goals", "me"] });
      setDescription("");
      setTargetDate("");
      setSelectedTopicIds([]);
      setFormError(null);
    },
  });

  return (
    <div className="mx-auto max-w-2xl p-8">
      <div className="mb-6 flex items-center gap-2">
        <Target className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Goals</h1>
      </div>

      <form
        className="mb-6 flex flex-col gap-3 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm"
        onSubmit={(e) => {
          e.preventDefault();
          if (selectedTopicIds.length === 0) {
            setFormError("Select at least one topic for this goal.");
            return;
          }
          if (!targetDate) {
            setFormError("Pick a target date.");
            return;
          }
          setFormError(null);
          mutation.mutate(resolveDescription());
        }}
      >
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            id="goal-description"
            name="goal-description"
            className="flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm"
            placeholder="Description (optional — auto-filled from selected topics)"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
          <input
            id="goal-target-date"
            name="goal-target-date"
            type="date"
            className="rounded-lg border border-slate-200 px-3 py-2 text-sm"
            value={targetDate}
            onChange={(e) => setTargetDate(e.target.value)}
          />
          <button
            type="submit"
            className="flex items-center justify-center gap-1 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            disabled={mutation.isPending}
          >
            <Plus className="h-4 w-4" />
            Add
          </button>
        </div>

        {topics.length > 0 ? (
          <div>
            <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-400">
              Link topics (required)
            </p>
            <div className="flex flex-wrap gap-2">
              {topics.map((topic) => {
                const selected = selectedTopicIds.includes(topic.id);
                return (
                  <button
                    key={topic.id}
                    type="button"
                    onClick={() => toggleTopic(topic.id)}
                    className={`rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                      selected
                        ? "border-indigo-400 bg-indigo-50 text-indigo-700"
                        : "border-slate-200 text-slate-600 hover:border-indigo-200"
                    }`}
                  >
                    {topic.title}
                  </button>
                );
              })}
            </div>
          </div>
        ) : (
          <p className="text-sm text-slate-500">Import a syllabus first to link topics to a goal.</p>
        )}

        {formError && <p className="text-sm text-red-600">{formError}</p>}
      </form>

      {isLoading ? (
        <p className="text-sm text-slate-500">Loading goals...</p>
      ) : !goals || goals.length === 0 ? (
        <p className="text-sm text-slate-500">No goals yet — add one above.</p>
      ) : (
        <ul className="space-y-3">
          {goals.map((goal) => (
            <li
              key={goal.id}
              className="flex items-center justify-between rounded-xl border border-slate-100 bg-white p-4 shadow-sm"
            >
              <div>
                <p className="font-medium text-slate-900">{goal.description}</p>
                <p className="text-xs text-slate-500">Target: {goal.target_date}</p>
                {goal.topics.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {goal.topics.map((topic) => (
                      <span
                        key={topic.id}
                        className="rounded-full bg-slate-50 px-2.5 py-0.5 text-xs text-slate-600"
                      >
                        {topic.title}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <span
                className={`rounded-full px-3 py-1 text-xs font-medium ${
                  goal.status === "completed" ? "bg-emerald-100 text-emerald-700" : "bg-indigo-50 text-indigo-700"
                }`}
              >
                {goal.status}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
