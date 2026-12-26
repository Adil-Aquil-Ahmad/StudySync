import { Outlet } from "react-router-dom";
import Sidebar from "./Sidebar";
import Topbar from "./Topbar";
import StudyLockBanner from "./StudyLockBanner";
import StudySessionTimer from "./StudySessionTimer";
import { StudySessionProvider } from "../contexts/StudySessionContext";

export default function AppShell() {
  return (
    <StudySessionProvider>
      <div className="flex h-screen bg-slate-50">
        <Sidebar />
        <div className="flex flex-1 flex-col overflow-hidden">
          <Topbar />
          <StudyLockBanner />
          <main className="flex-1 overflow-y-auto">
            <Outlet />
          </main>
        </div>
      </div>
      <StudySessionTimer />
    </StudySessionProvider>
  );
}
