import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import KnowledgeMapPanel from "../components/KnowledgeMapPanel";
import { BookOpen, FileText, Loader2, Trash2, Upload } from "lucide-react";
import ChapterReader from "../components/ChapterReader";
import QuestionBankPanel from "../components/QuestionBankPanel";
import { describeImport, importBankUrl } from "../api/questionBank";
import {
  confirmBook,
  deleteBook,
  extractChapterContent,
  getBook,
  listBooks,
  previewBook,
  GRADES,
  type ChapterPublic,
  type ExtractedBook,
} from "../api/books";
import { getMe } from "../api/students";

function errorDetail(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  return fallback;
}

export default function Books() {
  const queryClient = useQueryClient();
  const previewInputRef = useRef<HTMLInputElement>(null);
  const contentInputRef = useRef<HTMLInputElement>(null);

  const [draft, setDraft] = useState<ExtractedBook | null>(null);
  // The file behind the draft. Saving attaches it straight away, so the book is not
  // left with chapter titles but "no text yet" until the same PDF is chosen again.
  const [draftFile, setDraftFile] = useState<File | null>(null);
  const [grade, setGrade] = useState<number>(8);
  const [selectedBookId, setSelectedBookId] = useState<number | null>(null);
  const [openChapter, setOpenChapter] = useState<ChapterPublic | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  // Optional extra-questions site for the book, imported right after it is saved.
  const [bankUrl, setBankUrl] = useState("");
  // Deleting a book throws away its quizzes and attempts too, so it asks first.
  const [confirmingDelete, setConfirmingDelete] = useState<number | null>(null);

  const { data: books } = useQuery({ queryKey: ["books"], queryFn: listBooks });
  const { data: profile } = useQuery({ queryKey: ["students", "me"], queryFn: getMe });
  // After moving up a class, last year's books stay but are folded away below.
  const currentGrade = profile?.enrollments.find((e) => e.active && e.education_level === "school")?.grade ?? null;
  const isEarlier = (b: { grade: number | null }) => currentGrade !== null && b.grade !== null && b.grade < currentGrade;
  const currentBooks = (books ?? []).filter((b) => !isEarlier(b));
  const earlierBooks = (books ?? []).filter(isEarlier);
  const [showEarlier, setShowEarlier] = useState(false);

  const { data: book } = useQuery({
    queryKey: ["books", selectedBookId],
    queryFn: () => getBook(selectedBookId as number),
    enabled: selectedBookId !== null,
  });

  const previewMutation = useMutation({
    mutationFn: previewBook,
    onSuccess: (extracted) => {
      setDraft(extracted);
      if (extracted.grade && GRADES.includes(extracted.grade)) setGrade(extracted.grade);
      setErrorMessage(null);
    },
    onError: (e) => setErrorMessage(errorDetail(e, "Could not read that book.")),
  });

  const confirmMutation = useMutation({
    mutationFn: () =>
      confirmBook({
        book_title: draft!.book_title,
        subject_code: draft!.subject_code,
        grade,
        chapters: draft!.chapters,
      }),
    onSuccess: (result) => {
      setDraft(null);
      setSelectedBookId(result.book_id);
      setNotice(`Saved ${result.chapters_created} chapters.`);
      if (draftFile) contentMutation.mutate({ bookId: result.book_id, file: draftFile });
      setDraftFile(null);
      if (bankUrl.trim()) {
        const url = bankUrl.trim();
        setBankUrl("");
        importBankUrl(result.book_id, url)
          .then((results) => setNotice(`Saved ${result.chapters_created} chapters. Question bank: ${describeImport(results)}`))
          .catch((e) => setErrorMessage(errorDetail(e, "The book is saved, but its question bank could not be imported.")))
          .finally(() => queryClient.invalidateQueries({ queryKey: ["question-bank", result.book_id] }));
      }
      queryClient.invalidateQueries({ queryKey: ["books"] });
      queryClient.invalidateQueries({ queryKey: ["syllabus", "me"] });
      queryClient.invalidateQueries({ queryKey: ["knowledge-graph"] });
    },
    onError: (e) => setErrorMessage(errorDetail(e, "Could not save the book.")),
  });

  // The server extracts a few chapters per request on purpose, so we loop until every
  // chapter has text. Each round-trip is short, and whatever has been extracted is
  // already saved - closing the tab half way just means resuming later.
  const contentMutation = useMutation({
    mutationFn: async ({ bookId, file }: { bookId: number; file: File }) => {
      // Right after saving, the book's details have not loaded yet; the first response
      // carries them, so the total is taken from it when needed.
      const known = bookId === selectedBookId ? book?.chapters : undefined;
      let total = (known ?? []).filter((c) => !c.has_content).length;
      setProgress({ done: 0, total });

      let latest = await extractChapterContent(bookId, file);
      if (!known) total = latest.chapters.length;
      let remaining = latest.chapters.filter((c) => !c.has_content).length;
      setProgress({ done: total - remaining, total });

      // Stop if a round makes no progress, otherwise a permanently failing chapter loops forever.
      while (remaining > 0) {
        const before = remaining;
        latest = await extractChapterContent(bookId, file);
        remaining = latest.chapters.filter((c) => !c.has_content).length;
        setProgress({ done: total - remaining, total });
        if (remaining >= before) break;
      }
      return latest;
    },
    onSuccess: (updated, { bookId }) => {
      const withText = updated.chapters.filter((c) => c.has_content).length;
      const stalled = updated.chapters.length - withText;
      setNotice(
        stalled === 0
          ? `Extracted text for all ${withText} chapters.`
          : `Extracted ${withText} of ${updated.chapters.length} chapters. ${stalled} could not be read - try those again.`,
      );
      setProgress(null);
      queryClient.invalidateQueries({ queryKey: ["books", bookId] });
      queryClient.invalidateQueries({ queryKey: ["books"] });
      // New chapter text changes what the concept map can analyse.
      queryClient.invalidateQueries({ queryKey: ["knowledge-graph"] });
      setErrorMessage(null);
    },
    onError: (e) => {
      setProgress(null);
      setErrorMessage(errorDetail(e, "Could not extract chapter content."));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: deleteBook,
    onSuccess: (_result, bookId) => {
      setConfirmingDelete(null);
      setOpenChapter(null);
      if (selectedBookId === bookId) setSelectedBookId(null);
      setNotice("Book deleted.");
      queryClient.invalidateQueries({ queryKey: ["books"] });
      queryClient.invalidateQueries({ queryKey: ["syllabus", "me"] });
      queryClient.invalidateQueries({ queryKey: ["knowledge-graph"] });
    },
    onError: (e) => setErrorMessage(errorDetail(e, "Could not delete that book.")),
  });

  const chaptersMissingContent = (book?.chapters ?? []).filter((c) => !c.has_content).length;

  return (
    <div className="mx-auto max-w-5xl space-y-6 p-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">Books</h1>
        <p className="mt-1 text-sm text-slate-500">
          Upload a textbook PDF. Its chapters become study topics you can quiz on, find videos for, and build
          question papers from.
        </p>
      </div>

      {errorMessage && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          {errorMessage}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-700">
          {notice}
        </div>
      )}

      <KnowledgeMapPanel />

      {/* ---------- upload ---------- */}
      {!draft && (
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Add a book</h2>
          <input
            ref={previewInputRef}
            type="file"
            accept="application/pdf,image/png,image/jpeg,image/webp"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) {
                setDraftFile(file);
                previewMutation.mutate(file);
              }
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={() => previewInputRef.current?.click()}
            disabled={previewMutation.isPending}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {previewMutation.isPending ? (
              <><Loader2 className="h-4 w-4 animate-spin" /> Reading the book…</>
            ) : (
              <><Upload className="h-4 w-4" /> Upload book PDF</>
            )}
          </button>
          <p className="mt-2 text-xs text-slate-500">
            We read the chapter list first. Chapter text is pulled in afterwards, a few chapters at a time -
            it keeps what it has finished, so you can stop and resume.
          </p>
        </section>
      )}

      {/* ---------- review extracted chapters ---------- */}
      {draft && (
        <section className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">
            Review {draft.chapters.length} chapters before saving
          </h2>
          <div className="mb-4 grid gap-3 sm:grid-cols-3">
            <label className="text-xs font-medium text-slate-600">
              Book title
              <input
                value={draft.book_title}
                onChange={(e) => setDraft({ ...draft, book_title: e.target.value })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </label>
            <label className="text-xs font-medium text-slate-600">
              Subject code
              <input
                value={draft.subject_code}
                onChange={(e) => setDraft({ ...draft, subject_code: e.target.value.toUpperCase() })}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              />
            </label>
            <label className="text-xs font-medium text-slate-600">
              Class
              <select
                value={grade}
                onChange={(e) => setGrade(Number(e.target.value))}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-900"
              >
                {GRADES.map((g) => (
                  <option key={g} value={g}>Class {g}</option>
                ))}
              </select>
            </label>
          </div>

          <ul className="mb-4 max-h-72 space-y-1 overflow-y-auto rounded-lg border border-slate-200 bg-white p-2">
            {draft.chapters.map((chapter, index) => (
              <li key={index} className="flex gap-3 rounded px-2 py-1.5 text-sm">
                <span className="w-10 shrink-0 font-mono text-xs text-slate-400">{chapter.number}</span>
                <div className="min-w-0">
                  <input
                    value={chapter.title}
                    onChange={(e) => {
                      const chapters = [...draft.chapters];
                      chapters[index] = { ...chapter, title: e.target.value };
                      setDraft({ ...draft, chapters });
                    }}
                    className="w-full border-0 bg-transparent p-0 font-medium text-slate-900 focus:outline-none"
                  />
                  {chapter.summary && <p className="truncate text-xs text-slate-500">{chapter.summary}</p>}
                </div>
              </li>
            ))}
          </ul>

          <label className="mb-4 block text-xs font-medium text-slate-600">
            Question bank website (optional)
            <input
              type="url"
              value={bankUrl}
              onChange={(e) => setBankUrl(e.target.value)}
              placeholder="e.g. https://www.learncbse.in/extra-questions-for-class-6-science/"
              className="mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
            />
            <span className="mt-1 block font-normal text-slate-500">
              A page of extra questions, or one listing every chapter. These are the backup questions used when the AI
              keys run out. You can add more later.
            </span>
          </label>

          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => confirmMutation.mutate()}
              disabled={confirmMutation.isPending}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {confirmMutation.isPending ? "Saving…" : `Save ${draft.chapters.length} chapters`}
            </button>
            <button
              type="button"
              onClick={() => setDraft(null)}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
          </div>
        </section>
      )}

      {/* ---------- saved books ---------- */}
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">Your books</h2>
        {(books ?? []).length === 0 ? (
          <p className="text-sm text-slate-500">No books yet.</p>
        ) : (
          <>
          {[currentBooks, ...(showEarlier ? [earlierBooks] : [])].map((group, index) => (
          <div key={index} className={index ? "mt-3 border-t border-slate-100 pt-3" : ""}>
          {index === 1 && <p className="mb-2 text-xs font-semibold uppercase text-slate-400">Earlier classes</p>}
          <div className="flex flex-wrap gap-2">
            {group.map((b) => (

              <div
                key={b.id}
                className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-sm ${
                  selectedBookId === b.id
                    ? "border-indigo-500 bg-indigo-50 text-indigo-700"
                    : "border-slate-200 text-slate-700"
                }`}
              >
                <button
                  type="button"
                  onClick={() => { setSelectedBookId(b.id); setOpenChapter(null); setNotice(null); }}
                  className="flex items-center gap-2"
                >
                  <BookOpen className="h-4 w-4" />
                  <span className="font-medium">{b.name}</span>
                  <span className="text-xs text-slate-500">
                    Class {b.grade} · {b.chapter_count} ch
                  </span>
                </button>

                {confirmingDelete === b.id ? (
                  <span className="ml-1 flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => deleteMutation.mutate(b.id)}
                      disabled={deleteMutation.isPending}
                      className="rounded bg-rose-600 px-2 py-0.5 text-xs font-semibold text-white hover:bg-rose-700 disabled:opacity-60"
                    >
                      {deleteMutation.isPending ? "Deleting…" : "Delete"}
                    </button>
                    <button
                      type="button"
                      onClick={() => setConfirmingDelete(null)}
                      className="rounded border border-slate-300 px-2 py-0.5 text-xs text-slate-600"
                    >
                      Cancel
                    </button>
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={() => setConfirmingDelete(b.id)}
                    className="ml-1 rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    aria-label={`Delete ${b.name}`}
                    title="Delete this book"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
          </div>
          ))}
          {earlierBooks.length > 0 && (
            <button
              type="button"
              onClick={() => setShowEarlier((v) => !v)}
              className="mt-3 text-xs font-semibold text-indigo-600 hover:underline"
            >
              {showEarlier ? "Hide earlier classes" : `Earlier classes (${earlierBooks.length} books)`}
            </button>
          )}
          </>
        )}
      </section>

      {/* ---------- chapters of the selected book ---------- */}
      {book && (
        <section className="rounded-xl border border-slate-200 bg-white p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">
              {book.name} — {book.chapter_count} chapters
            </h2>
            {chaptersMissingContent > 0 && (
              <>
                <input
                  ref={contentInputRef}
                  type="file"
                  accept="application/pdf"
                  className="hidden"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file && selectedBookId !== null) contentMutation.mutate({ bookId: selectedBookId, file });
                    e.target.value = "";
                  }}
                />
                <button
                  type="button"
                  onClick={() => contentInputRef.current?.click()}
                  disabled={contentMutation.isPending}
                  className="inline-flex items-center gap-2 rounded-lg border border-indigo-300 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-50 disabled:opacity-60"
                >
                  {contentMutation.isPending ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      {progress
                        ? `Extracting ${progress.done} / ${progress.total} chapters…`
                        : "Extracting…"}
                    </>
                  ) : (
                    <><FileText className="h-3.5 w-3.5" /> Attach PDF &amp; index {chaptersMissingContent} chapters</>
                  )}
                </button>
              </>
            )}
          </div>

          <ul className="divide-y divide-slate-100">
            {book.chapters.map((chapter) => (
              <li key={chapter.id} className="flex items-center gap-3 py-2">
                <span className="w-10 shrink-0 font-mono text-xs text-slate-400">{chapter.number}</span>
                <button
                  type="button"
                  onClick={() => setOpenChapter(chapter)}
                  className="min-w-0 flex-1 text-left text-sm font-medium text-slate-900 hover:text-indigo-600"
                >
                  {chapter.title}
                </button>
                <span
                  className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                    chapter.has_content
                      ? "bg-emerald-50 text-emerald-700"
                      : "bg-slate-100 text-slate-500"
                  }`}
                >
                  {chapter.has_content ? "AI-ready" : "no text yet"}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {book && <QuestionBankPanel book={book} />}

      {/* ---------- chapter pages (real PDF, diagrams intact) ---------- */}
      {openChapter && selectedBookId !== null && (
        <ChapterReader
          bookId={selectedBookId}
          chapter={openChapter}
          onClose={() => setOpenChapter(null)}
        />
      )}

    </div>
  );
}
