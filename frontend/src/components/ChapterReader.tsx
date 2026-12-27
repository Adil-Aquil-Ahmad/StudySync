import { useEffect, useRef, useState } from "react";
import { PDF_ASSET_OPTIONS } from "../pdfSetup";
import { getDocument, type PDFDocumentProxy } from "pdfjs-dist";
import { ChevronLeft, ChevronRight, Loader2, X } from "lucide-react";
import { fetchBookFile, type ChapterPublic } from "../api/books";
import { useActivityCredit } from "../hooks/useActivityCredit";
import { useRecentAction } from "../hooks/useRecentAction";

interface Props {
  bookId: number;
  chapter: ChapterPublic;
  onClose: () => void;
}

/** Renders the chapter's actual PDF pages, so diagrams, tables and layout stay exactly
 *  as printed. The extracted text is kept for the AI mentor, not for reading. */
export default function ChapterReader({ bookId, chapter, onClose }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(chapter.start_page ?? 0);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  // Reading this chapter counts towards the daily goal, attributed to the chapter
  // so the Study Sessions breakdown can show where the time went. Each page turned
  // keeps it counting for a few minutes: one page left open stops counting.
  const reading = useRecentAction(page);
  useActivityCredit({
    active: !loading && !error && reading,
    type: "book",
    title: chapter.number ? `Chapter ${chapter.number}: ${chapter.title}` : chapter.title,
    topicId: chapter.id,
  });

  const firstPage = chapter.start_page ?? 0;
  const lastPage = chapter.end_page ?? (doc ? doc.numPages - 1 : 0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const bytes = await fetchBookFile(bookId);
        if (cancelled) return;
        const loaded = await getDocument({ data: new Uint8Array(bytes), ...PDF_ASSET_OPTIONS }).promise;
        if (cancelled) return;
        setDoc(loaded);
      } catch (err) {
        // Say which step failed: a 404 means no stored PDF, anything else is a
        // transport or parsing problem, and the two need different fixes.
        const status = (err as { response?: { status?: number } })?.response?.status;
        if (!cancelled) {
          setError(
            status === 404
              ? "No PDF is stored for this book yet. Use \u201cAttach PDF & index\u201d on the book page."
              : `Could not open this book's PDF${status ? ` (HTTP ${status})` : ""}. ${String(err)}`,
          );
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [bookId]);

  useEffect(() => {
    if (!doc) return;
    let cancelled = false;
    (async () => {
      try {
        // pdf.js pages are 1-based; our stored ranges are 0-based.
        const rendered = await doc.getPage(Math.min(page + 1, doc.numPages));
        const viewport = rendered.getViewport({ scale: 1.4 });
        const canvas = canvasRef.current;
        if (!canvas || cancelled) return;

        // Match the backing store to the viewport, then pin the CSS size too: without
        // the CSS size the canvas keeps its default 300x150 box and the page renders
        // into pixels nobody can see.
        canvas.width = Math.floor(viewport.width);
        canvas.height = Math.floor(viewport.height);
        canvas.style.width = `${Math.floor(viewport.width)}px`;
        canvas.style.height = `${Math.floor(viewport.height)}px`;

        const ctx = canvas.getContext("2d");
        if (!ctx) {
          setError("This device could not provide a 2D canvas to draw the page on.");
          return;
        }
        await rendered.render({ canvas, canvasContext: ctx, viewport }).promise;
      } catch (err) {
        // A silent failure here is what left the reader blank: the document opened
        // fine, so no error was ever shown.
        if (!cancelled) setError(`Could not draw page ${page + 1}. ${String(err)}`);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [doc, page]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
      <div className="flex max-h-[92vh] w-full max-w-4xl flex-col rounded-xl bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
          <div className="min-w-0">
            <h2 className="truncate text-base font-bold text-slate-900">
              {chapter.number ? `Chapter ${chapter.number}: ` : ""}
              {chapter.title}
            </h2>
            <p className="text-xs text-slate-500">
              {chapter.start_page !== null && chapter.end_page !== null
                ? `Pages ${firstPage + 1}-${lastPage + 1}`
                : "Full book"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-300 p-1.5 text-slate-600 hover:bg-slate-50"
            aria-label="Close reader"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-auto bg-slate-100 p-4 text-center">
          {loading && (
            <p className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin" /> Opening the book...
            </p>
          )}
          {error && <p className="py-16 text-sm text-rose-600">{error}</p>}
          {!loading && !error && <canvas ref={canvasRef} className="mx-auto shadow" />}
        </div>

        <div className="flex items-center justify-between border-t border-slate-100 px-5 py-3">
          <button
            type="button"
            onClick={() => setPage((p) => Math.max(firstPage, p - 1))}
            disabled={page <= firstPage}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            <ChevronLeft className="h-4 w-4" /> Previous
          </button>
          <span className="text-sm text-slate-500">Page {page + 1}</span>
          <button
            type="button"
            onClick={() => setPage((p) => Math.min(lastPage, p + 1))}
            disabled={page >= lastPage}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-300 px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-40"
          >
            Next <ChevronRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}
