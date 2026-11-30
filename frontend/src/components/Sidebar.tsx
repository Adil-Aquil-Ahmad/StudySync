import { NavLink } from "react-router-dom";
import {
  GraduationCap,
  Home,
  BookOpen,
  FileText,
  BarChart3,
  MessageCircle,
  Target,
  Settings,
  LogOut,
  Youtube,
  Timer,
  Sparkles,
  ClipboardList,
  Library,
  Scale,
} from "lucide-react";
import { useLogout } from "../hooks/useAuth";

const NAV_ITEMS = [
  { to: "/dashboard", label: "Home", icon: Home, dataTour: undefined },
  { to: "/syllabus", label: "Syllabus", icon: BookOpen, dataTour: "nav-syllabus" },
  { to: "/books", label: "Books", icon: Library, dataTour: undefined },
  { to: "/quiz", label: "Quizzes", icon: FileText, dataTour: "nav-quiz" },
  { to: "/question-papers", label: "Question Papers", icon: ClipboardList, dataTour: undefined },
  { to: "/analytics", label: "Analytics", icon: BarChart3, dataTour: undefined },
  { to: "/comparison", label: "Comparison", icon: Scale, dataTour: undefined },
  { to: "/mentor", label: "AI Mentor", icon: MessageCircle, dataTour: "nav-mentor" },
  { to: "/study-mode", label: "Study Mode", icon: Sparkles, dataTour: undefined },
  { to: "/videos", label: "Videos", icon: Youtube, dataTour: "nav-videos" },
  { to: "/goals", label: "Goals", icon: Target, dataTour: "nav-goals" },
  { to: "/study-sessions", label: "Study Sessions", icon: Timer, dataTour: undefined },
];

export default function Sidebar() {
  const logout = useLogout();

  return (
    <aside className="flex h-screen w-64 shrink-0 flex-col border-r border-slate-200 bg-white px-4 py-6">
      <div className="mb-8 flex items-center gap-2 px-2">
        <GraduationCap className="h-7 w-7 text-indigo-600" />
        <span className="text-lg font-bold text-slate-900">
          Study<span className="text-indigo-600">Sync</span>
        </span>
      </div>

      <nav className="flex-1 space-y-1">
        {NAV_ITEMS.map(({ to, label, icon: Icon, dataTour }) => (
          <NavLink
            key={to}
            to={to}
            data-tour={dataTour}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                isActive ? "bg-indigo-50 text-indigo-700" : "text-slate-600 hover:bg-slate-50"
              }`
            }
          >
            <Icon className="h-4.5 w-4.5" />
            {label}
          </NavLink>
        ))}
      </nav>

      <div className="space-y-1 border-t border-slate-100 pt-4">
        <NavLink
          to="/settings"
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
              isActive ? "bg-indigo-50 text-indigo-700" : "text-slate-600 hover:bg-slate-50"
            }`
          }
        >
          <Settings className="h-4.5 w-4.5" />
          Settings
        </NavLink>
        <button
          onClick={logout}
          className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm font-medium text-slate-600 transition-colors hover:bg-slate-50"
        >
          <LogOut className="h-4.5 w-4.5" />
          Log out
        </button>
      </div>

      <div className="mt-4 rounded-xl bg-indigo-50 p-4 text-center">
        <GraduationCap className="mx-auto mb-2 h-8 w-8 text-indigo-500" />
        <p className="text-sm font-bold text-slate-900">
          Keep learning
          <br />
          Keep growing! 🚀
        </p>
        <p className="mt-2 text-xs italic text-slate-500">"Small consistent steps lead to big results."</p>
      </div>
    </aside>
  );
}
