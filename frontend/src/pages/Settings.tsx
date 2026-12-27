import { Settings as SettingsIcon, Sparkles } from "lucide-react";
import { useOnboardingTour } from "../contexts/OnboardingTourContext";
import StudyLockSettings from "../components/StudyLockSettings";
import AiKeysSettings from "../components/AiKeysSettings";
import ClassSettings from "../components/ClassSettings";

export default function Settings() {
  const tour = useOnboardingTour();

  return (
    <div className="mx-auto max-w-2xl space-y-6 p-8">
      <div className="flex items-center gap-2">
        <SettingsIcon className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Settings</h1>
      </div>

      <div className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm">
        <div className="flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50">
              <Sparkles className="h-5 w-5 text-indigo-600" />
            </div>
            <div>
              <p className="font-semibold text-slate-900">Guided tour</p>
              <p className="text-sm text-slate-500">Walk through account setup, syllabus import, and key features again.</p>
            </div>
          </div>
          <button
            type="button"
            onClick={tour.start}
            className="shrink-0 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700"
          >
            Replay tour
          </button>
        </div>
      </div>

      <ClassSettings />

      <AiKeysSettings />

      <StudyLockSettings />
    </div>
  );
}
