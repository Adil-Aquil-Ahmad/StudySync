import { Link } from "react-router-dom";
import {
  GraduationCap,
  ArrowRight,
  Play,
  CheckCircle2,
  Search,
  Bell,
  ChevronDown,
  Home,
  BookOpen,
  FileText,
  BarChart3,
  MessageCircle,
  Target,
  Users,
  ShieldCheck,
} from "lucide-react";

const STATS = [
  { icon: Users, value: "10K+", label: "Students" },
  { icon: BookOpen, value: "50+", label: "Subjects" },
  { icon: BarChart3, value: "100K+", label: "Questions Practiced" },
  { icon: ShieldCheck, value: "Higher", label: "Academic Confidence" },
];

const FEATURES = [
  {
    icon: BookOpen,
    color: "bg-violet-100 text-violet-600",
    title: "Track Your Syllabus",
    description: "Stay on top of your semester with structured topic tracking.",
  },
  {
    icon: FileText,
    color: "bg-rose-100 text-rose-600",
    title: "Practice & Improve",
    description: "Take quizzes, tests, and assignments with instant feedback.",
  },
  {
    icon: BarChart3,
    color: "bg-emerald-100 text-emerald-600",
    title: "See Real Progress",
    description: "Get detailed analytics to find your strong and weak topics.",
  },
  {
    icon: MessageCircle,
    color: "bg-blue-100 text-blue-600",
    title: "Ask AI Mentor",
    description: "Get personalised explanations, study tips, and guidance anytime.",
  },
];

function DashboardPreview() {
  return (
    <div className="w-full max-w-xl rounded-2xl border border-slate-100 bg-white p-4 shadow-2xl">
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-1.5">
          <GraduationCap className="h-4 w-4 text-indigo-600" />
          <span className="text-sm font-bold text-slate-900">
            Study<span className="text-indigo-600">Sync</span>
          </span>
        </div>
        <div className="flex flex-1 justify-center px-4">
          <div className="flex w-full max-w-[160px] items-center gap-1 rounded-md bg-slate-50 px-2 py-1 text-slate-400">
            <Search className="h-3 w-3" />
            <span className="text-[10px]">Search topics, ask a question...</span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <Bell className="h-3.5 w-3.5 text-slate-400" />
          <div className="flex h-6 w-6 items-center justify-center rounded-full bg-indigo-100 text-[10px] font-semibold text-indigo-700">
            A
          </div>
          <div className="hidden text-[10px] leading-tight sm:block">
            <p className="font-semibold text-slate-900">Ananya</p>
            <p className="text-slate-400">CSE • Sem 3</p>
          </div>
          <ChevronDown className="h-3 w-3 text-slate-300" />
        </div>
      </div>

      <div className="flex gap-3">
        <div className="hidden w-24 shrink-0 space-y-1 sm:block">
          {[
            { label: "Home", icon: Home, active: true },
            { label: "Syllabus", icon: BookOpen },
            { label: "Quizzes", icon: FileText },
            { label: "Analytics", icon: BarChart3 },
            { label: "AI Mentor", icon: MessageCircle },
            { label: "Goals", icon: Target },
          ].map(({ label, icon: Icon, active }) => (
            <div
              key={label}
              className={`flex items-center gap-1.5 rounded-md px-2 py-1 text-[10px] font-medium ${
                active ? "bg-indigo-50 text-indigo-700" : "text-slate-500"
              }`}
            >
              <Icon className="h-3 w-3" />
              {label}
            </div>
          ))}
        </div>

        <div className="flex-1 space-y-2">
          <div className="grid grid-cols-3 gap-2">
            <div className="rounded-lg border border-slate-100 p-2">
              <p className="text-[9px] font-semibold text-slate-700">Syllabus Progress</p>
              <p className="mt-1 text-lg font-bold text-slate-900">68%</p>
              <p className="text-[8px] text-slate-400">42 / 62 topics</p>
              <p className="mt-1 text-[8px] font-medium text-indigo-600">View Syllabus →</p>
            </div>
            <div className="rounded-lg border border-slate-100 p-2">
              <p className="text-[9px] font-semibold text-slate-700">Recent Quiz Score</p>
              <p className="mt-1 text-lg font-bold text-emerald-600">82%</p>
              <p className="text-[8px] text-slate-400">Data Structures</p>
              <p className="mt-1 text-[8px] font-medium text-indigo-600">View Performance →</p>
            </div>
            <div className="rounded-lg border border-slate-100 bg-indigo-50 p-2">
              <p className="text-[9px] font-semibold text-slate-700">AI Mentor</p>
              <p className="mt-1 text-[8px] text-slate-500">Stuck on a topic? Ask anything!</p>
              <p className="mt-1 rounded bg-indigo-600 px-1.5 py-0.5 text-center text-[8px] font-medium text-white">
                Start Chat →
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-lg border border-slate-100 p-2">
              <p className="mb-1 text-[9px] font-semibold text-slate-700">Today's Plan</p>
              {[
                { label: "Complete Linked Lists (Theory)", done: false },
                { label: "Practice 10 MCQs", done: true },
                { label: "Revise Trees (1 hour)", done: false },
              ].map((item) => (
                <div key={item.label} className="mb-1 flex items-center gap-1.5">
                  <span
                    className={`flex h-2.5 w-2.5 shrink-0 items-center justify-center rounded-full ${
                      item.done ? "bg-emerald-500" : "border border-slate-300"
                    }`}
                  />
                  <span className="truncate text-[8px] text-slate-600">{item.label}</span>
                </div>
              ))}
            </div>

            <div className="rounded-lg border border-slate-100 p-2">
              <p className="mb-1 text-[9px] font-semibold text-slate-700">Weak Topics</p>
              {[
                { label: "Graphs", value: 46 },
                { label: "Dynamic Programming", value: 52 },
                { label: "Operating Systems", value: 58 },
              ].map((t) => (
                <div key={t.label} className="mb-1 flex items-center gap-2">
                  <span className="w-16 truncate text-[8px] text-slate-500">{t.label}</span>
                  <div className="h-1 flex-1 rounded-full bg-slate-100">
                    <div
                      className={`h-1 rounded-full ${t.value < 50 ? "bg-red-400" : "bg-amber-400"}`}
                      style={{ width: `${t.value}%` }}
                    />
                  </div>
                  <span className="text-[8px] text-slate-500">{t.value}%</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function Landing() {
  return (
    <div className="min-h-screen bg-gradient-to-b from-indigo-50/40 via-white to-white">
      <header className="mx-auto flex max-w-7xl items-center justify-between px-6 py-5">
        <div className="flex items-center gap-2">
          <GraduationCap className="h-7 w-7 text-indigo-600" />
          <span className="text-lg font-bold text-slate-900">
            Study<span className="text-indigo-600">Sync</span>
          </span>
        </div>
        <nav className="hidden items-center gap-8 text-sm font-medium text-slate-600 md:flex">
          <a href="#" className="text-indigo-600">
            Home
          </a>
          <a href="#features" className="hover:text-slate-900">
            Features
          </a>
          <a href="#how-it-works" className="hover:text-slate-900">
            How It Works
          </a>
          <a href="#about" className="hover:text-slate-900">
            About
          </a>
        </nav>
        <div className="flex items-center gap-3">
          <Link
            to="/login"
            className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-semibold text-slate-700 hover:bg-slate-50"
          >
            Log in
          </Link>
          <Link
            to="/signup"
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            Get Started
          </Link>
        </div>
      </header>

      <section className="mx-auto grid max-w-7xl grid-cols-1 items-center gap-12 px-6 py-12 lg:grid-cols-2 lg:py-20">
        <div>
          <span className="inline-block rounded-full bg-indigo-50 px-4 py-1 text-sm font-medium text-indigo-700">
            Your Personal AI Study Companion
          </span>
          <h1 className="mt-6 text-5xl font-extrabold leading-tight tracking-tight text-slate-900 sm:text-6xl">
            Learn Smarter.
            <br />
            <span className="text-indigo-600">Achieve More.</span>
          </h1>
          <p className="mt-6 max-w-lg text-lg text-slate-600">
            StudySync helps you stay on track, understand better, and reach your academic goals with
            personalised guidance, practice, and insights — all in one place.
          </p>
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link
              to="/signup"
              className="flex items-center gap-2 rounded-lg bg-indigo-600 px-6 py-3 font-semibold text-white shadow-lg shadow-indigo-200 hover:bg-indigo-700"
            >
              Get Started
              <ArrowRight className="h-4 w-4" />
            </Link>
            <button className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-6 py-3 font-semibold text-slate-700 hover:bg-slate-50">
              <Play className="h-4 w-4" />
              Watch Video
            </button>
          </div>
          <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-slate-600">
            {["Track your syllabus", "Practice with quizzes", "Get AI-powered help"].map((item) => (
              <span key={item} className="flex items-center gap-1.5">
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                {item}
              </span>
            ))}
          </div>
        </div>

        <div className="flex justify-center lg:justify-end">
          <DashboardPreview />
        </div>
      </section>

      <section className="border-t border-slate-100 bg-white py-10">
        <p className="text-center text-xs font-semibold uppercase tracking-widest text-slate-400">
          Trusted by students who want to do more
        </p>
        <div className="mx-auto mt-8 grid max-w-5xl grid-cols-2 gap-8 px-6 sm:grid-cols-4">
          {STATS.map(({ icon: Icon, value, label }) => (
            <div key={label} className="flex items-center gap-3">
              <Icon className="h-8 w-8 text-indigo-500" />
              <div>
                <p className="text-xl font-bold text-slate-900">{value}</p>
                <p className="text-sm text-slate-500">{label}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section id="features" className="bg-slate-50 py-20">
        <div className="mx-auto max-w-4xl px-6 text-center">
          <h2 className="text-3xl font-extrabold text-slate-900 sm:text-4xl">
            A <span className="text-indigo-600">smarter</span> way to learn
          </h2>
          <p className="mt-3 text-slate-600">
            Everything you need to stay focused, track progress, and get personalised help.
          </p>
        </div>
        <div className="mx-auto mt-12 grid max-w-6xl grid-cols-1 gap-6 px-6 sm:grid-cols-2 lg:grid-cols-4">
          {FEATURES.map(({ icon: Icon, color, title, description }) => (
            <div key={title} className="rounded-2xl border border-slate-100 bg-white p-6 shadow-sm">
              <div className={`mb-4 flex h-11 w-11 items-center justify-center rounded-xl ${color}`}>
                <Icon className="h-5 w-5" />
              </div>
              <h3 className="font-bold text-slate-900">{title}</h3>
              <p className="mt-2 text-sm text-slate-600">{description}</p>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
