import re

from app.services.document_extraction_service import extract_pdf
from app.services.llm_service import LLMService

EXTRACTION_PROMPT = """Extract the full text content of this document, page by page, preserving reading order.
For each page, output exactly this marker on its own line, then that page's text:
=== PAGE <n> ===

Do not add commentary, summaries, or anything not present in the original document. If a page has no
extractable text (e.g. a pure image), write "(no extractable text)" under its marker."""

PAGE_MARKER_RE = re.compile(r"===\s*PAGE\s+\d+\s*===")

SMALL_DOCUMENT_PAGE_THRESHOLD = 5
ADJACENT_PAGE_WINDOW = 1

EXPLAIN_SYSTEM_PROMPT = """You are an AI study tutor helping a student understand a passage from the document
they're currently reading. Answer using the provided page context - ground your explanation in what the
document actually says. Be concise but clear; this is an in-context explanation, not a full essay.

Write mathematical expressions as LaTeX: inline between single dollars ($6 \\times 6 = 36$) and
displayed formulas between double dollars. Use \\times, \\div and \\frac{a}{b} rather than bare
* and /, and keep every LaTeX command inside its dollar signs."""


def extract_pages(llm: LLMService, file_bytes: bytes, mime_type: str) -> list[str]:
    """Read a document page by page.

    A digital PDF is parsed directly - exact, instant and offline. The model is only
    needed for a scan with no text layer, which is the one case parsing cannot serve.
    """
    if mime_type == "application/pdf":
        extraction = extract_pdf(file_bytes)
        if extraction.has_text_layer:
            pages = [p.text.strip() for p in extraction.pages]
            if any(pages):
                return pages

    raw = llm.extract_document(EXTRACTION_PROMPT, file_bytes, mime_type)
    pages = [p.strip() for p in PAGE_MARKER_RE.split(raw) if p.strip()]
    if not pages:
        raise ValueError("Could not extract any pages from this document.")
    return pages


def build_explain_context(pages: list[str], page_number: int) -> str:
    if len(pages) <= SMALL_DOCUMENT_PAGE_THRESHOLD:
        indices = range(len(pages))
    else:
        start = max(0, page_number - 1 - ADJACENT_PAGE_WINDOW)
        end = min(len(pages), page_number + ADJACENT_PAGE_WINDOW)
        indices = range(start, end)
    return "\n\n".join(f"Page {i + 1}:\n{pages[i]}" for i in indices)


def build_explain_prompt(pages: list[str], page_number: int, selected_text: str, question: str | None) -> str:
    if question is None:
        context = build_explain_context(pages, page_number)
        return (
            f"DOCUMENT CONTEXT (page {page_number} and surrounding pages):\n{context}\n\n"
            f'The student selected this text on page {page_number}:\n"""{selected_text}"""\n\n'
            "Explain this selection clearly, grounded in the document context above."
        )
    return (
        f'Follow-up question about this selection from page {page_number}:\n"""{selected_text}"""\n\n'
        f"Question: {question}\n\n"
        "Answer using the document context and the conversation so far."
    )


def explain_selection(
    llm: LLMService,
    pages: list[str],
    page_number: int,
    selected_text: str,
    question: str | None,
    conversation: list[dict[str, str]],
) -> tuple[str, str]:
    prompt = build_explain_prompt(pages, page_number, selected_text, question)
    messages = [*conversation, {"role": "user", "content": prompt}]
    answer = llm.chat(messages, EXPLAIN_SYSTEM_PROMPT)
    return answer, prompt
