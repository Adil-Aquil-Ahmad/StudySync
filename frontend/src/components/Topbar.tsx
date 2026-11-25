import { Search, Bell, ChevronDown } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { getMe } from "../api/students";

export default function Topbar() {
  const { data: profile } = useQuery({ queryKey: ["students", "me"], queryFn: getMe });
  const enrollment = profile?.enrollments.find((e) => e.active);
  const initial = profile?.name?.charAt(0).toUpperCase() ?? "?";

  return (
    <header className="flex h-16 shrink-0 items-center gap-4 border-b border-slate-200 bg-white px-6">
      <div className="relative flex-1 max-w-md">
        <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
        <input
          id="topbar-search"
          name="topbar-search"
          type="text"
          placeholder="Search topics, ask a question..."
          className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-sm text-slate-700 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-200"
        />
      </div>

      <button className="relative rounded-full p-2 text-slate-500 hover:bg-slate-50" aria-label="Notifications">
        <Bell className="h-5 w-5" />
        <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-red-500" />
      </button>

      <div className="flex items-center gap-2 pl-2">
        <div className="flex h-9 w-9 items-center justify-center rounded-full bg-indigo-100 font-semibold text-indigo-700">
          {initial}
        </div>
        <div className="leading-tight">
          <p className="text-sm font-semibold text-slate-900">{profile?.name ?? "..."}</p>
          {enrollment && (
            <p className="text-xs text-slate-500">
              {enrollment.education_level === "school"
                ? `Class ${enrollment.grade}`
                : `${enrollment.course?.split(" ").slice(-1)[0] ?? "Course"} • Sem ${enrollment.semester}`}
            </p>
          )}
        </div>
        <ChevronDown className="h-4 w-4 text-slate-400" />
      </div>
    </header>
  );
}
