import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { getMe } from "../api/students";
import { getMySyllabus } from "../api/syllabus";
import { getMyAnalytics } from "../api/analytics";
import { listMyAttempts } from "../api/quiz";

export default function Dashboard() {
  const profile = useQuery({ queryKey: ["students", "me"], queryFn: getMe });
  const syllabus = useQuery({ queryKey: ["syllabus", "me"], queryFn: getMySyllabus });
  const analytics = useQuery({ queryKey: ["analytics", "me"], queryFn: getMyAnalytics });
  const attempts = useQuery({ queryKey: ["quizzes", "attempts", "me"], queryFn: listMyAttempts });

  if (profile.isLoading || syllabus.isLoading || analytics.isLoading) {
    return <div className="p-8">Loading dashboard...</div>;
  }
  if (profile.isError || !profile.data) {
    return <div className="p-8 text-red-600">Could not load your profile.</div>;
  }

  const enrollment = profile.data.enrollments.find((e) => e.active);
  const weakTopics = analytics.data?.weak_topics ?? [];
  const strongTopics = analytics.data?.strong_topics ?? [];
  const recommendation = weakTopics[0];

  return (
    <div className="mx-auto max-w-3xl p-8">
      <div className="mb-6 rounded-lg bg-slate-900 p-6 text-white">
        <h1 className="text-xl font-semibold">Good to see you, {profile.data.name}</h1>
        {enrollment && (
          <p className="text-sm text-slate-300">
            {enrollment.course} · Semester {enrollment.semester}
          </p>
        )}
        {syllabus.data && (
          <div className="mt-4">
            <div className="h-2 w-full rounded-full bg-slate-700">
              <div
                className="h-2 rounded-full bg-white"
                style={{ width: `${syllabus.data.overall_completion_percent}%` }}
              />
            </div>
            <p className="mt-1 text-xs text-slate-300">
              {syllabus.data.overall_completion_percent}% syllabus complete
            </p>
          </div>
        )}
      </div>

      <div className="mb-6 grid grid-cols-2 gap-4">
        <div className="rounded-lg border bg-white p-4 shadow-sm">
          <h2 className="mb-2 text-sm font-medium text-emerald-700">Strong topics</h2>
          {strongTopics.length === 0 ? (
            <p className="text-sm text-slate-500">No data yet</p>
          ) : (
            <ul className="space-y-1 text-sm">
              {strongTopics.map((t) => (
                <li key={t.topic_id}>
                  {t.topic_title} <span className="text-slate-500">{t.accuracy_percent}%</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="rounded-lg border bg-white p-4 shadow-sm">
          <h2 className="mb-2 text-sm font-medium text-red-700">Needs attention</h2>
          {weakTopics.length === 0 ? (
            <p className="text-sm text-slate-500">No data yet</p>
          ) : (
            <ul className="space-y-1 text-sm">
              {weakTopics.map((t) => (
                <li key={t.topic_id}>
                  {t.topic_title} <span className="text-slate-500">{t.accuracy_percent}% ⚠️</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {recommendation && (
        <div className="mb-6 rounded-lg border border-amber-200 bg-amber-50 p-4">
          <h2 className="mb-1 text-sm font-medium text-amber-800">Today's recommendation</h2>
          <p className="text-sm text-amber-900">
            Revise <span className="font-semibold">{recommendation.topic_title}</span> — your accuracy is{" "}
            {recommendation.accuracy_percent}%.
          </p>
          <Link
            to={`/mentor?topic=${encodeURIComponent(recommendation.topic_title)}`}
            className="mt-2 inline-block text-sm font-medium text-amber-900 underline"
          >
            Ask the mentor about this
          </Link>
        </div>
      )}

      <div className="rounded-lg border bg-white p-4 shadow-sm">
        <h2 className="mb-2 text-sm font-medium">Recent activity</h2>
        {!attempts.data || attempts.data.length === 0 ? (
          <p className="text-sm text-slate-500">No quiz attempts yet.</p>
        ) : (
          <ul className="space-y-1 text-sm">
            {attempts.data.map((a) => (
              <li key={a.id} className="flex justify-between">
                <span>{a.quiz_title}</span>
                <span className="text-slate-500">{a.score}%</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
