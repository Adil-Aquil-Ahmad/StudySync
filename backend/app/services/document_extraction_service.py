"""Deterministic document extraction.

Most study material is a digital PDF with a real text layer, so its text, structure
and numbering can be read exactly - instantly, offline, and without a model. A model
is only needed when a page is a scan, or when genuine interpretation is required.

Figures are deliberately *not* discarded when text extraction succeeds: a maths page
is often text plus a diagram, and the diagram still has to reach vision processing.
"""
import re
from dataclasses import dataclass, field

import pymupdf

# A true scan yields essentially no characters, so the bar for "has a text layer" is
# low on purpose. pdf_text_service uses a much higher bar (80) because it is deciding
# whether a dense textbook page parsed properly; a title page or a sparse question
# paper would fail that test while still being perfectly readable text.
MIN_CHARS_PER_PAGE_FOR_TEXT = 12

# A question's printed number: "1.", "2)", "Q3", "5(b)", "12a."
QUESTION_NUMBER = re.compile(
    r"^\s*(?:Q\.?\s*)?(\d{1,2}\s*[a-dA-D]?(?:\s*\([a-dA-D]\))?)\s*[.)\]]\s+(.{3,})$"
)

# Marks printed beside a question: "[5]", "(3 marks)", "5 marks"
MARKS_PATTERN = re.compile(
    r"[\[\(]\s*(\d{1,3}(?:\.\d)?)\s*(?:marks?|m)?\s*[\]\)]|(\d{1,3})\s*marks?\b",
    re.IGNORECASE,
)

# "Section A", "Part II", "SECTION B (3 Marks Questions)"
SECTION_HEADING = re.compile(r"^\s*(section|part)\s+([A-Z]|[IVX]+)\b(.*)$", re.IGNORECASE)

# "Module 1", "Unit II", "Chapter 3"
MODULE_HEADING = re.compile(r"^\s*(module|unit|chapter)\s+([0-9IVXivx]+)\b[.:\s-]*(.*)$", re.IGNORECASE)


@dataclass
class PageContent:
    """One page's text, plus what could not be expressed as text."""

    number: int
    text: str
    image_count: int = 0

    @property
    def has_figures(self) -> bool:
        return self.image_count > 0


@dataclass
class DocumentExtraction:
    pages: list[PageContent] = field(default_factory=list)
    has_text_layer: bool = False

    @property
    def page_texts(self) -> list[str]:
        return [p.text for p in self.pages]

    @property
    def pages_with_figures(self) -> list[int]:
        """1-based page numbers carrying figures, for routing to vision later."""
        return [p.number for p in self.pages if p.has_figures]


def extract_pdf(file_bytes: bytes) -> DocumentExtraction:
    """Read a PDF's text and count the figures on each page.

    Never raises for a malformed file: an empty extraction simply means the caller
    should fall back to the model.
    """
    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception:
        return DocumentExtraction()

    try:
        pages = [
            PageContent(number=index + 1, text=page.get_text("text"), image_count=len(page.get_images(full=True)))
            for index, page in enumerate(doc)
        ]
    except Exception:
        return DocumentExtraction()
    finally:
        doc.close()

    total = sum(len(p.text.strip()) for p in pages)
    has_text = bool(pages) and (total / len(pages)) >= MIN_CHARS_PER_PAGE_FOR_TEXT
    return DocumentExtraction(pages=pages, has_text_layer=has_text)


def _find_marks(line: str) -> float | None:
    match = MARKS_PATTERN.search(line)
    if not match:
        return None
    value = match.group(1) or match.group(2)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_question_paper(pages: list[str]) -> list[dict]:
    """Pull numbered questions, their marks and their section out of paper text.

    Returns an empty list when the layout is not recognisably a question paper, so the
    caller can fall back to the model rather than saving nonsense.
    """
    questions: list[dict] = []
    section: str | None = None
    current: dict | None = None

    for text in pages:
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            heading = SECTION_HEADING.match(line)
            if heading:
                section = line[:100]
                continue

            match = QUESTION_NUMBER.match(line)
            if match:
                number = re.sub(r"\s+", "", match.group(1))
                body = match.group(2).strip()
                current = {
                    "number": number,
                    "text": MARKS_PATTERN.sub("", body).strip(),
                    "marks": _find_marks(line),
                    "section": section,
                }
                questions.append(current)
                continue

            # A continuation line belongs to the question above it.
            if current is not None:
                if current["marks"] is None:
                    current["marks"] = _find_marks(line)
                current["text"] = f"{current['text']} {MARKS_PATTERN.sub('', line).strip()}".strip()

    # Two questions is not a paper; that is a false positive on ordinary prose.
    return questions if len(questions) >= 3 else []


def parse_syllabus_modules(pages: list[str]) -> list[dict]:
    """Group syllabus lines under their module/unit headings."""
    modules: list[dict] = []
    current: dict | None = None

    for text in pages:
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue

            heading = MODULE_HEADING.match(line)
            if heading:
                label = f"{heading.group(1).title()} {heading.group(2).upper()}"
                title = heading.group(3).strip()
                current = {"module_name": f"{label}{': ' + title if title else ''}"[:100], "lines": []}
                modules.append(current)
                continue

            if current is not None:
                current["lines"].append(line)

    return [m for m in modules if m["lines"]]


# A syllabus module is often one dense run of comma-separated concepts. Splitting on
# every comma produces dozens of fragments, so lines are preferred and a comma split
# is only used when a module is a single long line.
MIN_TOPIC_LENGTH = 4
MAX_TOPICS_PER_MODULE = 12


def topics_from_module_lines(lines: list[str]) -> list[str]:
    """Turn a module's raw lines into candidate topic titles."""
    usable = [line.strip(" .;:-") for line in lines if len(line.strip()) >= MIN_TOPIC_LENGTH]
    if not usable:
        return []

    # One long line is a concept list; several lines are already the topics.
    if len(usable) == 1 and ("," in usable[0] or ";" in usable[0]):
        parts = re.split(r"[;,]", usable[0])
        usable = [p.strip() for p in parts if len(p.strip()) >= MIN_TOPIC_LENGTH]

    seen: set[str] = set()
    topics: list[str] = []
    for title in usable:
        key = title.lower()
        if key not in seen:
            seen.add(key)
            topics.append(title[:255])
    return topics[:MAX_TOPICS_PER_MODULE]


def guess_subject_name(pages: list[str]) -> str | None:
    """A syllabus usually names its subject in the first few lines."""
    for text in pages[:2]:
        for line in text.splitlines():
            stripped = line.strip()
            # Skip page furniture and headings that are clearly not a subject name.
            if 4 <= len(stripped) <= 80 and not MODULE_HEADING.match(stripped) and any(c.isalpha() for c in stripped):
                return stripped
    return None
