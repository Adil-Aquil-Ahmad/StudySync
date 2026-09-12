import { Timer, X } from "lucide-react";
import { useStudySession } from "../contexts/StudySessionContext";

function formatElapsed(totalSeconds: number): string {
  const minutes = Math.floor(totalSeconds / 60);
  const seconds = totalSeconds % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export default function StudySessionTimer() {
  const { isActive, elapsedSeconds, end } = useStudySession();

  if (!isActive) return null;

  return (
    <div className="fixed bottom-6 right-6 z-50 flex items-center gap-3 rounded-2xl bg-slate-900 px-4 py-3 text-white shadow-xl">
      <Timer className="h-5 w-5 text-emerald-400" />
      <div>
        <p className="text-xs text-slate-400">Study session</p>
        <p className="font-mono text-lg font-semibold leading-none">{formatElapsed(elapsedSeconds)}</p>
      </div>
      <button
        type="button"
        onClick={end}
        aria-label="End study session"
        className="ml-2 rounded-lg bg-white/10 p-1.5 hover:bg-white/20"
      >
        <X className="h-4 w-4" />
      </button>
    </div>
  );
}
