import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import StudyMode from "../StudyMode";
import * as studyModeApi from "../../api/studyMode";

vi.mock("../../api/studyMode");

// jsdom does not implement canvas rendering; the component only passes this
// context through to the (also mocked) pdfjs-dist render call.
HTMLCanvasElement.prototype.getContext = vi.fn(() => ({})) as unknown as typeof HTMLCanvasElement.prototype.getContext;

vi.mock("pdfjs-dist/build/pdf.worker.mjs?url", () => ({ default: "worker-url" }));

vi.mock("pdfjs-dist", () => {
  class MockTextLayer {
    container: HTMLElement;
    constructor({ container }: { container: HTMLElement }) {
      this.container = container;
    }
    render() {
      const span = window.document.createElement("span");
      span.textContent = "Mitochondria produce ATP";
      this.container.appendChild(span);
      return Promise.resolve();
    }
  }

  const fakePage = {
    getViewport: () => ({ width: 100, height: 100 }),
    streamTextContent: () => ({}),
    render: () => ({ promise: Promise.resolve() }),
  };

  const fakePdfDoc = {
    getPage: () => Promise.resolve(fakePage),
  };

  return {
    getDocument: () => ({ promise: Promise.resolve(fakePdfDoc) }),
    GlobalWorkerOptions: {},
    TextLayer: MockTextLayer,
  };
});

function renderStudyMode() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <StudyMode />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const sampleDocument = {
  id: 1,
  filename: "bio.pdf",
  mime_type: "application/pdf",
  page_count: 2,
  created_at: "2026-01-01T00:00:00Z",
};

async function uploadSampleFile() {
  const file = new File([new Uint8Array([1, 2, 3])], "bio.pdf", { type: "application/pdf" });
  file.arrayBuffer = vi.fn().mockResolvedValue(new ArrayBuffer(8));
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  await userEvent.upload(input, file);
  return file;
}

function selectSampleText() {
  const container = screen.getByTestId("pdf-page");
  const span = container.querySelector("span") as HTMLSpanElement;
  const textNode = span.firstChild as Node;

  vi.spyOn(window, "getSelection").mockReturnValue({
    toString: () => "Mitochondria produce ATP",
    rangeCount: 1,
    anchorNode: textNode,
    getRangeAt: () => ({
      getBoundingClientRect: () => ({ top: 100, left: 50 }),
    }),
  } as unknown as Selection);

  fireEvent.mouseUp(container);
}

describe("StudyMode", () => {
  beforeEach(() => {
    vi.mocked(studyModeApi.uploadStudyDocument).mockResolvedValue(sampleDocument);
  });

  it("shows an upload prompt before any document is loaded", () => {
    renderStudyMode();
    expect(screen.getByText(/Upload a PDF to start studying/i)).toBeInTheDocument();
  });

  it("uploads a PDF and renders the page navigator", async () => {
    renderStudyMode();
    await uploadSampleFile();

    expect(await screen.findByText("Page 1 of 2")).toBeInTheDocument();
    expect(screen.getByText("bio.pdf")).toBeInTheDocument();
  });

  it("shows an explain button on text selection and displays the grounded answer", async () => {
    vi.mocked(studyModeApi.explainSelection).mockResolvedValue({
      answer: "ATP is produced via oxidative phosphorylation.",
      prompt_used: "Explain: Mitochondria produce ATP",
    });

    renderStudyMode();
    await uploadSampleFile();
    await screen.findByText("Page 1 of 2");

    selectSampleText();

    const explainButton = await screen.findByRole("button", { name: /explain/i });
    fireEvent.click(explainButton);

    expect(await screen.findByText("ATP is produced via oxidative phosphorylation.")).toBeInTheDocument();
    expect(studyModeApi.explainSelection).toHaveBeenCalledWith(1, {
      page_number: 1,
      selected_text: "Mitochondria produce ATP",
      question: undefined,
      conversation: [],
    });
  });

  it("submits a follow-up question that carries the prior conversation", async () => {
    vi.mocked(studyModeApi.explainSelection)
      .mockResolvedValueOnce({
        answer: "First answer.",
        prompt_used: "Explain: Mitochondria produce ATP",
      })
      .mockResolvedValueOnce({
        answer: "Second answer.",
        prompt_used: "Why does that matter?",
      });

    renderStudyMode();
    await uploadSampleFile();
    await screen.findByText("Page 1 of 2");

    selectSampleText();
    fireEvent.click(await screen.findByRole("button", { name: /explain/i }));
    await screen.findByText("First answer.");

    const user = userEvent.setup();
    await user.type(screen.getByPlaceholderText(/ask a follow-up/i), "Why does that matter?");
    await user.click(screen.getByRole("button", { name: "" }));

    await waitFor(() => expect(screen.getByText("Second answer.")).toBeInTheDocument());
    expect(studyModeApi.explainSelection).toHaveBeenLastCalledWith(1, {
      page_number: 1,
      selected_text: "Mitochondria produce ATP",
      question: "Why does that matter?",
      conversation: [
        { role: "user", content: "Explain: Mitochondria produce ATP" },
        { role: "assistant", content: "First answer." },
      ],
    });
  });
});
