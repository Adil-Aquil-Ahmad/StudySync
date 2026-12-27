import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Globe, Library, Loader2, Plus, Trash2, Upload } from "lucide-react";

import {
  addBookExercises,
  clearChapterBank,
  deleteBankQuestion,
  describeImport,
  getQuestionBank,
  importBankFile,
  importBankText,
  importBankUrl,
  listChapterQuestions,
  type ImportResult,
} from "../api/questionBank";
import type { BookDetail } from "../api/books";

type Mode = "web" | "paste" | "file";

function errorDetail(error: unknown, fallback: string): string {
  const detail = (error as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  return fallback;
}

/**
 * A book's question bank: ready-made questions, per chapter, that quizzes, the daily
 * lock quiz and question papers fall back on when no AI key is working.
 */
export default function QuestionBankPanel({ book }: { book: BookDetail }) {
  const queryClient = useQueryClient();
  const fileRef = useRef<HTMLInputElement>(null);
  const [mode, setMode] = useState<Mode>("web");
  const [chapterId, setChapterId] = useState<number | "">("");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [openChapter, setOpenChapter] = useState<number | null>(null);

  const bankQuery = useQuery({ queryKey: ["question-bank", book.id], queryFn: () => getQuestionBank(book.id) });
  const questionsQuery = useQuery({
    queryKey: ["question-bank", book.id, openChapter],
    queryFn: () => listChapterQuestions(book.id, openChapter as number),
    enabled: openChapter !== null,
  });

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["question-bank", book.id] });
  const done = (results: ImportResult[]) => {
    setMessage({ ok: results.some((r) => r.added > 0), text: describeImport(results) });
    refresh();
  };
  const failed = (error: unknown) =>
    setMessage({ ok: false, text: errorDetail(error, "Could not import those questions.") });
  const topic = chapterId === "" ? null : chapterId;

  const urlMutation = useMutation({
    mutationFn: () => importBankUrl(book.id, url.trim(), topic),
    onSuccess: done,
    onError: failed,
  });
  const textMutation = useMutation({
    mutationFn: () => importBankText(book.id, text, topic),
    onSuccess: (results) => {
      done(results);
      setText("");
    },
    onError: failed,
  });
  const fileMutation = useMutation({
    mutationFn: (file: File) => importBankFile(book.id, file, topic),
    onSuccess: done,
    onError: failed,
  });
  const exercisesMutation = useMutation({
    mutationFn: () => addBookExercises(book.id),
    onSuccess: (summary) => {
      setMessage({ ok: true, text: `The book's own exercises are in the bank (${summary.total} questions in total).` });
      refresh();
    },
    onError: failed,
  });
  const deleteMutation = useMutation({
    mutationFn: (questionId: number) => deleteBankQuestion(book.id, questionId),
    onSuccess: refresh,
  });
  const clearMutation = useMutation({
    mutationFn: (topicId: number) => clearChapterBank(book.id, topicId),
    onSuccess: refresh,
  });

  const busy = urlMutation.isPending || textMutation.isPending || fileMutation.isPending || exercisesMutation.isPending;
  const summary = bankQuery.data;

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-5" data-testid="question-bank">
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
          <Library className="h-4 w-4 text-indigo-600" />
          Question bank {summary ? `— ${summary.total} questions` : ""}
        </h2>
        {book.chapters.some((c) => c.has_content) && (
          <button
            type="button"
            onClick={() => exercisesMutation.mutate()}
            disabled={busy}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-60"
          >
            Read exercises from the book
          </button>
        )}
      </div>
      <p className="mb-4 text-xs text-slate-500">
        Quizzes and papers are written by the AI. When every AI key has run out, they are built from these questions
        instead, so the daily quiz never gets stuck.
      </p>

      <div className="mb-3 flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1 text-xs font-semibold">
        {(
          [
            ["web", "From a website"],
            ["paste", "Paste questions"],
            ["file", "From a file"],
          ] as [Mode, string][]
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            onClick={() => setMode(value)}
            className={`rounded-md px-3 py-1.5 ${mode === value ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600"}`}
          >
            {label}
          </button>
        ))}
      </div>

      <label className="mb-3 block text-xs font-medium text-slate-600">
        Chapter
        <select
          value={chapterId}
          onChange={(e) => setChapterId(e.target.value === "" ? "" : Number(e.target.value))}
          className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
        >
          <option value="">Work it out from the page (all chapters)</option>
          {book.chapters.map((c) => (
            <option key={c.id} value={c.id}>
              {c.number ? `${c.number}. ` : ""}
              {c.title}
            </option>
          ))}
        </select>
      </label>

      {mode === "web" && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (url.trim()) urlMutation.mutate();
          }}
          className="space-y-2"
        >
          <div className="flex gap-2">
            <input
              type="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://www.learncbse.in/extra-questions-for-class-6-science/"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm"
            />
            <button
              type="submit"
              disabled={busy || !url.trim()}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {urlMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Globe className="h-4 w-4" />}
              Import
            </button>
          </div>
          <p className="text-xs text-slate-500">
            Use a chapter's extra-questions page, or a subject page that lists every chapter: each link that names one
            of this book's chapters is opened and its questions are filed under that chapter. Questions that need a
            picture are skipped.
          </p>
          {urlMutation.isPending && <p className="text-xs text-indigo-700">Reading the pages… this can take a minute.</p>}
        </form>
      )}

      {mode === "paste" && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (text.trim()) textMutation.mutate();
          }}
          className="space-y-2"
        >
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={8}
            placeholder={"Question 1.\nWhat is a magnet?\nAnswer:\nA material that attracts iron.\n\nQuestion 2.\n..."}
            className="block w-full rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs"
          />
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs text-slate-500">
              Copy questions from any website. With "all chapters", a line naming a chapter starts that chapter.
            </p>
            <button
              type="submit"
              disabled={busy || !text.trim()}
              className="inline-flex shrink-0 items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {textMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
              Add questions
            </button>
          </div>
        </form>
      )}

      {mode === "file" && (
        <div className="space-y-2">
          <input
            ref={fileRef}
            type="file"
            accept="application/pdf,.pdf,.html,.htm,.txt,text/plain,text/html"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) fileMutation.mutate(file);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={busy}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {fileMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
            Choose a question bank file
          </button>
          <p className="text-xs text-slate-500">
            A PDF (typed or scanned), a web page saved from the browser (Ctrl+S), or a .txt file.
          </p>
        </div>
      )}

      {message && (
        <p
          role="status"
          className={`mt-3 rounded-lg px-3 py-2 text-sm ${message.ok ? "bg-emerald-50 text-emerald-800" : "bg-amber-50 text-amber-800"}`}
        >
          {message.text}
        </p>
      )}

      {summary && summary.total > 0 && (
        <ul className="mt-4 divide-y divide-slate-100 border-t border-slate-100">
          {summary.chapters.map((chapter) => (
            <li key={chapter.topic_id} className="py-2">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setOpenChapter(openChapter === chapter.topic_id ? null : chapter.topic_id)}
                  disabled={chapter.total === 0}
                  className="flex min-w-0 flex-1 items-center gap-1 text-left text-sm text-slate-900 disabled:text-slate-400"
                >
                  {openChapter === chapter.topic_id ? (
                    <ChevronDown className="h-4 w-4 shrink-0" />
                  ) : (
                    <ChevronRight className="h-4 w-4 shrink-0" />
                  )}
                  <span className="truncate">{chapter.title}</span>
                </button>
                <span className="shrink-0 text-xs text-slate-500">
                  {chapter.total} questions{chapter.total > 0 ? ` · ${chapter.with_answers} with answers` : ""}
                </span>
                {chapter.total > 0 && (
                  <button
                    type="button"
                    title="Remove this chapter's questions"
                    onClick={() => {
                      if (window.confirm(`Remove all ${chapter.total} questions from "${chapter.title}"?`)) {
                        clearMutation.mutate(chapter.topic_id);
                      }
                    }}
                    className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
              {openChapter === chapter.topic_id && (
                <ol className="mt-2 space-y-2 pl-6">
                  {questionsQuery.isLoading && <li className="text-xs text-slate-500">Loading…</li>}
                  {questionsQuery.data?.map((q) => (
                    <li key={q.id} className="group rounded-lg bg-slate-50 p-2 text-xs text-slate-700">
                      <div className="flex gap-2">
                        <p className="flex-1 whitespace-pre-line">{q.text}</p>
                        <button
                          type="button"
                          title="Remove this question"
                          onClick={() => deleteMutation.mutate(q.id)}
                          className="h-fit rounded p-1 text-slate-400 hover:text-red-600"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </div>
                      {q.options && <p className="mt-1 text-slate-500">Options: {q.options.join(" · ")}</p>}
                      {q.answer && <p className="mt-1 whitespace-pre-line text-emerald-700">Answer: {q.answer}</p>}
                      <p className="mt-1 text-[10px] uppercase tracking-wide text-slate-400">
                        {q.source === "book" ? "from the book" : q.source === "web" ? "from a website" : q.source === "ai" ? "written by AI" : "added by you"}
                        {q.marks ? ` · ${q.marks} mark${q.marks === 1 ? "" : "s"}` : ""}
                      </p>
                    </li>
                  ))}
                </ol>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
