import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import { Camera, CheckCircle2, Download, FileText, Loader2, PenLine, Sparkles, Trash2, Upload, X } from "lucide-react";
import { getMySyllabus } from "../api/syllabus";
import { useActivityCredit } from "../hooks/useActivityCredit";
import AuthedImage from "../components/AuthedImage";
import {
  confirmQuestionPaper,
  generateQuestionPaper,
  getQuestionPaper,
  listQuestionPapers,
  parseQuestionPaper,
  type MarkingSchemeEntry,
  type PaperType,
  type ParsedQuestionPaper,
  type QuestionPaperDetail,
  type PaperSubmission,
  listSubmissions,
  submitAnswerSheets,
  submissionImagePath,
  deleteSubmission,
  markSubmissionWithAi,
  markSubmissionManually,
  downloadQuestionPaperPdf,} from "../api/questionPapers";

const PAPER_TYPES: { value: PaperType; label: string }[] = [
  { value: "midterm", label: "Mid Term" },
  { value: "endterm", label: "End Term" },
  { value: "unit_test", label: "Unit Test" },
  { value: "half_yearly", label: "Half Yearly" },
  { value: "annual", label: "Annual" },
  { value: "practice", label: "Practice" },
];

/** The mark values a paper is normally built from. */
const DEFAULT_SCHEME: MarkingSchemeEntry[] = [
  { marks: 1, count: 10 },
  { marks: 3, count: 5 },
  { marks: 5, count: 3 },
  { marks: 10, count: 2 },
];

function errorDetail(error: unknown, fallback: string): string {
  if (axios.isAxiosError(error) && error.response?.data?.detail) {
    return error.response.data.detail as string;
  }
  return fallback;
}

export default function QuestionPapers() {
  const queryClient = useQueryClient();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [subjectId, setSubjectId] = useState<number | "">("");
  const [paperType, setPaperType] = useState<PaperType>("midterm");
  const [parsed, setParsed] = useState<ParsedQuestionPaper | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [viewingPaper, setViewingPaper] = useState<QuestionPaperDetail | null>(null);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);

  // Chapters actually in this exam. Empty means the whole subject, which is the
  // right default - a trimmed syllabus is the exception, not the rule.
  const [examTopicIds, setExamTopicIds] = useState<number[]>([]);
  const [useBlueprint, setUseBlueprint] = useState(false);
  const [scheme, setScheme] = useState<MarkingSchemeEntry[]>(DEFAULT_SCHEME);
  const [durationMinutes, setDurationMinutes] = useState<number | "">(180);

  // The paper's total is defined by the scheme, so it is derived rather than typed -
  // that makes a mismatch between the two impossible.
  const schemeTotal = scheme.reduce((sum, entry) => sum + entry.marks * entry.count, 0);
  const questionCount = scheme.reduce((sum, entry) => sum + entry.count, 0);

  // Time on an open paper is recorded, but only counts once answers are uploaded.
  useActivityCredit({
    active: viewingPaper !== null,
    type: "paper",
    title: viewingPaper?.title ?? "Question paper",
    paperId: viewingPaper?.id ?? null,
  });

  const { data: syllabus } = useQuery({ queryKey: ["syllabus", "me"], queryFn: getMySyllabus });
  const subjects = syllabus?.subjects ?? [];
  const selectedSubjectTopics =
    subjects.find((s) => s.id === subjectId)?.topics ?? [];

  const { data: papers } = useQuery({
    queryKey: ["question-papers", subjectId, paperType],
    queryFn: () => listQuestionPapers(subjectId as number, paperType),
    enabled: subjectId !== "",
  });

  const parseMutation = useMutation({
    mutationFn: (file: File) => parseQuestionPaper(file, subjectId as number, paperType),
    onSuccess: (data) => {
      setParsed(data);
      setErrorMessage(null);
    },
    onError: (error) => setErrorMessage(errorDetail(error, "Could not extract this question paper.")),
  });

  const confirmMutation = useMutation({
    mutationFn: (data: ParsedQuestionPaper) => confirmQuestionPaper(subjectId as number, paperType, data),
    onSuccess: () => {
      setParsed(null);
      queryClient.invalidateQueries({ queryKey: ["question-papers", subjectId, paperType] });
    },
    onError: (error) => setErrorMessage(errorDetail(error, "Could not save this question paper.")),
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      generateQuestionPaper(
        subjectId as number,
        paperType,
        useBlueprint
          ? {
              total_marks: schemeTotal,
              scheme: scheme.filter((entry) => entry.count > 0),
              duration_minutes: durationMinutes === "" ? null : durationMinutes,
            }
          : undefined,
        examTopicIds,
      ),
    onSuccess: (data) => {
      setViewingPaper(data);
      queryClient.invalidateQueries({ queryKey: ["question-papers", subjectId, paperType] });
    },
    onError: (error) => setErrorMessage(errorDetail(error, "Could not generate a new paper.")),
  });

  const viewMutation = useMutation({
    mutationFn: (paperId: number) => getQuestionPaper(paperId),
    onSuccess: (data) => setViewingPaper(data),
  });

  const hasPastPapers = (papers ?? []).some((p) => p.source === "past");

  function updateQuestionField(index: number, field: "number" | "text" | "section", value: string) {
    if (!parsed) return;
    const questions = [...parsed.questions];
    questions[index] = { ...questions[index], [field]: value };
    setParsed({ ...parsed, questions });
  }

  function updateQuestionMarks(index: number, value: string) {
    if (!parsed) return;
    const questions = [...parsed.questions];
    questions[index] = { ...questions[index], marks: value === "" ? null : Number(value) };
    setParsed({ ...parsed, questions });
  }

  function removeQuestion(index: number) {
    if (!parsed) return;
    setParsed({ ...parsed, questions: parsed.questions.filter((_, i) => i !== index) });
  }


  async function handleDownloadPdf(paper: QuestionPaperDetail) {
    setDownloadingPdf(true);
    setPdfError(null);
    try {
      await downloadQuestionPaperPdf(paper.id, paper.title);
    } catch {
      setPdfError("Could not build the PDF. Please try again.");
    } finally {
      setDownloadingPdf(false);
    }
  }

  return (
    <div className="mx-auto max-w-4xl p-8">
      <div className="mb-6 flex items-center gap-2">
        <FileText className="h-6 w-6 text-indigo-600" />
        <h1 className="text-2xl font-bold text-slate-900">Question Paper Builder</h1>
      </div>
      <p className="mb-6 text-sm text-slate-500">
        Upload past mid-term or end-term papers for a subject, then generate a brand-new paper in the same
        pattern.
      </p>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div>
          <label className="text-xs font-medium text-slate-500" htmlFor="qp-subject">
            Subject
          </label>
          <select
            id="qp-subject"
            name="qp-subject"
            className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
            value={subjectId}
            onChange={(e) => {
              setExamTopicIds([]); // chapters belong to a subject; never carry them over
              setSubjectId(e.target.value ? Number(e.target.value) : "");
              setParsed(null);
              setViewingPaper(null);
            }}
          >
            <option value="">Select a subject</option>
            {subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.code})
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="text-xs font-medium text-slate-500" htmlFor="qp-type">
            Paper type
          </label>
          <select
            id="qp-type"
            name="qp-type"
            className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
            value={paperType}
            onChange={(e) => {
              setPaperType(e.target.value as PaperType);
              setParsed(null);
              setViewingPaper(null);
            }}
          >
            {PAPER_TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </div>
      </div>

      {subjectId === "" && (
        <p className="mt-6 text-sm text-slate-400">Select a subject and paper type to get started.</p>
      )}

      {subjectId !== "" && !parsed && (
        <>
          <div className="mt-6 rounded-xl border-2 border-dashed border-slate-200 p-8 text-center">
            <Upload className="mx-auto h-8 w-8 text-slate-300" />
            <p className="mt-2 text-sm text-slate-600">Upload a past question paper (PDF or image) - optional if you generate from a marking scheme</p>
            <input
              ref={fileInputRef}
              id="qp-upload"
              name="qp-upload"
              type="file"
              accept=".pdf,image/png,image/jpeg,image/webp"
              className="mt-3 text-sm"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) parseMutation.mutate(file);
              }}
            />
            {parseMutation.isPending && (
              <p className="mt-3 flex items-center justify-center gap-2 text-sm text-indigo-600">
                <Loader2 className="h-4 w-4 animate-spin" />
                Extracting questions...
              </p>
            )}
          </div>

          <div className="mt-6 rounded-xl border border-slate-200 p-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="text-sm font-semibold text-slate-900">Chapters in this exam</p>
                <p className="text-xs text-slate-500">
                  {examTopicIds.length === 0
                    ? "All chapters included. Tick chapters to limit the paper to them."
                    : `${examTopicIds.length} of ${selectedSubjectTopics.length} chapters selected.`}
                </p>
              </div>
              <div className="flex gap-2 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setExamTopicIds(selectedSubjectTopics.map((t) => t.id))}
                  className="rounded border border-slate-300 px-2 py-1 text-slate-600 hover:bg-slate-50"
                >
                  Select all
                </button>
                <button
                  type="button"
                  onClick={() => setExamTopicIds([])}
                  className="rounded border border-slate-300 px-2 py-1 text-slate-600 hover:bg-slate-50"
                >
                  Clear
                </button>
              </div>
            </div>

            {selectedSubjectTopics.length === 0 ? (
              <p className="text-xs text-slate-400">This subject has no chapters yet.</p>
            ) : (
              <div className="max-h-48 space-y-1 overflow-y-auto">
                {selectedSubjectTopics.map((topic) => {
                  const checked = examTopicIds.includes(topic.id);
                  return (
                    <label
                      key={topic.id}
                      className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-sm hover:bg-slate-50"
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          setExamTopicIds((prev) =>
                            checked ? prev.filter((id) => id !== topic.id) : [...prev, topic.id],
                          )
                        }
                        className="h-4 w-4 rounded border-slate-300"
                      />
                      {topic.module && (
                        <span className="w-8 shrink-0 font-mono text-xs text-slate-400">{topic.module}</span>
                      )}
                      <span className="truncate text-slate-700">{topic.title}</span>
                    </label>
                  );
                })}
              </div>
            )}
          </div>

          <div className="mt-6 rounded-xl bg-indigo-50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-sm font-semibold text-slate-900">Generate a new paper</p>
                <p className="text-xs text-slate-500">
                  {useBlueprint
                    ? "Built to the marking scheme below. No past papers needed."
                    : hasPastPapers
                      ? "Uses the pattern from your uploaded past papers of this type."
                      : "No past papers of this type yet - switch to a marking scheme instead."}
                </p>
              </div>

              <div className="flex shrink-0 rounded-lg border border-indigo-200 bg-white p-0.5 text-xs font-semibold">
                <button
                  type="button"
                  onClick={() => setUseBlueprint(false)}
                  className={`rounded-md px-3 py-1.5 ${!useBlueprint ? "bg-indigo-600 text-white" : "text-slate-600"}`}
                >
                  From past papers
                </button>
                <button
                  type="button"
                  onClick={() => setUseBlueprint(true)}
                  className={`rounded-md px-3 py-1.5 ${useBlueprint ? "bg-indigo-600 text-white" : "text-slate-600"}`}
                >
                  From marking scheme
                </button>
              </div>
            </div>

            {useBlueprint && (
              <div className="mt-4 rounded-lg border border-indigo-200 bg-white p-4">
                <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
                  <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Marking scheme</p>
                  <label className="text-xs font-medium text-slate-500">
                    Duration (minutes)
                    <input
                      type="number"
                      min={1}
                      value={durationMinutes}
                      onChange={(e) =>
                        setDurationMinutes(e.target.value === "" ? "" : Number(e.target.value))
                      }
                      className="ml-2 w-20 rounded-lg border border-slate-200 px-2 py-1 text-sm text-slate-900"
                    />
                  </label>
                </div>

                <div className="space-y-2">
                  {scheme.map((entry, index) => (
                    <div key={index} className="flex flex-wrap items-center gap-2 text-sm">
                      <input
                        type="number"
                        min={1}
                        value={entry.count}
                        onChange={(e) => {
                          const next = [...scheme];
                          next[index] = { ...entry, count: Math.max(0, Number(e.target.value)) };
                          setScheme(next);
                        }}
                        className="w-16 rounded-lg border border-slate-200 px-2 py-1 text-slate-900"
                      />
                      <span className="text-slate-500">questions of</span>
                      <input
                        type="number"
                        min={1}
                        value={entry.marks}
                        onChange={(e) => {
                          const next = [...scheme];
                          next[index] = { ...entry, marks: Math.max(1, Number(e.target.value)) };
                          setScheme(next);
                        }}
                        className="w-16 rounded-lg border border-slate-200 px-2 py-1 text-slate-900"
                      />
                      <span className="text-slate-500">marks</span>
                      <span className="ml-auto font-mono text-xs text-slate-400">
                        = {entry.marks * entry.count}
                      </span>
                      <button
                        type="button"
                        onClick={() => setScheme(scheme.filter((_, i) => i !== index))}
                        className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                        aria-label="Remove this row"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ))}
                </div>

                <button
                  type="button"
                  onClick={() => setScheme([...scheme, { marks: 2, count: 1 }])}
                  className="mt-2 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
                >
                  + Add a mark value
                </button>

                <div className="mt-3 flex items-center justify-between border-t border-slate-100 pt-3 text-sm">
                  <span className="text-slate-500">{questionCount} questions</span>
                  <span className="font-semibold text-slate-900">Total: {schemeTotal} marks</span>
                </div>
              </div>
            )}

            <div className="mt-4 flex justify-end">
              <button
                onClick={() => generateMutation.mutate()}
                disabled={
                  generateMutation.isPending ||
                  (useBlueprint ? schemeTotal <= 0 || questionCount <= 0 : !hasPastPapers)
                }
                className="flex shrink-0 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {generateMutation.isPending ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Sparkles className="h-4 w-4" />
                )}
                Generate New Paper
              </button>
            </div>
          </div>
        </>
      )}

      {errorMessage && (
        <div className="mt-4 rounded-lg bg-red-50 px-4 py-3 text-sm text-red-700">{errorMessage}</div>
      )}

      {parsed && (
        <div className="mt-6 space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-medium text-slate-500" htmlFor="qp-title">
                Paper title
              </label>
              <input
                id="qp-title"
                name="qp-title"
                className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                value={parsed.title}
                onChange={(e) => setParsed({ ...parsed, title: e.target.value })}
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-500" htmlFor="qp-total-marks">
                Total marks
              </label>
              <input
                id="qp-total-marks"
                name="qp-total-marks"
                type="number"
                className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-2 text-sm"
                value={parsed.total_marks ?? ""}
                onChange={(e) =>
                  setParsed({ ...parsed, total_marks: e.target.value === "" ? null : Number(e.target.value) })
                }
              />
            </div>
          </div>

          <div className="space-y-2">
            {parsed.questions.map((q, index) => (
              <div key={index} className="flex gap-2 rounded-lg border border-slate-100 bg-slate-50 p-3">
                <div className="w-16 shrink-0">
                  <input
                    aria-label={`Question ${index + 1} number`}
                    className="w-full rounded border border-slate-200 px-2 py-1 text-sm font-semibold"
                    value={q.number}
                    onChange={(e) => updateQuestionField(index, "number", e.target.value)}
                  />
                </div>
                <div className="flex-1 space-y-1">
                  <textarea
                    aria-label={`Question ${index + 1} text`}
                    className="w-full rounded border border-slate-200 px-2 py-1 text-sm"
                    rows={2}
                    value={q.text}
                    onChange={(e) => updateQuestionField(index, "text", e.target.value)}
                  />
                  <div className="flex gap-2">
                    <input
                      aria-label={`Question ${index + 1} section`}
                      placeholder="Section"
                      className="w-1/2 rounded border border-slate-200 px-2 py-1 text-xs"
                      value={q.section ?? ""}
                      onChange={(e) => updateQuestionField(index, "section", e.target.value)}
                    />
                    <input
                      aria-label={`Question ${index + 1} marks`}
                      placeholder="Marks"
                      type="number"
                      className="w-1/2 rounded border border-slate-200 px-2 py-1 text-xs"
                      value={q.marks ?? ""}
                      onChange={(e) => updateQuestionMarks(index, e.target.value)}
                    />
                  </div>
                </div>
                <button
                  onClick={() => removeQuestion(index)}
                  aria-label={`Remove question ${index + 1}`}
                  className="shrink-0 text-slate-400 hover:text-red-500"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              onClick={() => setParsed(null)}
              className="rounded-lg border border-slate-200 px-4 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50"
            >
              Start over
            </button>
            <button
              onClick={() => confirmMutation.mutate(parsed)}
              disabled={confirmMutation.isPending}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {confirmMutation.isPending ? "Saving..." : "Confirm & Save"}
            </button>
          </div>
        </div>
      )}

      {subjectId !== "" && !parsed && (papers?.length ?? 0) > 0 && (
        <div className="mt-8">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Saved papers</h2>
          <div className="space-y-2">
            {papers!.map((p) => (
              <button
                key={p.id}
                onClick={() => viewMutation.mutate(p.id)}
                className="flex w-full items-center justify-between rounded-xl border border-slate-100 bg-white px-4 py-3 text-left hover:border-indigo-200"
              >
                <div>
                  <p className="text-sm font-semibold text-slate-900">{p.title}</p>
                  <p className="text-xs text-slate-500">
                    {p.total_marks != null ? `${p.total_marks} marks` : "Marks not specified"} ·{" "}
                    {new Date(p.created_at).toLocaleDateString()}
                  </p>
                </div>
                <span
                  className={`shrink-0 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                    p.source === "generated" ? "bg-indigo-50 text-indigo-700" : "bg-slate-100 text-slate-600"
                  }`}
                >
                  {p.source === "generated" ? "Generated" : "Past paper"}
                </span>
              </button>
            ))}
          </div>
        </div>
      )}

      {viewingPaper && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white p-6 shadow-2xl">
            <div className="mb-4 flex items-start justify-between gap-3">
              <div>
                <h2 className="text-lg font-bold text-slate-900">{viewingPaper.title}</h2>
                <p className="text-xs text-slate-500">
                  {viewingPaper.total_marks != null ? `${viewingPaper.total_marks} marks` : ""}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <button
                  onClick={() => handleDownloadPdf(viewingPaper)}
                  disabled={downloadingPdf}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  {downloadingPdf ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <Download className="h-3.5 w-3.5" />
                  )}
                  {downloadingPdf ? "Preparing..." : "Download PDF"}
                </button>
                <button onClick={() => setViewingPaper(null)} aria-label="Close">
                  <X className="h-5 w-5 text-slate-400 hover:text-slate-600" />
                </button>
              </div>
            </div>
            {pdfError && <p className="mb-3 text-xs text-rose-600">{pdfError}</p>}
            <div className="space-y-3">
              {viewingPaper.questions.map((q) => (
                <div key={q.id} className="rounded-lg border border-slate-100 bg-slate-50 p-3">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="text-sm font-semibold text-slate-800">
                      {q.number}. {q.section && <span className="font-normal text-slate-400">({q.section})</span>}
                    </p>
                    {q.marks != null && <span className="shrink-0 text-xs text-slate-500">{q.marks} marks</span>}
                  </div>
                  <p className="mt-1 text-sm text-slate-700">{q.text}</p>
                  {q.expects_diagram && (
                    <span className="mt-2 inline-flex items-center gap-1 rounded-full bg-indigo-50 px-2 py-0.5 text-[11px] font-medium text-indigo-700">
                      <PenLine className="h-3 w-3" /> Needs a drawing
                    </span>
                  )}
                </div>
              ))}
            </div>

            <AnswerSheetPanel paper={viewingPaper} />
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * Answer sheets for a paper.
 *
 * Pages are staged locally first and submitted together, so one attempt is one
 * submission. Picking files one at a time previously created a separate attempt per
 * photo, which made the history unreadable.
 */
function AnswerSheetPanel({ paper }: { paper: QuestionPaperDetail }) {
  const paperId = paper.id;
  const queryClient = useQueryClient();
  const inputRef = useRef<HTMLInputElement>(null);
  const [staged, setStaged] = useState<File[]>([]);
  const [previews, setPreviews] = useState<string[]>([]);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [reviewing, setReviewing] = useState<{ attempt: PaperSubmission; number: number } | null>(null);
  const [lightbox, setLightbox] = useState<number | null>(null);
  const [markingManually, setMarkingManually] = useState<PaperSubmission | null>(null);
  const [manualMarks, setManualMarks] = useState<Record<string, number>>({});
  const [manualCode, setManualCode] = useState("");
  const [markError, setMarkError] = useState<string | null>(null);

  function invalidate() {
    queryClient.invalidateQueries({ queryKey: ["question-papers", paperId, "submissions"] });
    // A strong score completes chapters, so the syllabus view is now stale.
    queryClient.invalidateQueries({ queryKey: ["syllabus", "me"] });
  }

  const deleteMutation = useMutation({
    mutationFn: deleteSubmission,
    onSuccess: invalidate,
    onError: (error) => setMarkError(errorDetail(error, "Could not delete that attempt.")),
  });

  const markAiMutation = useMutation({
    mutationFn: markSubmissionWithAi,
    onSuccess: () => { setMarkError(null); invalidate(); },
    onError: (error) => setMarkError(errorDetail(error, "Could not mark that attempt.")),
  });

  const markManualMutation = useMutation({
    mutationFn: async (attempt: PaperSubmission) =>
      // The backend verifies the code, so it is sent rather than checked here.
      markSubmissionManually(
        attempt.id,
        manualCode,
        paper.questions.map((q) => ({
          number: q.number,
          awarded_marks: manualMarks[q.number] ?? 0,
        })),
      ),
    onSuccess: () => {
      setMarkingManually(null);
      setManualMarks({});
      setManualCode("");
      setMarkError(null);
      invalidate();
    },
    onError: (error) => setMarkError(errorDetail(error, "Could not save those marks.")),
  });

  const { data: submissions } = useQuery({
    queryKey: ["question-papers", paperId, "submissions"],
    queryFn: () => listSubmissions(paperId),
  });

  // Previews are blob URLs; revoke them when the staged set changes or we unmount.
  useEffect(() => {
    const urls = staged.map((file) => URL.createObjectURL(file));
    setPreviews(urls);
    return () => urls.forEach((url) => URL.revokeObjectURL(url));
  }, [staged]);

  const submitMutation = useMutation({
    mutationFn: () => submitAnswerSheets(paperId, staged),
    onSuccess: () => {
      setStaged([]);
      setUploadError(null);
      queryClient.invalidateQueries({ queryKey: ["question-papers", paperId, "submissions"] });
    },
    onError: (error) => setUploadError(errorDetail(error, "Could not save those photos.")),
  });

  const attempts = submissions ?? [];

  return (
    <div className="mt-6 rounded-xl border border-slate-200 p-4">
      <div className="mb-1 flex items-center gap-2">
        <Camera className="h-4 w-4 text-indigo-600" />
        <h3 className="text-sm font-semibold text-slate-900">Your answers</h3>
      </div>
      <p className="mb-3 text-xs text-slate-500">
        Solve the paper, photograph every page, then submit them together as one attempt.
      </p>

      <input
        ref={inputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/heic"
        multiple
        className="hidden"
        onChange={(e) => {
          const picked = Array.from(e.target.files ?? []);
          if (picked.length > 0) setStaged((prev) => [...prev, ...picked]);
          e.target.value = "";
        }}
      />

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => inputRef.current?.click()}
          className="inline-flex items-center gap-2 rounded-lg border border-indigo-300 px-3 py-2 text-sm font-semibold text-indigo-700 hover:bg-indigo-50"
        >
          <Upload className="h-4 w-4" /> Add pages
        </button>
        <button
          type="button"
          onClick={() => submitMutation.mutate()}
          disabled={staged.length === 0 || submitMutation.isPending}
          className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
        >
          {submitMutation.isPending ? (
            <><Loader2 className="h-4 w-4 animate-spin" /> Submitting...</>
          ) : (
            <>Submit {staged.length > 0 ? `${staged.length} page${staged.length === 1 ? "" : "s"}` : "answers"}</>
          )}
        </button>
      </div>

      {staged.length > 0 && (
        <div className="mt-3">
          <p className="mb-1 text-xs font-medium text-slate-500">Ready to submit - page order as shown</p>
          <div className="flex flex-wrap gap-2">
            {previews.map((url, index) => (
              <div key={url} className="relative">
                <img src={url} alt={`Page ${index + 1}`} className="h-24 w-20 rounded border border-slate-200 object-cover" />
                <span className="absolute left-1 top-1 rounded bg-slate-900/70 px-1 text-[10px] text-white">
                  {index + 1}
                </span>
                <button
                  type="button"
                  onClick={() => setStaged((prev) => prev.filter((_, i) => i !== index))}
                  className="absolute -right-1 -top-1 rounded-full bg-white p-0.5 text-slate-400 shadow hover:text-rose-600"
                  aria-label={`Remove page ${index + 1}`}
                >
                  <X className="h-3 w-3" />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {uploadError && <p className="mt-2 text-sm text-red-600">{uploadError}</p>}
      {markError && !markingManually && <p className="mt-2 text-sm text-red-600">{markError}</p>}

      <div className="mt-4 border-t border-slate-100 pt-3">
        <p className="mb-2 text-xs font-semibold text-slate-700">
          Attempts {attempts.length > 0 && <span className="font-normal text-slate-400">({attempts.length})</span>}
        </p>
        {attempts.length === 0 ? (
          <p className="text-xs text-slate-400">No attempts submitted yet.</p>
        ) : (
          <ul className="space-y-3">
            {attempts.map((attempt, index) => {
              // Newest first, so the oldest attempt is number 1.
              const attemptNumber = attempts.length - index;
              return (
                <li key={attempt.id} className="rounded-lg border border-slate-200 p-3">
                  <div className="mb-2 flex items-baseline justify-between gap-2">
                    <p className="text-sm font-semibold text-slate-800">
                      Attempt {attemptNumber}
                      <span className="ml-2 text-xs font-normal text-slate-400">
                        {new Date(attempt.created_at).toLocaleString()}
                      </span>
                    </p>
                    <span className="shrink-0 text-xs text-slate-500">
                      {attempt.images.length} page{attempt.images.length === 1 ? "" : "s"}
                    </span>
                  </div>

                  {attempt.score_percent != null ? (
                    <div
                      className={`mb-2 rounded-lg px-3 py-2 text-sm ${
                        attempt.score_percent >= 80
                          ? "bg-emerald-50 text-emerald-800"
                          : "bg-slate-50 text-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold">
                          {attempt.awarded_marks} / {attempt.total_marks} &middot; {attempt.score_percent}%
                        </span>
                        <span className="text-xs">
                          {attempt.marked_by === "ai" ? "Marked by AI" : "Marked by parent"}
                        </span>
                      </div>
                      {attempt.score_percent >= 80 && (
                        <p className="mt-1 flex items-center gap-1 text-xs">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Chapters in this paper marked complete.
                        </p>
                      )}
                      {attempt.feedback && <p className="mt-1 text-xs">{attempt.feedback}</p>}
                    </div>
                  ) : (
                    <div className="mb-2 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => markAiMutation.mutate(attempt.id)}
                        disabled={markAiMutation.isPending}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                      >
                        {markAiMutation.isPending && markAiMutation.variables === attempt.id ? (
                          <><Loader2 className="h-3.5 w-3.5 animate-spin" /> Reading pages...</>
                        ) : (
                          <><Sparkles className="h-3.5 w-3.5" /> Mark with AI</>
                        )}
                      </button>
                      <button
                        type="button"
                        onClick={() => setMarkingManually(attempt)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        <PenLine className="h-3.5 w-3.5" /> Mark manually
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteMutation.mutate(attempt.id)}
                        disabled={deleteMutation.isPending}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-500 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-60"
                      >
                        <Trash2 className="h-3.5 w-3.5" /> Delete
                      </button>
                    </div>
                  )}

                  <div className="flex flex-wrap gap-2">
                    {attempt.images.map((image, pageIndex) => (
                      <button
                        key={image.id}
                        type="button"
                        onClick={() => {
                          setReviewing({ attempt, number: attemptNumber });
                          setLightbox(pageIndex);
                        }}
                        className="group relative"
                        title={`Attempt ${attemptNumber} page ${pageIndex + 1}`}
                      >
                        <AuthedImage
                          path={submissionImagePath(image.id)}
                          alt={`Attempt ${attemptNumber} page ${pageIndex + 1}`}
                          className="h-24 w-20 rounded border border-slate-200 object-cover group-hover:border-indigo-400"
                        />
                        <span className="absolute inset-x-0 bottom-0 rounded-b bg-slate-900/60 py-0.5 text-center text-[10px] text-white">
                          Page {pageIndex + 1}
                        </span>
                      </button>
                    ))}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {markingManually && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/70 p-4">
          <div className="flex max-h-[85vh] w-full max-w-lg flex-col rounded-xl bg-white">
            <div className="border-b border-slate-100 px-5 py-3">
              <h3 className="text-base font-bold text-slate-900">Mark manually</h3>
              <p className="text-xs text-slate-500">
                Enter the marks for each question. Confirming needs the parent code.
              </p>
            </div>
            <div className="flex-1 space-y-2 overflow-y-auto p-4">
              {paper.questions.map((q) => (
                <div key={q.id} className="flex items-center gap-3">
                  <span className="w-8 shrink-0 text-sm font-semibold text-slate-700">{q.number}.</span>
                  <span className="min-w-0 flex-1 truncate text-xs text-slate-500">{q.text}</span>
                  <input
                    type="number"
                    min={0}
                    max={q.marks ?? undefined}
                    value={manualMarks[q.number] ?? ""}
                    onChange={(e) =>
                      setManualMarks((prev) => ({ ...prev, [q.number]: Number(e.target.value) }))
                    }
                    className="w-16 rounded border border-slate-300 px-2 py-1 text-right text-sm"
                  />
                  <span className="w-10 shrink-0 text-xs text-slate-400">/ {q.marks ?? 0}</span>
                </div>
              ))}
            </div>
            <div className="border-t border-slate-100 px-4 py-3">
              <label className="text-xs font-medium text-slate-600">
                Parent code
                <input
                  type="password"
                  value={manualCode}
                  onChange={(e) => setManualCode(e.target.value)}
                  placeholder="Required to save marks"
                  className="mt-1 w-full rounded border border-slate-300 px-3 py-2 text-sm"
                />
              </label>
            </div>
            {markError && <p className="px-4 pb-2 text-sm text-red-600">{markError}</p>}
            <div className="flex justify-end gap-2 border-t border-slate-100 px-5 py-3">
              <button
                type="button"
                onClick={() => { setMarkingManually(null); setMarkError(null); setManualCode(""); }}
                className="rounded-lg border border-slate-300 px-4 py-2 text-sm text-slate-700"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => markManualMutation.mutate(markingManually)}
                disabled={markManualMutation.isPending || manualCode.trim().length === 0}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-60"
              >
                {markManualMutation.isPending ? "Saving..." : "Save marks"}
              </button>
            </div>
          </div>
        </div>
      )}

      {reviewing && lightbox !== null && reviewing.attempt.images[lightbox] && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-slate-900/80 p-4">
          <div className="flex max-h-[92vh] w-full max-w-3xl flex-col rounded-xl bg-white">
            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-2">
              <p className="text-sm font-semibold text-slate-800">
                Attempt {reviewing.number} &mdash; page {lightbox + 1} of {reviewing.attempt.images.length}
              </p>
              <button
                type="button"
                onClick={() => { setReviewing(null); setLightbox(null); }}
                className="rounded border border-slate-300 p-1 text-slate-500 hover:bg-slate-50"
                aria-label="Close"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 overflow-auto bg-slate-100 p-3">
              <AuthedImage
                path={submissionImagePath(reviewing.attempt.images[lightbox].id)}
                alt={`Answer page ${lightbox + 1}`}
                className="mx-auto max-h-[70vh] rounded object-contain"
              />
            </div>
            <div className="flex items-center justify-between border-t border-slate-100 px-4 py-2">
              <button
                type="button"
                onClick={() => setLightbox((p) => Math.max(0, (p ?? 0) - 1))}
                disabled={lightbox === 0}
                className="rounded border border-slate-300 px-3 py-1 text-sm disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                onClick={() => setLightbox((p) => Math.min(reviewing.attempt.images.length - 1, (p ?? 0) + 1))}
                disabled={lightbox >= reviewing.attempt.images.length - 1}
                className="rounded border border-slate-300 px-3 py-1 text-sm disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
