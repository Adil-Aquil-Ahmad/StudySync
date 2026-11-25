import { Bar, BarChart, CartesianGrid, Cell, Legend, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type Status = "yes" | "no" | "partial" | "core";

interface Row {
  capability: string;
  chatgpt: Status;
  gemini: Status;
  khanmigo: Status;
  ahead: Status;
  studysync: Status;
  studysyncLabel?: string;
}

const ROWS: Row[] = [
  { capability: "General AI questions", chatgpt: "yes", gemini: "yes", khanmigo: "partial", ahead: "no", studysync: "yes" },
  { capability: "AI tutoring", chatgpt: "yes", gemini: "yes", khanmigo: "yes", ahead: "partial", studysync: "yes" },
  { capability: "Step-by-step learning", chatgpt: "yes", gemini: "yes", khanmigo: "yes", ahead: "partial", studysync: "yes" },
  { capability: "Upload study material", chatgpt: "yes", gemini: "yes", khanmigo: "yes", ahead: "yes", studysync: "partial", studysyncLabel: "Later" },
  { capability: "Generate quizzes", chatgpt: "yes", gemini: "yes", khanmigo: "yes", ahead: "yes", studysync: "yes" },
  { capability: "Personalized learning", chatgpt: "yes", gemini: "yes", khanmigo: "yes", ahead: "yes", studysync: "core" },
  { capability: "Semester syllabus tracking", chatgpt: "partial", gemini: "partial", khanmigo: "partial", ahead: "yes", studysync: "core" },
  { capability: "Topic completion tracking", chatgpt: "partial", gemini: "partial", khanmigo: "partial", ahead: "yes", studysync: "core" },
  { capability: "Structured academic record / history", chatgpt: "partial", gemini: "partial", khanmigo: "partial", ahead: "partial", studysync: "core" },
  { capability: "Quiz performance database", chatgpt: "partial", gemini: "partial", khanmigo: "partial", ahead: "partial", studysync: "core" },
  { capability: "Topic-level mastery", chatgpt: "partial", gemini: "yes", khanmigo: "partial", ahead: "partial", studysync: "core" },
  { capability: "Weak-topic detection", chatgpt: "partial", gemini: "yes", khanmigo: "partial", ahead: "partial", studysync: "core" },
  { capability: "Academic goals", chatgpt: "partial", gemini: "yes", khanmigo: "yes", ahead: "yes", studysync: "core" },
  { capability: "“What should I study today?”", chatgpt: "partial", gemini: "yes", khanmigo: "partial", ahead: "yes", studysync: "core" },
  { capability: "Recommendation from actual quiz history", chatgpt: "partial", gemini: "yes", khanmigo: "partial", ahead: "partial", studysync: "core" },
  { capability: "Persistent academic profile", chatgpt: "partial", gemini: "partial", khanmigo: "partial", ahead: "partial", studysync: "core" },
  { capability: "Mentor gets live academic context", chatgpt: "partial", gemini: "partial", khanmigo: "partial", ahead: "partial", studysync: "core" },
  { capability: "Course/semester-specific progress", chatgpt: "no", gemini: "no", khanmigo: "no", ahead: "partial", studysync: "core" },
  { capability: "University-style semester workflow", chatgpt: "no", gemini: "partial", khanmigo: "partial", ahead: "partial", studysync: "core" },
  { capability: "Learn → test → analyze → recommend → retest loop", chatgpt: "partial", gemini: "partial", khanmigo: "partial", ahead: "partial", studysync: "core" },
];

const STATUS_STYLE: Record<Status, { icon: string; className: string }> = {
  yes: { icon: "fa-solid fa-check", className: "text-emerald-600" },
  no: { icon: "fa-solid fa-xmark", className: "text-red-400" },
  partial: { icon: "fa-solid fa-circle-half-stroke", className: "text-amber-500" },
  core: { icon: "fa-solid fa-star", className: "text-indigo-600" },
};

function StatusIcon({ status, label }: { status: Status; label?: string }) {
  const style = STATUS_STYLE[status];
  return (
    <div className="flex flex-col items-center justify-center gap-0.5">
      <i className={`${style.icon} ${style.className}`} />
      {label && <span className="text-[10px] font-medium text-slate-400">{label}</span>}
      {status === "core" && !label && <span className="text-[10px] font-semibold text-indigo-500">Core</span>}
    </div>
  );
}

const DIMENSION_SCORES = [
  { dimension: "Personalization", ChatGPT: 6, Gemini: 7, Khanmigo: 6, Ahead: 6, StudySync: 8 },
  { dimension: "Syllabus tracking", ChatGPT: 2, Gemini: 3, Khanmigo: 3, Ahead: 7, StudySync: 10 },
  { dimension: "Weak-topic detection", ChatGPT: 3, Gemini: 7, Khanmigo: 4, Ahead: 4, StudySync: 9 },
  { dimension: "Persistent academic profile", ChatGPT: 3, Gemini: 5, Khanmigo: 5, Ahead: 6, StudySync: 10 },
  { dimension: "Closed learning loop", ChatGPT: 3, Gemini: 5, Khanmigo: 4, Ahead: 3, StudySync: 9 },
];

const PRODUCT_COLORS: Record<string, string> = {
  ChatGPT: "#94a3b8",
  Gemini: "#60a5fa",
  Khanmigo: "#a78bfa",
  Ahead: "#fbbf24",
  StudySync: "#6366f1",
};

const CAPABILITY_MIX = [
  { name: "Core to StudySync", value: ROWS.filter((r) => r.studysync === "core").length },
  { name: "Fully supported", value: ROWS.filter((r) => r.studysync === "yes").length },
  { name: "Planned (later)", value: ROWS.filter((r) => r.studysync === "partial").length },
];
const MIX_COLORS = ["#6366f1", "#10b981", "#f59e0b"];

const DIFFERENTIATORS = [
  { icon: "fa-sitemap", title: "Academic-state-first architecture", body: "The student's academic state — not the chat — is the central product object." },
  { icon: "fa-calendar-days", title: "Semester-centric personalization", body: "Course → year → semester → subject → topic → performance." },
  { icon: "fa-database", title: "Structured academic memory", body: "Progress is stored as structured data, not primarily conversational history." },
  { icon: "fa-chart-line", title: "Continuous mastery tracking", body: "Every quiz response contributes to the student's topic-level profile." },
  { icon: "fa-magnifying-glass-chart", title: "Evidence-based weakness detection", body: "A topic isn't classified as weak until enough evidence exists (5+ questions, <60% accuracy)." },
  { icon: "fa-rotate", title: "Closed-loop learning", body: "Study → test → analyze → mentor → practice → retest → update." },
  { icon: "fa-list-check", title: "Proactive next-action recommendations", body: "The system decides what to work on next, not just what was asked." },
  { icon: "fa-brain", title: "Context-aware AI Mentor", body: "The mentor receives the student's live profile, syllabus, performance, weak topics, and goals." },
  { icon: "fa-clock-rotate-left", title: "Academic history", body: "Enrollment/semester history is preserved, not overwritten when a semester changes." },
  { icon: "fa-plug", title: "Provider-independent AI", body: "The mentor isn't locked to one LLM provider — it sits behind an interchangeable service abstraction." },
];

export default function Comparison() {
  return (
    <div className="mx-auto max-w-5xl p-8">
      <div className="mb-2 flex items-center gap-2">
        <i className="fa-solid fa-scale-balanced text-2xl text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">StudySync vs. AI Study Tools</h1>
      </div>
      <p className="mb-6 text-sm text-slate-500">
        ChatGPT's Study Mode and Gemini's Study Notebooks already offer AI tutoring, quizzes, and
        personalization — so those alone aren't a differentiator anymore. What StudySync does differently
        is treat the student's <span className="font-semibold text-slate-700">academic state</span> as the
        primary product object, not the conversation.
      </p>

      <div className="mb-6 grid grid-cols-1 gap-4 lg:grid-cols-5">
        <div className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm lg:col-span-3">
          <h2 className="mb-1 flex items-center gap-2 text-sm font-semibold text-slate-900">
            <i className="fa-solid fa-chart-column text-indigo-500" />
            Illustrative capability depth
          </h2>
          <p className="mb-3 text-xs text-slate-400">
            Qualitative comparison based on each product's public feature set — not a benchmark score.
          </p>
          <ResponsiveContainer width="100%" height={280}>
            <BarChart data={DIMENSION_SCORES}>
              <CartesianGrid strokeDasharray="3 3" stroke="#f1f5f9" />
              <XAxis dataKey="dimension" tick={{ fontSize: 10 }} stroke="#94a3b8" interval={0} angle={-15} textAnchor="end" height={60} />
              <YAxis domain={[0, 10]} tick={{ fontSize: 12 }} stroke="#94a3b8" />
              <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              {Object.keys(PRODUCT_COLORS).map((name) => (
                <Bar key={name} dataKey={name} fill={PRODUCT_COLORS[name]} radius={[4, 4, 0, 0]} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm lg:col-span-2">
          <h2 className="mb-1 flex items-center gap-2 text-sm font-semibold text-slate-900">
            <i className="fa-solid fa-chart-pie text-indigo-500" />
            StudySync capability mix
          </h2>
          <p className="mb-3 text-xs text-slate-400">Out of {ROWS.length} compared capabilities.</p>
          <ResponsiveContainer width="100%" height={240}>
            <PieChart>
              <Pie data={CAPABILITY_MIX} dataKey="value" nameKey="name" innerRadius={50} outerRadius={85} paddingAngle={3}>
                {CAPABILITY_MIX.map((entry, i) => (
                  <Cell key={entry.name} fill={MIX_COLORS[i]} />
                ))}
              </Pie>
              <Tooltip contentStyle={{ borderRadius: 12, border: "1px solid #e2e8f0", fontSize: 12 }} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
            </PieChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="mb-6 overflow-x-auto rounded-2xl border border-slate-100 bg-white p-5 shadow-sm">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-slate-900">
          <i className="fa-solid fa-table text-indigo-500" />
          Feature comparison
        </h2>
        <table className="w-full min-w-[640px] border-collapse text-sm">
          <thead>
            <tr className="border-b border-slate-100 text-xs font-semibold uppercase tracking-wide text-slate-400">
              <th className="py-2 pr-2 text-left">Capability</th>
              <th className="w-16 py-2 text-center">ChatGPT</th>
              <th className="w-16 py-2 text-center">Gemini</th>
              <th className="w-16 py-2 text-center">Khanmigo</th>
              <th className="w-16 py-2 text-center">Ahead</th>
              <th className="w-20 py-2 text-center text-indigo-600">StudySync</th>
            </tr>
          </thead>
          <tbody>
            {ROWS.map((row) => (
              <tr key={row.capability} className="border-b border-slate-50 last:border-0">
                <td className="py-2 pr-2 text-slate-700">{row.capability}</td>
                <td className="py-2 text-center">
                  <StatusIcon status={row.chatgpt} />
                </td>
                <td className="py-2 text-center">
                  <StatusIcon status={row.gemini} />
                </td>
                <td className="py-2 text-center">
                  <StatusIcon status={row.khanmigo} />
                </td>
                <td className="py-2 text-center">
                  <StatusIcon status={row.ahead} />
                </td>
                <td className="rounded-md bg-indigo-50/60 py-2 text-center">
                  <StatusIcon status={row.studysync} label={row.studysyncLabel} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-500">
          <span className="flex items-center gap-1">
            <i className="fa-solid fa-check text-emerald-600" /> Fully supported
          </span>
          <span className="flex items-center gap-1">
            <i className="fa-solid fa-circle-half-stroke text-amber-500" /> Partial
          </span>
          <span className="flex items-center gap-1">
            <i className="fa-solid fa-xmark text-red-400" /> Not supported
          </span>
          <span className="flex items-center gap-1">
            <i className="fa-solid fa-star text-indigo-600" /> Core to StudySync's architecture
          </span>
        </div>
      </div>

      <div className="mb-6 rounded-2xl border border-slate-100 bg-white p-5 shadow-sm">
        <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold text-slate-900">
          <i className="fa-solid fa-award text-indigo-500" />
          What's actually defensible
        </h2>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          {DIFFERENTIATORS.map((d) => (
            <div key={d.title} className="flex gap-3 rounded-xl bg-slate-50 p-3">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-indigo-100 text-indigo-600">
                <i className={`fa-solid ${d.icon}`} />
              </div>
              <div>
                <p className="text-sm font-semibold text-slate-800">{d.title}</p>
                <p className="mt-0.5 text-xs text-slate-500">{d.body}</p>
              </div>
            </div>
          ))}
        </div>
      </div>

      <div className="mb-6 rounded-2xl border border-slate-100 bg-white p-5 shadow-sm">
        <h2 className="mb-4 flex items-center gap-2 text-sm font-semibold text-slate-900">
          <i className="fa-solid fa-arrows-spin text-indigo-500" />
          The closed learning loop
        </h2>
        <div className="flex flex-wrap items-center gap-2 text-xs font-medium text-slate-600">
          {["Syllabus", "Topic", "Study", "Quiz", "Analytics", "Weak topic", "AI Mentor", "Practice", "Retest", "Updated mastery"].map(
            (step, i, arr) => (
              <span key={step} className="flex items-center gap-2">
                <span className="rounded-full bg-indigo-50 px-3 py-1.5 text-indigo-700">{step}</span>
                {i < arr.length - 1 && <i className="fa-solid fa-arrow-right text-slate-300" />}
              </span>
            ),
          )}
        </div>
      </div>

      <div className="rounded-2xl border border-indigo-100 bg-indigo-50 p-5">
        <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold text-indigo-900">
          <i className="fa-solid fa-comment-dots" />
          The one-sentence answer
        </h2>
        <p className="text-sm text-indigo-900">
          "Those platforms provide AI tutoring, planning, or learning assistance; StudySync is designed as a
          persistent academic system that maintains a structured model of the student's semester, syllabus,
          topic mastery, assessment history, goals, and weaknesses, and continuously uses that state to decide
          what the student should learn, practice, and discuss next."
        </p>
      </div>
    </div>
  );
}
