import { Link } from "react-router-dom";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  FileText,
  BarChart3,
  MessageCircle,
  CheckSquare,
  AlertTriangle,
  BookOpen,
  Clock,
  CheckCircle2,
  Circle,
  ArrowRight,
  Target,
  Rocket,
} from "lucide-react";
import { getMe } from "../api/students";
import { getMySyllabus, updateTopicProgress, type TopicStatus } from "../api/syllabus";
import { getMyAnalytics } from "../api/analytics";
import { listMyAttempts } from "../api/quiz";
import { getMyActivity, type ActivityType } from "../api/activity";
import DonutProgress from "../components/DonutProgress";
import { useStudySession } from "../contexts/StudySessionContext";
import { formatFriendlyDate, formatRelativeTime, getGreeting } from "../utils/time";

const ACTIVITY_ICON: Record<ActivityType, typeof FileText> = {
  quiz_completed: FileText,
  topic_completed: CheckCircle2,
  mentor_question: MessageCircle,
  goal_updated: Target,
};

const SUBJECT_COLORS = ["bg-emerald-500", "bg-blue-500", "bg-amber-500", "bg-violet-500", "bg-sky-500"];

export default function Dashboard() {
  const queryClient = useQueryClient();
  const { isActive: sessionActive, start: startStudySession } = useStudySession();
  const profile = useQuery({ queryKey: ["students", "me"], queryFn: getMe });
  const syllabus = useQuery({ queryKey: ["syllabus", "me"], queryFn: getMySyllabus });
  const analytics = useQuery({ queryKey: ["analytics", "me"], queryFn: getMyAnalytics });
  const attempts = useQuery({ queryKey: ["quizzes", "attempts", "me"], queryFn: listMyAttempts });
  const activity = useQuery({ queryKey: ["activity", "me"], queryFn: getMyActivity });

  const toggleTopic = useMutation({
    mutationFn: ({ topicId, status }: { topicId: number; status: TopicStatus }) =>
      updateTopicProgress(topicId, status),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["syllabus", "me"] });
      queryClient.invalidateQueries({ queryKey: ["analytics", "me"] });
    },
  });

  if (profile.isLoading || syllabus.isLoading || analytics.isLoading) {
    return <div className="p-8 text-slate-500">Loading dashboard...</div>;
  }
  if (profile.isError || !profile.data) {
    return <div className="p-8 text-red-600">Could not load your profile.</div>;
  }

  const allTopics = syllabus.data?.subjects.flatMap((s) => s.topics) ?? [];
  const totalTopics = allTopics.length;
  const completedTopics = allTopics.filter((t) => t.status === "completed").length;
  const overallPercent = syllabus.data?.overall_completion_percent ?? 0;

  const subjectProgress =
    syllabus.data?.subjects.map((subject) => {
      const total = subject.topics.length;
      const completed = subject.topics.filter((t) => t.status === "completed").length;
      return {
        name: subject.name,
        percent: total > 0 ? Math.round((completed / total) * 100) : 0,
      };
    }) ?? [];

  const todaysPlan = allTopics.filter((t) => t.status !== "completed").slice(0, 3);
  const weakTopics = analytics.data?.weak_topics ?? [];
  const recentAttempt = attempts.data?.[0];
  const recentPaper = analytics.data?.recent_papers?.[0];

  async function handleStartStudySession() {
    try {
      await document.documentElement.requestFullscreen();
    } catch {
      // fullscreen unavailable or denied - still start the timer
    }
    startStudySession();
  }

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-8">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">
            {getGreeting()}, {profile.data.name.split(" ")[0]}! 👋
          </h1>
          <p className="mt-1 italic text-slate-500">"Small consistent steps lead to big results."</p>
        </div>
        <div className="text-right">
          <p className="text-sm text-slate-500">{formatFriendlyDate(new Date())}</p>
          <div className="mt-2 rounded-lg bg-emerald-50 px-3 py-2">
            <p className="text-sm font-semibold text-emerald-700">Keep going!</p>
            <p className="text-xs text-emerald-600">You're doing great.</p>
          </div>
        </div>
      </div>

      {!sessionActive && (
        <button
          type="button"
          data-tour="start-study-session"
          onClick={handleStartStudySession}
          className="flex w-full items-center justify-between gap-4 rounded-2xl bg-gradient-to-r from-indigo-600 to-violet-600 p-5 text-left text-white shadow-lg transition-transform hover:scale-[1.01]"
        >
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/15">
              <Rocket className="h-5 w-5" />
            </div>
            <div>
              <p className="font-semibold">Start Study Session</p>
              <p className="text-sm text-indigo-100">Go fullscreen and track your focus time.</p>
            </div>
          </div>
          <ArrowRight className="h-5 w-5 shrink-0" />
        </button>
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
          <div className="mb-3 flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-50">
              <FileText className="h-4 w-4 text-indigo-600" />
            </div>
            <h2 className="text-sm font-semibold text-slate-800">Syllabus Progress</h2>
          </div>
          <div className="flex items-center gap-4">
            <DonutProgress percent={overallPercent} />
            <div>
              <p className="text-xs text-slate-500">Topics completed</p>
              <p className="font-bold text-slate-900">
                {completedTopics} / {totalTopics}
              </p>
            </div>
          </div>
          <Link to="/syllabus" className="mt-3 flex items-center gap-1 text-xs font-medium text-indigo-600">
            View Syllabus <ArrowRight className="h-3 w-3" />
          </Link>
        </div>

        <div className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
          <div className="mb-3 flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-50">
              <BarChart3 className="h-4 w-4 text-emerald-600" />
            </div>
            <h2 className="text-sm font-semibold text-slate-800">Recent Scores</h2>
          </div>
          {recentAttempt ? (
            <>
              <p className="text-3xl font-bold text-emerald-600">{recentAttempt.score}%</p>
              <p className="text-xs text-slate-500">{recentAttempt.quiz_title}</p>
            </>
          ) : (
            <p className="text-sm text-slate-500">No quizzes taken yet</p>
          )}
          {recentPaper && (
            <div className="mt-3 border-t border-slate-100 pt-2">
              <p
                className={`text-xl font-bold ${
                  recentPaper.score_percent < 60 ? "text-rose-600" : "text-emerald-600"
                }`}
              >
                {recentPaper.score_percent}%
              </p>
              <p className="truncate text-xs text-slate-500">
                {recentPaper.paper_title}
                {recentPaper.awarded_marks != null && recentPaper.total_marks != null && (
                  <span className="text-slate-400">
                    {" "}
                    &middot; {recentPaper.awarded_marks}/{recentPaper.total_marks}
                  </span>
                )}
              </p>
            </div>
          )}
          <Link to="/analytics" className="mt-3 flex items-center gap-1 text-xs font-medium text-indigo-600">
            View Performance <ArrowRight className="h-3 w-3" />
          </Link>
        </div>

        <div className="rounded-2xl border border-slate-100 bg-indigo-50 p-4 shadow-sm">
          <div className="mb-3 flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-white">
              <MessageCircle className="h-4 w-4 text-indigo-600" />
            </div>
            <h2 className="text-sm font-semibold text-slate-800">AI Mentor</h2>
          </div>
          <p className="text-sm text-slate-600">Stuck on a topic? Ask your AI mentor anything!</p>
          <Link
            to="/mentor"
            className="mt-3 flex w-fit items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            Start Chat <ArrowRight className="h-3 w-3" />
          </Link>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <CheckSquare className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-800">Today's Plan</h2>
            </div>
            <Link to="/syllabus" className="flex items-center gap-1 text-xs font-medium text-indigo-600">
              View All <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {todaysPlan.length === 0 ? (
            <p className="text-sm text-slate-500">Nothing left — great job!</p>
          ) : (
            <ul className="space-y-3">
              {todaysPlan.map((topic) => (
                <li key={topic.id} className="flex items-center gap-3 text-sm">
                  <button
                    onClick={() =>
                      toggleTopic.mutate({
                        topicId: topic.id,
                        status: topic.status === "in_progress" ? "completed" : "in_progress",
                      })
                    }
                    aria-label={`Toggle ${topic.title}`}
                  >
                    {topic.status === "in_progress" ? (
                      <CheckCircle2 className="h-5 w-5 text-emerald-500" />
                    ) : (
                      <Circle className="h-5 w-5 text-slate-300" />
                    )}
                  </button>
                  <span className="text-slate-700">{topic.title}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-red-500" />
              <h2 className="text-sm font-semibold text-slate-800">Weak Topics</h2>
            </div>
            <Link to="/analytics" className="flex items-center gap-1 text-xs font-medium text-indigo-600">
              View Analytics <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {weakTopics.length === 0 ? (
            <p className="text-sm text-slate-500">No weak topics identified yet</p>
          ) : (
            <ul className="space-y-3">
              {weakTopics.map((t) => (
                <li key={t.topic_id} className="flex items-center gap-3">
                  <span className="w-28 truncate text-sm text-slate-600" title={t.weak_from_paper ?? undefined}>
                    {t.topic_title}
                    {t.weak_from_paper && (
                      <span className="block truncate text-[10px] text-rose-500">{t.weak_from_paper}</span>
                    )}
                  </span>
                  <div className="h-2 flex-1 rounded-full bg-slate-100">
                    <div
                      className={`h-2 rounded-full ${t.accuracy_percent < 50 ? "bg-red-500" : "bg-amber-500"}`}
                      style={{ width: `${t.accuracy_percent}%` }}
                    />
                  </div>
                  <span className="text-xs font-medium text-slate-500">{t.accuracy_percent}%</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-800">Subject Progress</h2>
            </div>
            <Link to="/syllabus" className="flex items-center gap-1 text-xs font-medium text-indigo-600">
              View All <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {subjectProgress.length === 0 ? (
            <p className="text-sm text-slate-500">No subjects yet</p>
          ) : (
            <ul className="space-y-3">
              {subjectProgress.map((s, i) => (
                <li key={s.name} className="flex items-center gap-3">
                  <span className="w-36 truncate text-sm text-slate-600">{s.name}</span>
                  <div className="h-2 flex-1 rounded-full bg-slate-100">
                    <div
                      className={`h-2 rounded-full ${SUBJECT_COLORS[i % SUBJECT_COLORS.length]}`}
                      style={{ width: `${s.percent}%` }}
                    />
                  </div>
                  <span className="text-xs font-medium text-slate-500">{s.percent}%</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-2xl border border-slate-100 bg-white p-4 shadow-sm">
          <div className="mb-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-800">Recent Activity</h2>
            </div>
            <Link to="/quiz" className="flex items-center gap-1 text-xs font-medium text-indigo-600">
              View All <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {!activity.data || activity.data.length === 0 ? (
            <p className="text-sm text-slate-500">No activity yet</p>
          ) : (
            <ul className="space-y-3">
              {activity.data.slice(0, 5).map((item, index) => {
                const Icon = ACTIVITY_ICON[item.type];
                return (
                  <li key={`${item.timestamp}-${index}`} className="flex items-center justify-between text-sm">
                    <span className="flex items-center gap-2 text-slate-700">
                      <Icon className="h-4 w-4 text-slate-400" />
                      {item.title}
                    </span>
                    <span className="text-xs text-slate-400">{formatRelativeTime(item.timestamp)}</span>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}
