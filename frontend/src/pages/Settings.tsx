import { Settings as SettingsIcon } from "lucide-react";

export default function Settings() {
  return (
    <div className="mx-auto max-w-2xl p-8">
      <div className="flex flex-col items-center rounded-2xl border border-slate-100 bg-white py-16 text-center shadow-sm">
        <SettingsIcon className="h-10 w-10 text-slate-300" />
        <h1 className="mt-4 text-xl font-semibold text-slate-900">Settings</h1>
        <p className="mt-1 text-sm text-slate-500">Coming soon.</p>
      </div>
    </div>
  );
}
