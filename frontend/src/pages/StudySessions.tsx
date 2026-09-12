import { useQuery } from "@tanstack/react-query";
import { Timer, PlayCircle, FileText } from "lucide-react";
import { listMyStudySessions, type StudySession, type StudySessionEvent } from "../api/studySessions";

function formatDuration(totalSeconds: number): string {
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m ${seconds}s`;
  return `${seconds}s`;
}

function formatDateTime(isoString: string): string {
  return new Date(isoString).toLocaleString("en-US", {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function EventRow({ event }: { event: StudySessionEvent }) {
  const Icon = event.type === "video" ? PlayCircle : FileText;
  return (
    <li className="flex items-center justify-between gap-3 rounded-lg bg-slate-50 px-3 py-2 text-sm">
      <span className="flex min-w-0 items-center gap-2 text-slate-700">
        <Icon className="h-4 w-4 shrink-0 text-slate-400" />
        <span className="truncate">{event.title}</span>
      </span>
      <span className="flex shrink-0 items-center gap-2 text-xs text-slate-500">
        {event.type === "quiz" && event.score !== null && (
          <span
            className={`rounded-full px-2 py-0.5 font-semibold ${
              event.score >= 80 ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-700"
            }`}
          >
            {event.score}%
          </span>
        )}
        {formatDuration(event.duration_seconds)}
      </span>
    </li>
  );
}

function SessionCard({ session }: { session: StudySession }) {
  const totalSeconds = session.video_seconds + session.quiz_seconds + session.idle_seconds;
  return (
    <div className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between">
        <div>
          <p className="font-semibold text-slate-900">{formatDateTime(session.started_at)}</p>
          <p className="text-xs text-slate-500">
            {session.status === "active" ? "In progress" : `Total: ${formatDuration(totalSeconds)}`}
          </p>
        </div>
        <span
          className={`rounded-full px-3 py-1 text-xs font-medium ${
            session.status === "active" ? "bg-indigo-50 text-indigo-700" : "bg-slate-100 text-slate-600"
          }`}
        >
          {session.status === "active" ? "Active" : "Ended"}
        </span>
      </div>

      <div className="mb-3 grid grid-cols-3 gap-2 text-center text-xs">
        <div className="rounded-lg bg-blue-50 py-2">
          <p className="font-semibold text-blue-700">{formatDuration(session.video_seconds)}</p>
          <p className="text-blue-500">Watching</p>
        </div>
        <div className="rounded-lg bg-violet-50 py-2">
          <p className="font-semibold text-violet-700">{formatDuration(session.quiz_seconds)}</p>
          <p className="text-violet-500">Quizzes</p>
        </div>
        <div className="rounded-lg bg-slate-100 py-2">
          <p className="font-semibold text-slate-600">{formatDuration(session.idle_seconds)}</p>
          <p className="text-slate-400">Idle</p>
        </div>
      </div>

      {session.events.length > 0 ? (
        <ul className="space-y-1.5">
          {session.events.map((event) => (
            <EventRow key={event.id} event={event} />
          ))}
        </ul>
      ) : (
        <p className="text-sm text-slate-400">No activity logged in this session yet.</p>
      )}
    </div>
  );
}

export default function StudySessions() {
  const { data, isLoading, isError } = useQuery({ queryKey: ["study-sessions", "me"], queryFn: listMyStudySessions });

  return (
    <div className="mx-auto max-w-3xl p-8">
      <div className="mb-6 flex items-center gap-2">
        <Timer className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Study Sessions</h1>
      </div>

      {isLoading && <p className="text-sm text-slate-500">Loading sessions...</p>}
      {isError && <p className="text-sm text-red-600">Could not load your study sessions.</p>}
      {data && data.length === 0 && (
        <p className="text-sm text-slate-500">
          No study sessions yet — click "Start Study Session" on your dashboard to begin one.
        </p>
      )}

      <div className="space-y-4">
        {data?.map((session) => <SessionCard key={session.id} session={session} />)}
      </div>
    </div>
  );
}
