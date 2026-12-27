import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import axios from "axios";
import { GraduationCap, Loader2, Send, Upload } from "lucide-react";
import Markdown from "../components/Markdown";
import { PDF_ASSET_OPTIONS } from "../pdfSetup";
import { useActivityCredit } from "../hooks/useActivityCredit";
import { useRecentAction } from "../hooks/useRecentAction";
import { getDocument, TextLayer, type PDFDocumentProxy } from "pdfjs-dist";
import "pdfjs-dist/web/pdf_viewer.css";
import {
  explainSelection,
  uploadStudyDocument,
  type ExplainMessage,
  type StudyDocument,
} from "../api/studyMode";

interface SelectionRect {
  top: number;
  left: number;
}

export default function StudyMode() {
  const [document, setDocument] = useState<StudyDocument | null>(null);

  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [pageNumber, setPageNumber] = useState(1);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const [selectedText, setSelectedText] = useState("");
  const [selectionRect, setSelectionRect] = useState<SelectionRect | null>(null);

  const [conversation, setConversation] = useState<ExplainMessage[]>([]);
  const [answer, setAnswer] = useState<string | null>(null);
  const [followUp, setFollowUp] = useState("");
  const [explainError, setExplainError] = useState<string | null>(null);

  // Reading an uploaded document is study time too; without this it lands in idle.
  // Counts for a few minutes after each page turned or passage explained.
  const reading = useRecentAction(`${pageNumber}:${conversation.length}`);
  useActivityCredit({
    active: pdfDoc !== null && reading,
    type: "pdf",
    title: document?.filename ?? "Study document",
  });

  const pageContainerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const textLayerRef = useRef<HTMLDivElement>(null);

  const uploadMutation = useMutation({
    mutationFn: async (file: File) => {
      const [doc, arrayBuffer] = await Promise.all([uploadStudyDocument(file), file.arrayBuffer()]);
      return { doc, arrayBuffer };
    },
    onSuccess: async ({ doc, arrayBuffer }) => {
      setUploadError(null);
      const loaded = await getDocument({ data: arrayBuffer, ...PDF_ASSET_OPTIONS }).promise;
      setPdfDoc(loaded);
      setDocument(doc);
      setPageNumber(1);
    },
    onError: (error) => {
      if (axios.isAxiosError(error) && error.response?.data?.detail) {
        setUploadError(error.response.data.detail as string);
      } else {
        setUploadError("Something went wrong uploading that document.");
      }
    },
  });

  const explainMutation = useMutation({
    mutationFn: (payload: { question?: string }) =>
      explainSelection(document!.id, {
        page_number: pageNumber,
        selected_text: selectedText,
        question: payload.question,
        conversation,
      }),
    onSuccess: (data, variables) => {
      setExplainError(null);
      setAnswer(data.answer);
      setConversation((prev) => [
        ...prev,
        { role: "user", content: data.prompt_used },
        { role: "assistant", content: data.answer },
      ]);
      if (variables.question) setFollowUp("");
    },
    onError: (error) => {
      if (axios.isAxiosError(error) && error.response?.data?.detail) {
        setExplainError(error.response.data.detail as string);
      } else {
        setExplainError("Mentor couldn't answer that just now.");
      }
    },
  });

  useEffect(() => {
    if (!pdfDoc) return;
    let cancelled = false;

    (async () => {
      const page = await pdfDoc.getPage(pageNumber);
      const viewport = page.getViewport({ scale: 1.3 });
      const canvas = canvasRef.current;
      if (!canvas || cancelled) return;

      canvas.width = viewport.width;
      canvas.height = viewport.height;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      await page.render({ canvas, canvasContext: ctx, viewport }).promise;
      if (cancelled) return;

      const textLayerEl = textLayerRef.current;
      if (textLayerEl) {
        textLayerEl.innerHTML = "";
        textLayerEl.style.width = `${viewport.width}px`;
        textLayerEl.style.height = `${viewport.height}px`;
        const textLayer = new TextLayer({
          textContentSource: page.streamTextContent(),
          container: textLayerEl,
          viewport,
        });
        await textLayer.render();
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [pdfDoc, pageNumber]);

  function handleFileChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) uploadMutation.mutate(file);
  }

  function handleMouseUp() {
    const selection = window.getSelection();
    const text = selection?.toString().trim() ?? "";
    const container = pageContainerRef.current;
    if (!text || !selection || selection.rangeCount === 0 || !container?.contains(selection.anchorNode)) {
      setSelectionRect(null);
      return;
    }
    const rect = selection.getRangeAt(0).getBoundingClientRect();
    setSelectedText(text);
    setSelectionRect({ top: rect.top - 44, left: rect.left });
  }

  function startExplaining() {
    setSelectionRect(null);
    setConversation([]);
    setAnswer(null);
    setExplainError(null);
    explainMutation.mutate({});
  }

  function submitFollowUp(e: React.FormEvent) {
    e.preventDefault();
    if (!followUp.trim()) return;
    explainMutation.mutate({ question: followUp.trim() });
  }

  return (
    <div className="flex h-full">
      <div className="flex-1 overflow-auto p-6">
        <div className="mb-4 flex items-center gap-2">
          <GraduationCap className="h-6 w-6 text-indigo-600" />
          <h1 className="text-2xl font-bold text-slate-900">Study Mode</h1>
        </div>

        {!document ? (
          <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-slate-200 bg-white p-16 text-center hover:border-indigo-300">
            <Upload className="h-8 w-8 text-slate-300" />
            <p className="font-medium text-slate-700">
              {uploadMutation.isPending ? "Uploading..." : "Upload a PDF to start studying"}
            </p>
            <p className="text-sm text-slate-400">Select text on any page to ask Mentor about it.</p>
            <input type="file" accept="application/pdf" className="hidden" onChange={handleFileChange} />
          </label>
        ) : (
          <>
            <div className="mb-4 flex items-center justify-between">
              <p className="truncate text-sm font-medium text-slate-700">{document.filename}</p>
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => setPageNumber((p) => Math.max(1, p - 1))}
                  disabled={pageNumber <= 1}
                  className="rounded-lg border border-slate-200 px-3 py-1 text-sm disabled:opacity-40"
                >
                  Prev
                </button>
                <span className="text-sm text-slate-500">
                  Page {pageNumber} of {document.page_count}
                </span>
                <button
                  type="button"
                  onClick={() => setPageNumber((p) => Math.min(document.page_count, p + 1))}
                  disabled={pageNumber >= document.page_count}
                  className="rounded-lg border border-slate-200 px-3 py-1 text-sm disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>

            <div
              ref={pageContainerRef}
              onMouseUp={handleMouseUp}
              data-testid="pdf-page"
              className="relative mx-auto w-fit rounded-xl bg-white shadow-sm"
            >
              <canvas ref={canvasRef} />
              <div ref={textLayerRef} className="textLayer absolute left-0 top-0" />
            </div>
          </>
        )}

        {uploadError && <p className="mt-3 text-sm text-red-600">{uploadError}</p>}

        {selectionRect && (
          <button
            type="button"
            onClick={startExplaining}
            className="fixed z-50 flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white shadow-lg hover:bg-indigo-700"
            style={{ top: selectionRect.top, left: selectionRect.left }}
          >
            <GraduationCap className="h-3.5 w-3.5" />
            Explain
          </button>
        )}
      </div>

      <div className="w-80 shrink-0 space-y-3 border-l border-slate-100 bg-white p-4">
        <h2 className="text-sm font-semibold text-slate-900">Mentor</h2>
        {!answer && !explainMutation.isPending && (
          <p className="text-sm text-slate-400">Select text in the document and click Explain to ask Mentor.</p>
        )}
        {explainMutation.isPending && (
          <p className="flex items-center gap-1.5 text-sm text-slate-500">
            <Loader2 className="h-3.5 w-3.5 animate-spin" /> Thinking...
          </p>
        )}
        {explainError && <p className="text-sm text-red-600">{explainError}</p>}
        {conversation.length > 0 && (
          <div className="max-h-[60vh] space-y-3 overflow-y-auto">
            {conversation.map((message, i) => (
              <div
                key={i}
                className={`rounded-lg p-2.5 text-sm ${
                  message.role === "assistant" ? "bg-indigo-50 text-slate-800" : "bg-slate-50 text-slate-500"
                }`}
              >
                {message.role === "assistant" ? (
                  <div className="prose prose-sm prose-slate max-w-none prose-p:my-2 prose-headings:mt-3 prose-headings:mb-1 prose-hr:my-3">
                    <Markdown>{message.content}</Markdown>
                  </div>
                ) : i === 0 ? (
                  `"${selectedText}"`
                ) : (
                  message.content
                )}
              </div>
            ))}
          </div>
        )}
        {answer && (
          <form onSubmit={submitFollowUp} className="flex items-center gap-2">
            <input
              value={followUp}
              onChange={(e) => setFollowUp(e.target.value)}
              placeholder="Ask a follow-up..."
              className="flex-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-200"
            />
            <button
              type="submit"
              disabled={explainMutation.isPending || !followUp.trim()}
              className="rounded-lg bg-indigo-600 p-2 text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
