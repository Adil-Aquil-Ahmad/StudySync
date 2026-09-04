import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Target, Plus } from "lucide-react";
import { listMyGoals, createGoal } from "../api/syllabus";

export default function Goals() {
  const queryClient = useQueryClient();
  const [description, setDescription] = useState("");
  const [targetDate, setTargetDate] = useState("");

  const { data: goals, isLoading } = useQuery({ queryKey: ["goals", "me"], queryFn: listMyGoals });

  const mutation = useMutation({
    mutationFn: () => createGoal(description, targetDate),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["goals", "me"] });
      setDescription("");
      setTargetDate("");
    },
  });

  return (
    <div className="mx-auto max-w-2xl p-8">
      <div className="mb-6 flex items-center gap-2">
        <Target className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Goals</h1>
      </div>

      <form
        className="mb-6 flex flex-col gap-3 rounded-2xl border border-slate-100 bg-white p-4 shadow-sm sm:flex-row"
        onSubmit={(e) => {
          e.preventDefault();
          if (description.trim() && targetDate) mutation.mutate();
        }}
      >
        <input
          id="goal-description"
          name="goal-description"
          className="flex-1 rounded-lg border border-slate-200 px-3 py-2 text-sm"
          placeholder="e.g. Master Deadlock detection before mid-sem"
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
