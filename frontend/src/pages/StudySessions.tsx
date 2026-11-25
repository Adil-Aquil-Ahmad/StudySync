import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Timer, PlayCircle, FileText } from "lucide-react";
import {
  listMyStudySessions,
  type StudySession,
  type StudySessionEvent,
  type StudySessionEventType,
} from "../api/studySessions";


/** Which event types feed each tile. Reading covers both PDFs and book chapters. */
type BucketKey = "video" | "quiz" | "reading" | "mentor" | "paper" | "idle";

const BUCKETS: {
  key: BucketKey;
  label: string;
  types: StudySessionEventType[];
  seconds: (s: StudySession) => number;
  tint: string;
  strong: string;
  soft: string;
}[] = [
  { key: "video", label: "Watching", types: ["video"], seconds: (s) => s.video_seconds,
    tint: "bg-blue-50", strong: "text-blue-700", soft: "text-blue-500" },
  { key: "quiz", label: "Quizzes", types: ["quiz"], seconds: (s) => s.quiz_seconds,
    tint: "bg-violet-50", strong: "text-violet-700", soft: "text-violet-500" },
  { key: "reading", label: "Reading", types: ["pdf", "book"], seconds: (s) => s.reading_seconds,
    tint: "bg-emerald-50", strong: "text-emerald-700", soft: "text-emerald-500" },
  { key: "mentor", label: "AI Mentor", types: ["mentor"], seconds: (s) => s.mentor_seconds,
    tint: "bg-amber-50", strong: "text-amber-700", soft: "text-amber-500" },
  { key: "paper", label: "Papers", types: ["paper"], seconds: (s) => s.paper_seconds,
    tint: "bg-rose-50", strong: "text-rose-700", soft: "text-rose-500" },
  { key: "idle", label: "Idle", types: [], seconds: (s) => s.idle_seconds,
    tint: "bg-slate-50", strong: "text-slate-600", soft: "text-slate-400" },
];

/**
 * Time per chapter for one activity, largest first. This is what shows a parent that
 * a child has spent four hours on one chapter and none on the rest.
 */
/** "half_yearly" reads badly in a list; show it the way a school would write it. */
function formatPaperType(type: string): string {
  return type.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function chapterBreakdown(session: StudySession, key: BucketKey): { label: string; seconds: number }[] {
  const bucket = BUCKETS.find((b) => b.key === key);
  if (!bucket || bucket.types.length === 0) return [];

  const totals = new Map<string, number>();
  for (const event of session.events) {
    if (!bucket.types.includes(event.type)) continue;
    // Paper work is identified by the paper itself; everything else by chapter.
    const label = event.paper_title
      ? `${event.paper_title}${event.paper_type ? ` (${formatPaperType(event.paper_type)})` : ""}${
          event.has_answer_copy === false ? "  -  no answer copy, not counted" : ""
        }`
      : event.topic_title
        ? event.subject_name
          ? `${event.subject_name} - ${event.topic_title}`
          : event.topic_title
        : "No chapter recorded";
    totals.set(label, (totals.get(label) ?? 0) + event.duration_seconds);
  }
  return [...totals.entries()]
    .map(([label, seconds]) => ({ label, seconds }))
    .sort((a, b) => b.seconds - a.seconds);
}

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
  const totalSeconds =
    session.video_seconds +
    session.quiz_seconds +
    session.reading_seconds +
    session.mentor_seconds +
    session.idle_seconds;
  const [openBucket, setOpenBucket] = useState<BucketKey | null>(null);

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

      <div className="mb-3 grid grid-cols-6 gap-2 text-center text-xs">
        {BUCKETS.map((bucket) => {
          const seconds = bucket.seconds(session);
          const isOpen = openBucket === bucket.key;
          return (
            <button
              key={bucket.key}
              type="button"
              onClick={() => setOpenBucket(isOpen ? null : bucket.key)}
              disabled={bucket.key === "idle"}
              className={`rounded-lg px-2 py-2 transition ${bucket.tint} ${
                isOpen ? "ring-2 ring-offset-1 ring-slate-300" : ""
              } ${bucket.key === "idle" ? "cursor-default" : "hover:brightness-95"}`}
              title={bucket.key === "idle" ? undefined : `Show which chapters this time went to`}
            >
              <p className={`font-semibold ${bucket.strong}`}>{formatDuration(seconds)}</p>
              <p className={bucket.soft}>{bucket.label}</p>
            </button>
          );
        })}
      </div>

      {openBucket && (
        <div className="mb-3 rounded-lg border border-slate-200 bg-slate-50 p-3">
          <p className="mb-2 text-xs font-semibold text-slate-700">
            {BUCKETS.find((b) => b.key === openBucket)?.label} by chapter
          </p>
          {(() => {
            const breakdown = chapterBreakdown(session, openBucket);
            if (breakdown.length === 0) {
              return <p className="text-xs text-slate-500">Nothing logged for this activity yet.</p>;
            }
            const longest = breakdown[0].seconds;
            return (
              <ul className="space-y-1.5">
                {breakdown.map((row) => (
                  <li key={row.label} className="text-xs">
                    <div className="flex items-baseline justify-between gap-3">
                      <span
                        className={`truncate ${
                          row.label.includes("no answer copy") ? "text-rose-600" : "text-slate-700"
                        }`}
                      >
                        {row.label}
                      </span>
                      <span className="shrink-0 font-medium text-slate-900">
                        {formatDuration(row.seconds)}
                      </span>
                    </div>
                    {/* A bar makes "stuck on one chapter" visible at a glance. */}
                    <div className="mt-0.5 h-1 rounded bg-slate-200">
                      <div
                        className="h-1 rounded bg-indigo-500"
                        style={{ width: `${Math.max(4, (row.seconds / longest) * 100)}%` }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            );
          })()}
        </div>
      )}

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
