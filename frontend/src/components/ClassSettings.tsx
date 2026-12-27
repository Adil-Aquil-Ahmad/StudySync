import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GraduationCap, Loader2 } from "lucide-react";
import { changeClass, getMe } from "../api/students";

const SCHOOL_CLASSES = Array.from({ length: 12 }, (_, i) => i + 1);

/**
 * The student's class (school) or year and semester (university), and moving up. The
 * old class is kept as history: its books move to "Earlier classes" on the Books page
 * and its results stay. Loading a content pack for the next class does this by itself.
 */
export default function ClassSettings() {
  const queryClient = useQueryClient();
  const { data: profile } = useQuery({ queryKey: ["students", "me"], queryFn: getMe });
  const current = profile?.enrollments.find((e) => e.active);
  const school = current?.education_level === "school";

  const [grade, setGrade] = useState<number | null>(null);
  const [year, setYear] = useState<number | null>(null);
  const [semester, setSemester] = useState<number | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const nextGrade = Math.min(12, (current?.grade ?? 0) + 1);
  const nextSemester = (current?.semester ?? 0) + 1;
  const chosenGrade = grade ?? nextGrade;
  const chosenSemester = semester ?? nextSemester;
  const chosenYear = year ?? Math.ceil(chosenSemester / 2);

  const mutation = useMutation({
    mutationFn: () => changeClass(school ? { grade: chosenGrade } : { year: chosenYear, semester: chosenSemester }),
    onSuccess: (updated) => {
      queryClient.setQueryData(["students", "me"], updated);
      queryClient.invalidateQueries({ queryKey: ["books"] });
      const now = updated.enrollments.find((e) => e.active);
      setMessage(now ? `Now in ${now.label} (${now.academic_year}).` : "Saved.");
      setGrade(null);
      setYear(null);
      setSemester(null);
    },
    onError: () => setMessage("Could not change the class. Try again."),
  });

  if (!current) return null;

  return (
    <div className="rounded-2xl border border-slate-100 bg-white p-5 shadow-sm" data-testid="class-settings">
      <div className="mb-4 flex items-center gap-3">
        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-indigo-50">
          <GraduationCap className="h-5 w-5 text-indigo-600" />
        </div>
        <div>
          <p className="font-semibold text-slate-900">
            {school ? "Class" : "Year and semester"}: {current.label}{" "}
            <span className="font-normal text-slate-400">({current.academic_year})</span>
          </p>
          <p className="text-sm text-slate-500">
            Moving up keeps everything from before: earlier books move to "Earlier classes" on the Books page.
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        {school ? (
          <label className="flex items-center gap-2 text-sm text-slate-700">
            Move to
            <select
              aria-label="Class"
              value={chosenGrade}
              onChange={(e) => setGrade(Number(e.target.value))}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              {SCHOOL_CLASSES.map((g) => (
                <option key={g} value={g}>
                  Class {g}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <>
            <label className="flex items-center gap-2 text-sm text-slate-700">
              Year
              <input
                aria-label="Year"
                type="number"
                min={1}
                max={8}
                value={chosenYear}
                onChange={(e) => setYear(Number(e.target.value))}
                className="w-20 rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </label>
            <label className="flex items-center gap-2 text-sm text-slate-700">
              Semester
              <input
                aria-label="Semester"
                type="number"
                min={1}
                max={16}
                value={chosenSemester}
                onChange={(e) => setSemester(Number(e.target.value))}
                className="w-20 rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </label>
          </>
        )}
        <button
          type="button"
          onClick={() => mutation.mutate()}
          disabled={mutation.isPending}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
        >
          {mutation.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
          {school ? `Move to Class ${chosenGrade}` : `Move to semester ${chosenSemester}`}
        </button>
      </div>
      {message && (
        <p role="status" className="mt-3 text-sm text-slate-600">
          {message}
        </p>
      )}
    </div>
  );
}
