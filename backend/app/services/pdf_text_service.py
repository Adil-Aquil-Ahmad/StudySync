"""Deterministic PDF text extraction.

Most textbooks are "digital" PDFs that already carry a text layer, so their chapters
and content can be read directly - instantly, exactly, and for free. The language
model is only needed when a PDF is a scan with no text layer at all.
"""
import hashlib
import os
import re
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import pymupdf

# Below this many characters per page on average, we treat the PDF as a scan with no
# usable text layer. Real typeset pages carry hundreds of characters.
MIN_CHARS_PER_PAGE = 80

# "Chapter 3", "CHAPTER 3", "3. Playing With Numbers", "Unit 4 - ..."
CHAPTER_HEADING = re.compile(
    r"^\s*(?:chapter|unit|lesson)\s+(\d{1,2})\b[.:\s-]*(.*)$|^\s*(\d{1,2})\s*[.)]\s+([A-Z][^\n]{3,80})$",
    re.IGNORECASE,
)


class ParsedChapter:
    def __init__(self, number: str, title: str, start_page: int):
        self.number = number
        self.title = title
        self.start_page = start_page
        self.end_page = start_page
        self.content = ""


def open_document(file_bytes: bytes) -> pymupdf.Document:
    return pymupdf.open(stream=file_bytes, filetype="pdf")


# NCERT's Hindi and Sanskrit PDFs draw some vowel signs twice, so their text layer
# reads "मेेरा" for "मेरा". A Devanagari sign never legitimately repeats, so a run of
# the same sign is collapsed to one. The zero-width joiners those fonts scatter
# between letters are dropped too, since they break word matching.
DOUBLED_DEVANAGARI_SIGN = re.compile(r"([\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962\u0963])\1+")
STRAY_JOINERS = re.compile(r"[\u200b-\u200d\u2060\ufeff]")


def clean_page_text(text: str) -> str:
    if not re.search(r"[\u0900-\u097f]", text):
        return text
    return DOUBLED_DEVANAGARI_SIGN.sub(r"\1", STRAY_JOINERS.sub("", text))


def extract_pages(doc: pymupdf.Document) -> list[str]:
    return [clean_page_text(page.get_text("text")) for page in doc]


# Scans are read with Tesseract on this machine, so uploading a scanned book never
# needs an AI key. 200 dpi is the usual sweet spot for printed text: lower loses small
# print, higher only costs time.
OCR_DPI = 200
_OCR_CACHE: "OrderedDict[str, list[str]]" = OrderedDict()
_OCR_CACHE_SIZE = 3


def _ocr_one(page_png: bytes) -> str:
    from app.services import ocr_service

    return ocr_service.read_page_text(page_png)


def ocr_pages(doc: pymupdf.Document, file_bytes: bytes) -> list[str]:
    """Text of every page of a scanned PDF, read locally. Empty list when Tesseract
    is not installed.

    The upload reads a book twice (once for the chapter list, once for the text), so
    the last few results are kept by file hash rather than reading the scan again."""
    from app.services import ocr_service

    if not ocr_service.is_available():
        return []
    key = hashlib.sha256(file_bytes).hexdigest()
    if key in _OCR_CACHE:
        _OCR_CACHE.move_to_end(key)
        return _OCR_CACHE[key]

    images = [page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY).tobytes("png") for page in doc]
    workers = max(1, min(4, (os.cpu_count() or 2)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pages = list(pool.map(_ocr_one, images))

    _OCR_CACHE[key] = pages
    while len(_OCR_CACHE) > _OCR_CACHE_SIZE:
        _OCR_CACHE.popitem(last=False)
    return pages


def has_text_layer(pages: list[str]) -> bool:
    """True when the PDF carries real text rather than being a scan."""
    if not pages:
        return False
    total = sum(len(p.strip()) for p in pages)
    return (total / len(pages)) >= MIN_CHARS_PER_PAGE


# A bookmark that is really a filename ("fegp110.pdf") or a scan artefact.
FILENAME_LIKE = re.compile(r"\.(pdf|docx?|indd|ai)$", re.IGNORECASE)

# Below this many top-level bookmarks, an outline is more likely to be junk
# (a single "cover" entry) than a real chapter list.
MIN_OUTLINE_CHAPTERS = 3

# "1.1 What is Mathematics?" - the first numbered section of chapter 1. This is the
# most dependable chapter marker in a school textbook: the big cover title is often
# artwork, but the section numbering is always real text.
SECTION_ONE = "^\\s*{n}\\.1(?![0-9])"

MAX_CHAPTER_NUMBER = 30


def _looks_like_a_chapter_list(entries: list) -> bool:
    """Reject outlines that are a filename, a single catch-all entry, or not ordered."""
    if len(entries) < MIN_OUTLINE_CHAPTERS:
        return False
    if any(FILENAME_LIKE.search(title.strip()) for _level, title, _page in entries):
        return False
    pages = [page for _level, _title, page in entries]
    return pages == sorted(pages)


# A chapter opener often sets its number far larger than its title - 72pt for the "1"
# against 23pt for the words - and may carry stray display glyphs such as a giant "?".
# A title has to look like words, so these are required of it.
MIN_TITLE_LETTERS = 3
LATIN_WORD = re.compile(r"[A-Za-z]{2,}")


def _could_be_a_title(text: str) -> bool:
    """Whether a span is words rather than a number or a display glyph."""
    if re.fullmatch(r"[\d\s.]+", text):
        return False
    letters = sum(1 for ch in text if ch.isalpha())
    if letters < MIN_TITLE_LETTERS:
        return False
    # A line of non-Latin script is usually a quotation on the opener, not the title.
    return bool(LATIN_WORD.search(text))


def biggest_text_on_page(page: pymupdf.Page) -> str:
    """A chapter opener's title is the largest text on the page that reads as words.

    Spans at the same size are joined, because a long title wraps onto a second line
    and arrives as two spans - "Mindful Eating: A Path" then "to a Healthy Body".
    """
    spans: list[tuple[float, str]] = []
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = span.get("text", "").strip()
                if text and _could_be_a_title(text):
                    spans.append((round(span.get("size", 0), 1), text))
    if not spans:
        return ""
    largest = max(size for size, _ in spans)
    parts = [text for size, text in spans if size >= largest - 0.6]
    title = " ".join(" ".join(parts).split())[:120]
    # A heading like "7.1 Fractional Units" is a section, not the chapter's name.
    title = re.sub(r"^\d{1,2}\.\d+\s*", "", title).strip()
    return title.title() if title.isupper() else title


def chapters_from_sections(doc: pymupdf.Document, pages: list[str]) -> list[ParsedChapter]:
    """Find chapter N by the first page carrying its "N.1" section heading.

    This is the workhorse for real textbooks: cover titles are often artwork or set in
    a different reading order, but "2.1", "6.1" and so on are always plain text."""
    chapters: list[ParsedChapter] = []
    for number in range(1, MAX_CHAPTER_NUMBER + 1):
        pattern = re.compile(SECTION_ONE.format(n=number))
        for index, text in enumerate(pages):
            if any(pattern.match(line) for line in text.splitlines()):
                title = biggest_text_on_page(doc[index]) or f"Chapter {number}"
                chapters.append(ParsedChapter(str(number), title, index))
                break
    return chapters


# Front and back matter a textbook bookmarks alongside its chapters. These are not
# chapters: left in, they take a chapter number and collide with the real Chapter 1.
NON_CHAPTER_TITLE = re.compile(
    # The stems take \w* so "acknowledg" also matches "Acknowledgements" and
    # "bibliograph" matches "Bibliography"; a trailing \b alone would not.
    r"\b(?:index|preliminar\w*|preface|foreword|contents|acknowledg\w*"
    r"|appendix|appendices|answer\s*key|glossar\w*|bibliograph\w*|references"
    r"|syllabus|copyright|colophon|title\s*page|cover)\b",
    re.IGNORECASE,
)


def _is_front_or_back_matter(title: str) -> bool:
    return bool(NON_CHAPTER_TITLE.search(title or ""))


# "Chapter 1", "Unit 3", "Lesson 2" and bare numbers carry no information.
PLACEHOLDER_TITLE = re.compile(
    r"^\s*(?:chapter|unit|lesson|ch\.?|part)?\s*\d{0,2}\s*[.:)-]?\s*$", re.IGNORECASE
)


def _is_placeholder_title(title: str) -> bool:
    return bool(PLACEHOLDER_TITLE.fullmatch(title or ""))


def chapters_from_outline(doc: pymupdf.Document) -> list[ParsedChapter]:
    """Use the PDF's own bookmarks when they are a genuine chapter list."""
    toc = doc.get_toc()
    if not toc:
        return []

    top_level = [entry for entry in toc if entry[0] == 1] or toc
    if not _looks_like_a_chapter_list(top_level):
        return []
    chapters: list[ParsedChapter] = []
    for _level, title, page in top_level:
        title = title.strip()
        if not title or _is_front_or_back_matter(title):
            continue
        match = re.match(r"^(?:chapter|unit|lesson)?\s*(\d{1,2})\s*[.:)-]?\s*(.*)$", title, re.IGNORECASE)
        if match and match.group(1):
            number, clean_title = match.group(1), (match.group(2).strip() or title)
        else:
            number, clean_title = str(len(chapters) + 1), title

        index = max(0, page - 1)
        # Many textbooks bookmark their chapters as plain "Chapter 1", which tells the
        # student nothing. The real title is printed on the chapter's first page.
        if _is_placeholder_title(clean_title) and index < doc.page_count:
            from_page = biggest_text_on_page(doc[index])
            if from_page and not _is_placeholder_title(from_page):
                clean_title = from_page

        chapters.append(ParsedChapter(number, clean_title, index))
    return chapters


def chapters_from_headings(pages: list[str]) -> list[ParsedChapter]:
    """Fallback for PDFs with no bookmarks: look for chapter headings near the top of
    each page, which is where a chapter opener puts them."""
    chapters: list[ParsedChapter] = []
    seen: set[str] = set()
    for index, text in enumerate(pages):
        for line in text.splitlines()[:6]:
            match = CHAPTER_HEADING.match(line.strip())
            if not match:
                continue
            number = match.group(1) or match.group(3)
            title = (match.group(2) or match.group(4) or "").strip()
            if not number or number in seen:
                continue
            seen.add(number)
            chapters.append(ParsedChapter(number, title or f"Chapter {number}", index))
            break
    return chapters


def fill_chapter_content(chapters: list[ParsedChapter], pages: list[str]) -> None:
    """Give each chapter the pages from its start up to the next chapter's start."""
    for position, chapter in enumerate(chapters):
        end = chapters[position + 1].start_page if position + 1 < len(chapters) else len(pages)
        chapter.end_page = max(chapter.start_page, end - 1)
        chapter.content = "\n".join(pages[chapter.start_page:end]).strip()


def parse_book(file_bytes: bytes) -> tuple[list[ParsedChapter], str]:
    """Return (chapters, source) where source explains which path was used.
    Raises ValueError when the PDF has no text layer, so the caller can fall back
    to the model's vision extraction."""
    doc = open_document(file_bytes)
    try:
        pages = extract_pages(doc)
        scanned = not has_text_layer(pages)
        if scanned:
            pages = ocr_pages(doc, file_bytes)
            if not has_text_layer(pages):
                raise ValueError("This PDF has no text layer - it looks like a scan.")

        chapters = chapters_from_outline(doc)
        source = "outline"
        if not chapters:
            chapters = chapters_from_sections(doc, pages)
            source = "sections"
        if not chapters:
            chapters = chapters_from_headings(pages)
            source = "headings"
        if not chapters:
            # One chapter per file is how NCERT publishes its books, and notes rarely
            # have chapter headings at all. The whole file is then one chapter, named
            # from the largest text on its first page.
            title = biggest_text_on_page(doc[0]) if doc.page_count else ""
            chapters = [ParsedChapter("1", title if _could_be_a_title(title) else "Chapter 1", 0)]
            source = "whole"
        if scanned:
            source = f"ocr-{source}"

        # Slice by page order, not chapter number: some books place a chapter out of
        # sequence, and a chapter must still own only the pages up to the next one.
        chapters.sort(key=lambda c: c.start_page)
        fill_chapter_content(chapters, pages)
        chapters.sort(key=lambda c: (len(c.number), c.number))
        return chapters, source
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# Working out what book this is
# ---------------------------------------------------------------------------

# Subject codes a school would recognise, matched against the book's name. Longer
# phrases come first so "social science" is not read as "science".
SUBJECT_CODES: list[tuple[str, str]] = [
    ("social science", "SST"), ("social studies", "SST"), ("environmental studies", "EVS"),
    ("computer science", "CS"), ("information technology", "IT"),
    ("political science", "POL"), ("business studies", "BST"),
    ("mathematics", "MATH"), ("ganita", "MATH"), ("maths", "MATH"), ("math", "MATH"),
    ("science", "SCI"), ("physics", "PHY"), ("chemistry", "CHEM"), ("biology", "BIO"),
    ("english", "ENG"), ("hindi", "HIN"), ("sanskrit", "SAN"), ("urdu", "URD"),
    ("history", "HIST"), ("geography", "GEO"), ("civics", "CIV"), ("economics", "ECO"),
    ("accountancy", "ACC"), ("sociology", "SOC"), ("psychology", "PSY"),
]

# "Class 6", "Grade 8", "Class-10" - how a book names the year it is for.
GRADE_IN_NAME = re.compile(r"\b(?:class|grade|std|standard)[\s_\-]*([6-9]|1[0-2])\b", re.IGNORECASE)

# Words that say nothing about which book this is.
FILENAME_NOISE = {
    "complete", "book", "textbook", "full", "final", "copy", "pdf", "scan",
    "scanned", "compressed", "merged", "new", "edition", "ncert", "part",
}


def _readable_name(filename: str) -> str:
    """Turn a filename into something a person would read."""
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    words = [w for w in re.split(r"[\s_\-]+", stem) if w]
    kept = [w for w in words if w.lower() not in FILENAME_NOISE]
    return " ".join(kept or words).strip()


def subject_code_for(name: str) -> str:
    """A subject code for a book, from its name.

    Two different books must not share a code, because a book is identified by its
    code and grade: a shared one silently merges their chapters.
    """
    lowered = name.lower()
    for keyword, code in SUBJECT_CODES:
        if keyword in lowered:
            return code

    # No recognised subject: build initials from the words that carry meaning.
    words = [w for w in re.findall(r"[A-Za-z]+", name) if w.lower() not in FILENAME_NOISE]
    words = [w for w in words if not GRADE_IN_NAME.fullmatch(w)]
    if not words:
        return "BOOK"
    if len(words) == 1:
        return words[0][:6].upper()
    return "".join(w[0] for w in words[:5]).upper()


def grade_from(name: str, pages: list[str] | None = None) -> int | None:
    """The class a book is for, from its name or its opening pages."""
    match = GRADE_IN_NAME.search(name)
    if match:
        return int(match.group(1))
    for text in (pages or [])[:3]:
        match = GRADE_IN_NAME.search(text)
        if match:
            return int(match.group(1))
    return None


def book_identity(filename: str, pages: list[str] | None = None) -> tuple[str, str, int | None]:
    """Work out a book's title, subject code and grade. Returns (title, code, grade)."""
    name = _readable_name(filename or "Untitled book")
    return (name or "Untitled book", subject_code_for(name), grade_from(name, pages))
