import json
import re

from app.schemas.syllabus_import import ExtractedModule, ExtractedSyllabus, ExtractedTopic
from app.services.document_extraction_service import (
    extract_pdf,
    guess_subject_name,
    parse_syllabus_modules,
    topics_from_module_lines,
)
from app.services.llm_service import LLMService
from app.services.pdf_text_service import ParsedChapter, parse_book, subject_code_for

EXTRACTION_PROMPT = """You are extracting a structured course syllabus from the attached document (PDF or image).

Instructions:
1. Identify the subject/course name from the document (usually a title near the top). Also propose a
   short subject code (2-6 uppercase letters/numbers, e.g. "NLP", "DBMS", "OS").
2. Identify the syllabus's module/unit structure (e.g. "Module I", "Unit 1", "Chapter 1"). Handle spelling
   variations or typos in module labels (e.g. "Modulo II" means "Module II").
3. The source text for a module is often a dense, comma-separated run of many granular concepts. Do NOT
   create one topic per concept, and do NOT create a single giant topic for the whole module. Instead,
   cluster the concepts into 3-6 coherent topics a student could reasonably study and be quizzed on as a
   unit. Give each topic a short, clear title (not a list of keywords) and a one-sentence description
   naming the key concepts it covers.
4. Preserve the original module order and the order of topics within each module.

Return STRICT JSON only - no markdown code fences, no commentary - matching exactly this shape:
{
  "subject_name": "string",
  "subject_code": "string",
  "modules": [
    {
      "module_name": "string",
      "topics": [
        {"title": "string", "description": "string"}
      ]
    }
  ]
}"""


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


def _subject_code_from(name: str) -> str:
    """A short code from the subject name, e.g. "Computer Networks" -> "CN"."""
    words = [w for w in re.findall(r"[A-Za-z]+", name) if len(w) > 2]
    if not words:
        return "SUB"
    if len(words) == 1:
        return words[0][:4].upper()
    return "".join(w[0] for w in words[:4]).upper()


# A syllabus runs a few pages; a textbook runs to hundreds. Below this a document is
# read as a syllabus even if it has chapter-like headings.
TEXTBOOK_MIN_PAGES = 40


# Words a heading cannot end on, or that start the tail of a wrapped heading.
_JOINING_WORDS = {
    "of", "the", "a", "an", "and", "or", "in", "on", "from", "for", "to", "with",
    "between", "into", "by", "at", "their", "its", "our",
}
_PRINT_STAMP = re.compile(r"\s*Reprint\s+\d{4}(?:-\d{2,4})?\s*", re.IGNORECASE)
_QUESTION_START = re.compile(r"^(?:what|how|why|which|where|when|who|can|do|does|is|are)\b", re.IGNORECASE)
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _clean_heading(text: str) -> str:
    text = _CONTROL_CHARS.sub(" ", _PRINT_STAMP.sub(" ", text))
    return " ".join(text.split())


def _continues(title: str, following: str) -> bool:
    """Is `following` the second line of a heading that wrapped?"""
    if not following or title.endswith(("?", ".", "!", ":")) or len(following.split()) > 4:
        return False
    if re.match(r"^\d", following):
        return False
    last_word = title.split()[-1].lower()
    first_word = following.split()[0]
    if last_word in _JOINING_WORDS:
        return True  # "...Apart from the" / "Non-living?"
    # A real tail carries on mid-sentence in lowercase ("of Food?"); a capitalised next
    # line ("The Sun", "A hollow integer grid") is a caption or sub-heading.
    if first_word.islower() and first_word in _JOINING_WORDS:
        return True
    return following.endswith("?") and first_word.islower() and _QUESTION_START.match(title) is not None


def _looks_like_heading(title: str) -> bool:
    letters = sum(ch.isalpha() for ch in title)
    return letters >= 3 and not title[0].islower()


def _section_topics(chapter: ParsedChapter) -> list[str]:
    """The chapter's own numbered sections ("4.1 Poles of Magnet") in order.

    A heading set across two lines ("3.3 How to Test Different Components" /
    "of Food?") is joined only when it clearly continues; anything else on the next
    line is body text or a caption and is left out."""
    heading = re.compile(rf"^\s*{re.escape(chapter.number)}\.(\d{{1,2}})\s+(\S.*)$")
    lines = chapter.content.splitlines()
    topics: list[str] = []
    seen: set[str] = set()
    for i, line in enumerate(lines):
        match = heading.match(line)
        if not match or match.group(1) in seen:
            continue  # running heads and summaries repeat a section; keep the first
        title = _clean_heading(match.group(2))
        if not title or not _looks_like_heading(title):
            continue
        following = _clean_heading(lines[i + 1]) if i + 1 < len(lines) else ""
        if _continues(title, following):
            title = f"{title} {following}"
        seen.add(match.group(1))
        topics.append(title)
    return topics


def _syllabus_from_textbook(file_bytes: bytes, page_texts: list[str]) -> ExtractedSyllabus | None:
    """A whole textbook uploaded as the syllabus: its chapters are the modules and each
    chapter's numbered sections are the topics. The syllabus parser would otherwise
    read the preface, the contents page and body prose as modules and topics."""
    if len(page_texts) < TEXTBOOK_MIN_PAGES:
        return None
    try:
        chapters, source = parse_book(file_bytes)
    except ValueError:
        return None
    # Headings-only detection is a guess; only trust a book's outline or its sections.
    if source not in ("outline", "sections") or len(chapters) < 3:
        return None

    modules = [
        ExtractedModule(
            module_name=f"Chapter {c.number}: {c.title}",
            topics=[ExtractedTopic(title=t) for t in (_section_topics(c) or [c.title])],
        )
        for c in sorted(chapters, key=lambda c: int(c.number) if c.number.isdigit() else 0)
    ]
    name = guess_subject_name(page_texts) or "Imported Textbook"
    code = subject_code_for(name)
    return ExtractedSyllabus(
        subject_name=name,
        subject_code=code if code and code != "BOOK" else _subject_code_from(name),
        modules=modules,
    )


def extract_syllabus_from_file(llm: LLMService, file_bytes: bytes, mime_type: str) -> ExtractedSyllabus:
    """Read a syllabus into subject, modules and topics.

    A digital PDF carries its module headings as real text, so the structure is parsed
    rather than inferred - no model call and no vision needed. Scans still go to the
    model, which is the only thing that can read them.

    The student reviews and edits the result before it is saved, so a parse that splits
    topics more finely than a model would is corrected in one screen.
    """
    if mime_type == "application/pdf":
        extraction = extract_pdf(file_bytes)
        if extraction.has_text_layer:
            from_book = _syllabus_from_textbook(file_bytes, extraction.page_texts)
            if from_book is not None:
                return from_book
            modules = parse_syllabus_modules(extraction.page_texts)
            built = [
                ExtractedModule(
                    module_name=module["module_name"],
                    topics=[ExtractedTopic(title=t) for t in topics_from_module_lines(module["lines"])],
                )
                for module in modules
            ]
            built = [m for m in built if m.topics]
            if built:
                name = guess_subject_name(extraction.page_texts) or "Imported Syllabus"
                return ExtractedSyllabus(
                    subject_name=name,
                    subject_code=_subject_code_from(name),
                    modules=built,
                )

    raw = llm.extract_document(EXTRACTION_PROMPT, file_bytes, mime_type)
    cleaned = _strip_code_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the syllabus extraction as JSON: {exc}") from exc
    return ExtractedSyllabus.model_validate(data)
