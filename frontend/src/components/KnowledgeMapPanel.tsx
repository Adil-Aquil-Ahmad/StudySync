import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { buildKnowledge, downloadOkfBundle, getKnowledgeGraph } from "../api/knowledge";

/** The concept map built from the student's chapters, and its Open Knowledge Format export. */
export default function KnowledgeMapPanel() {
  const queryClient = useQueryClient();
  const { data } = useQuery({ queryKey: ["knowledge-graph"], queryFn: getKnowledgeGraph });
  const [busy, setBusy] = useState<"build" | "export" | null>(null);
  const [progress, setProgress] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const stats = data?.stats;
  if (!stats || stats.chapters_with_text === 0) return null;
  const pending = stats.chapters_with_text - stats.chapters_analysed;

  async function build() {
    setBusy("build");
    setError(null);
    try {
      // Chapters are analysed a few per request; keep going until none are left.
      for (let round = 0; round < 50; round++) {
        const result = await buildKnowledge(3);
        const last = result.built.at(-1);
        if (last) setProgress(`Mapped "${last.title}" - ${result.remaining} chapter(s) to go`);
        await queryClient.invalidateQueries({ queryKey: ["knowledge-graph"] });
        if (result.remaining === 0 || result.built.length === 0) {
          if (result.failures.length) setError(`Some chapters could not be mapped: ${result.failures[0]}`);
          break;
        }
      }
    } catch (e: unknown) {
      const detail = (e as { response?: { data?: { detail?: string } } }).response?.data?.detail;
      setError(detail ?? "Could not build the concept map right now.");
    } finally {
      setBusy(null);
      setProgress(null);
    }
  }

  async function exportBundle() {
    setBusy("export");
    setError(null);
    try {
      await downloadOkfBundle();
    } catch {
      setError("Could not export the knowledge bundle.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="font-semibold text-slate-900">Concept map</h2>
          <p className="mt-0.5 text-sm text-slate-500">
            {stats.concepts > 0
              ? `${stats.concepts} concepts and ${stats.prerequisite_links} "builds on" links across ${stats.chapters_analysed} of ${stats.chapters_with_text} chapters. The mentor uses these links to find related material.`
              : "Map the key concepts in your chapters and what each one builds on, so the mentor can pull in related material."}
          </p>
        </div>
        <div className="flex shrink-0 gap-2">
          {pending > 0 && (
            <button
              type="button"
              onClick={build}
              disabled={busy !== null}
              className="rounded-lg bg-indigo-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {busy === "build" ? "Mapping..." : `Map ${pending} chapter${pending === 1 ? "" : "s"}`}
            </button>
          )}
          <button
            type="button"
            onClick={exportBundle}
            disabled={busy !== null}
            title="Download as an Open Knowledge Format (OKF v0.3) bundle"
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            {busy === "export" ? "Exporting..." : "Export OKF"}
          </button>
        </div>
      </div>
      {progress && <p className="mt-2 text-xs text-slate-500">{progress}</p>}
      {error && <p className="mt-2 text-xs text-rose-700">{error}</p>}
    </section>
  );
}
