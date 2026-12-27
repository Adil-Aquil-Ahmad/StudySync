"""The question bank: ready-made questions that keep quizzes working without AI.

Quizzes and papers are written by the AI whenever a key works. Free keys run out,
though, and a study lock that cannot produce its daily quiz would strand the student.
So every chapter can carry a bank of questions that need no model at all:

  * the book's own end-of-chapter exercises, read straight from its text,
  * extra-question websites (a chapter page, or a subject index page that links to
    every chapter), parsed from their "Question N. ... Answer: ..." layout,
  * pasted text or an uploaded file in the same layout,
  * fill-in-the-blank questions built from the chapter's own sentences.

When the AI is unavailable, quizzes draw on questions with answers plus the
fill-in-the-blanks (both markable offline), and papers draw on everything.
"""
from __future__ import annotations

import hashlib
import ipaddress
import random
import re
import socket
from collections import Counter
from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

from sqlalchemy.orm import Session

from app.models.bank_question import BankQuestion
from app.schemas.question_paper import ParsedPaperQuestion, ParsedQuestionPaper
from app.schemas.quiz_generation import GeneratedQuestion, GeneratedQuiz


@dataclass
class BankItem:
    text: str
    type: str = "short_answer"  # mcq | short_answer | long_answer
    options: list[str] | None = None
    answer: str | None = None
    marks: float | None = None
    section: str | None = None
    source_url: str | None = None


# ---------------------------------------------------------------------------
# Cleaning
# ---------------------------------------------------------------------------

_LATEX_FRAC = re.compile(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_LATEX_SYMBOLS = {
    r"\times": "×", r"\div": "÷", r"\pm": "±", r"\leq": "≤", r"\geq": "≥", r"\neq": "≠",
    r"\circ": "°", r"\degree": "°", r"\pi": "π", r"\cdot": "·", r"\%": "%", r"\angle": "∠",
    r"\triangle": "△", r"\quad": " ", r"\,": " ", r"\;": " ", r"\!": "",
}


def clean_text(text: str) -> str:
    """Readable plain text from a web page's maths markup and stray whitespace."""
    if not text:
        return ""
    text = unescape(text)
    text = text.replace(r"\(", "").replace(r"\)", "").replace(r"\[", "").replace(r"\]", "")

    def fraction(m: re.Match) -> str:
        # "2\frac{2}{3}" is the mixed number 2 2/3, not 22/3.
        before = m.string[m.start() - 1] if m.start() else ""
        return f"{' ' if before.isdigit() else ''}{m.group(1).strip()}/{m.group(2).strip()}"

    previous = None
    while previous != text:  # nested fractions
        previous = text
        text = _LATEX_FRAC.sub(fraction, text)
    for symbol, plain in _LATEX_SYMBOLS.items():
        text = text.replace(symbol, plain)
    text = re.sub(r"\\(?:left|right|text|mathrm|mathbf|displaystyle)\b", "", text)
    text = text.replace(r"\(", "").replace(r"\)", "").replace(r"\[", "").replace(r"\]", "")
    text = re.sub(r"\\([a-zA-Z]+)", r"\1", text)
    text = text.replace("{", "").replace("}", "")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip()


def fingerprint(text: str) -> str:
    normal = re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", (text or "").lower()).strip()
    return hashlib.sha1(normal.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Web pages
# ---------------------------------------------------------------------------

_BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6",
    "section", "article", "blockquote", "pre", "hr", "td", "th",
}
_SKIP_TAGS = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "iframe", "button"}
_VOID_TAGS = {"img", "input", "meta", "link", "br", "hr", "source", "wbr", "area", "base", "col", "embed"}
_CONTENT_CLASSES = re.compile(r"\b(entry-content|post-content|article-content|td-post-content)\b")


class _PageParser(HTMLParser):
    """Visible text and links of a page, preferring its main article."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.heading = ""
        self._in_title = False
        self._in_h1 = False
        self._skip = 0
        self._stack: list[tuple[str, bool]] = []
        self._content_depth = 0
        self.all_parts: list[str] = []
        self.content_parts: list[str] = []
        self.links: list[tuple[str, str, bool]] = []  # (href, text, in_content)
        self._link: list | None = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in _SKIP_TAGS:
            self._skip += 1
            return
        if tag in {"br", "hr"}:
            self._emit("\n")
            return
        if tag not in _VOID_TAGS:
            is_content = bool(_CONTENT_CLASSES.search(attrs.get("class") or "")) or tag in {"article", "main"}
            self._stack.append((tag, is_content))
            if is_content:
                self._content_depth += 1
        if tag == "title":
            self._in_title = True
        if tag == "h1":
            self._in_h1 = True
        if tag == "a" and attrs.get("href"):
            self._link = [attrs["href"], ""]
        if tag in _BLOCK_TAGS:
            self._emit("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
            return
        if tag == "title":
            self._in_title = False
        if tag == "h1":
            self._in_h1 = False
        if tag == "a" and self._link is not None:
            href, text = self._link
            self.links.append((href, " ".join(text.split()), self._content_depth > 0))
            self._link = None
        if tag in _BLOCK_TAGS:
            self._emit("\n")
        # Close back to the matching tag; HTML in the wild is not always balanced.
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                for _name, was_content in self._stack[index:]:
                    if was_content:
                        self._content_depth -= 1
                del self._stack[index:]
                break

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if self._skip:
            return
        if self._in_h1:
            self.heading += data
        if self._link is not None:
            self._link[1] += data
        self._emit(data)

    def _emit(self, text: str) -> None:
        self.all_parts.append(text)
        if self._content_depth > 0:
            self.content_parts.append(text)


@dataclass
class WebPage:
    url: str
    title: str
    text: str
    links: list[tuple[str, str]]  # (absolute url, link text), main-article links first


def page_from_html(html: str, url: str = "") -> WebPage:
    parser = _PageParser()
    parser.feed(html)
    parser.close()
    parts = parser.content_parts if "".join(parser.content_parts).strip() else parser.all_parts
    text = re.sub(r"\n{2,}", "\n", "".join(parts))
    content_links = [(urljoin(url, h), t) for h, t, inside in parser.links if inside and t]
    other_links = [(urljoin(url, h), t) for h, t, inside in parser.links if not inside and t]
    title = " ".join((parser.heading or parser.title).split())
    return WebPage(url=url, title=title, text=text, links=content_links or other_links)


MAX_PAGE_BYTES = 4_000_000
FETCH_TIMEOUT_SECONDS = 25.0
USER_AGENT = "Mozilla/5.0 (compatible; StudySync question bank)"


def _check_public_url(url: str) -> None:
    """Only ordinary public web pages: no file://, no addresses inside the network."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Enter a web address starting with http:// or https://")
    try:
        infos = socket.getaddrinfo(parsed.hostname, None)
    except socket.gaierror as exc:
        raise ValueError(f"Could not find {parsed.hostname} - check the address and the internet connection.") from exc
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if address.is_private or address.is_loopback or address.is_link_local or address.is_reserved:
            raise ValueError("That address points inside this network, not at a public website.")


def fetch_page(url: str) -> WebPage:
    import httpx

    _check_public_url(url)
    try:
        with httpx.Client(follow_redirects=True, timeout=FETCH_TIMEOUT_SECONDS, headers={"User-Agent": USER_AGENT}) as client:
            response = client.get(url)
    except httpx.HTTPError as exc:
        raise ValueError(f"Could not open {url}: {exc.__class__.__name__}") from exc
    _check_public_url(str(response.url))  # a redirect must not lead inside either
    if response.status_code >= 400:
        raise ValueError(f"{url} answered with error {response.status_code}.")
    content = response.content[:MAX_PAGE_BYTES]
    return page_from_html(content.decode(response.encoding or "utf-8", errors="replace"), str(response.url))


# ---------------------------------------------------------------------------
# Parsing "Question N. ... Answer: ..." text
# ---------------------------------------------------------------------------

# Hindi and Sanskrit pages write "प्रश्न 1." / "प्रश्नः 1" and "उत्तर:" / "उत्तरम्".
_NOT_DEVANAGARI_AFTER = r"(?![\u0900-\u097f])"
QUESTION_START = re.compile(
    r"^(?:question|ques|q|प्रश्नः?)\s*\.?\s*(\d{1,3})\s*[.:)।]?\s*(.*)$", re.IGNORECASE
)
NUMBERED_START = re.compile(r"^(\d{1,3})\s*[.)]\s*(.*)$")
ANSWER_START = re.compile(
    r"^(?:answer|ans|solution|sol|उत्तर(?:म्)?" + _NOT_DEVANAGARI_AFTER + r")\s*[.:\-]?\s*(.*)$", re.IGNORECASE
)
OPTION_LINE = re.compile(r"^\(([a-dA-Dकखगघ])\)\s*(.+)$|^([a-dA-D])[.)]\s+(.+)$")
# Hindi option letters (क)(ख)(ग)(घ) are the same choices as (a)(b)(c)(d).
HINDI_LETTERS = {"क": "a", "ख": "b", "ग": "c", "घ": "d"}
TRUE_FALSE_WORDS = {"true": "True", "false": "False", "सही": "सही", "गलत": "गलत", "ग़लत": "गलत"}
SECTION_LINE = re.compile(
    r"(type questions|multiple choice|mcqs?\b|fill in the blanks?|true or false|match the|"
    r"assertion|case based|competency|very short|short answer|long answer|extra questions|"
    r"बहुविकल्पीय|रिक्त स्थान|सही (?:या|/|और) गलत|सही-गलत|अति लघु|लघु उत्तरीय|दीर्घ उत्तरीय|अतिरिक्त प्रश्न)",
    re.IGNORECASE,
)
# The page showed a picture we do not have; the question cannot be asked without it.
NEEDS_PICTURE = re.compile(
    r"\b(picture|figure|fig\.|shown (?:above|below|here|in)|given (?:above|below)|adjoining|shade|"
    r"look at the (?:image|diagram)|following (?:image|diagram|figure))\b",
    re.IGNORECASE,
)


def _section_kind(section: str | None) -> tuple[str, float | None]:
    s = (section or "").lower()
    if "multiple choice" in s or re.search(r"\bmcq", s) or "बहुविकल्पीय" in s:
        return "mcq", 1.0
    if "true or false" in s or re.search(r"सही.{0,4}गलत", s):
        return "true_false", 1.0
    if "fill in" in s or "very short" in s or "रिक्त" in s or "अति लघु" in s:
        return "short_answer", 1.0
    if "short answer" in s or "लघु उत्तरीय" in s:
        return "short_answer", 3.0
    if "long answer" in s or "दीर्घ" in s:
        return "long_answer", 5.0
    return "", None


def _finish_item(question_lines: list[str], answer_lines: list[str], section: str | None, url: str | None) -> BankItem | None:
    text_lines = [l.strip() for l in question_lines if l and l.strip()]
    if not text_lines:
        return None
    options: list[tuple[str, str]] = []
    stem: list[str] = []
    for line in text_lines:
        match = OPTION_LINE.match(line)
        if match:
            letter = (match.group(1) or match.group(3)).lower()
            options.append((HINDI_LETTERS.get(letter, letter), (match.group(2) or match.group(4)).strip()))
        else:
            stem.append(line)
    answer = "\n".join(l.strip() for l in answer_lines if l and l.strip()).strip() or None
    kind, marks = _section_kind(section)

    text = " ".join(stem).strip()
    if len(text) < 8 or NEEDS_PICTURE.search(text):
        return None
    # Answer-key style "Who was Kharag Singh? A dacoit": a few words after the only
    # question mark, with no separate answer line, are the answer.
    inline = re.match(r"^(.{8,}?[?？])\s+([^?？]{1,40})$", text)
    if inline and not answer and not options and len(inline.group(2).split()) <= 4:
        text, answer = inline.group(1).strip(), inline.group(2).strip(" .।")

    item = BankItem(text=text, answer=answer, section=section, source_url=url, marks=marks)

    # A real multiple-choice question: options (a), (b), (c)... and an answer naming one.
    letters = [letter for letter, _ in options]
    if len(options) >= 3 and letters[:3] == ["a", "b", "c"]:
        chosen = None
        by_letter = dict(options)
        if answer:
            first = answer.splitlines()[0].strip()
            pick = re.match(r"^\(?([a-dA-Dकखगघ])\)?(?:[.)\s]|$)", first)
            if pick:
                chosen = HINDI_LETTERS.get(pick.group(1), pick.group(1).lower())
            else:
                for letter, option in options:
                    if option.lower().rstrip(".") == first.lower().rstrip("."):
                        chosen = letter
        if chosen in by_letter and (kind == "mcq" or len(answer.splitlines()) == 1):
            item.type = "mcq"
            item.options = [o for _, o in options]
            item.answer = by_letter[chosen]
            item.marks = item.marks or 1.0
            return item
        # Sub-parts like "(a) 8/3 (b) 12/7", not choices: keep them in the question.
        item.text = text + " " + " ".join(f"({l}) {o}" for l, o in options)

    verdict = TRUE_FALSE_WORDS.get(answer.strip(" .।").lower()) if answer else None
    if verdict:
        item.type = "mcq"
        item.options = ["True", "False"] if verdict in {"True", "False"} else ["सही", "गलत"]
        item.answer = verdict
        item.marks = 1.0
        return item

    if answer and len(answer) > 350 or (kind == "long_answer" and not (answer and len(answer) < 150)):
        item.type = "long_answer"
        item.marks = 5.0 if kind == "long_answer" or not item.marks else item.marks
    elif kind == "long_answer":
        # Filed under "long answer" but answered in a line or two.
        item.type = "short_answer"
        item.marks = 3.0
    else:
        item.type = "short_answer"
        item.marks = item.marks or (1.0 if answer and len(answer) < 60 else 2.0)
    return item


def parse_qa_text(text: str, url: str | None = None) -> list[BankItem]:
    """Questions (and their answers, when given) from text laid out the way extra-
    question pages and question banks are: "Question 1." ... "Answer:" ...

    Falls back to plain "1." numbering when the text never says "Question"."""
    lines = [l.strip() for l in clean_text(text).splitlines()]
    starter = QUESTION_START
    if not any(QUESTION_START.match(l) for l in lines):
        starter = NUMBERED_START

    items: list[BankItem] = []
    section: str | None = None
    question: list[str] | None = None
    answer: list[str] | None = None

    def flush():
        nonlocal question, answer
        if question is not None:
            item = _finish_item(question, answer or [], section, url)
            if item is not None:
                items.append(item)
        question, answer = None, None

    for line in lines:
        if not line:
            continue
        start = starter.match(line)
        if start:
            flush()
            question = [start.group(2)] if start.group(2) else []
            continue
        if question is not None and answer is None and question and line.strip(" .।").lower() in TRUE_FALSE_WORDS:
            # "Statement" then a bare "सही"/"True" line: the line is the answer.
            answer = [line]
            continue
        if question is not None and answer is None:
            begin = ANSWER_START.match(line)
            if begin:
                answer = [begin.group(1)] if begin.group(1) else []
                continue
        if len(line) < 90 and SECTION_LINE.search(line) and "?" not in line:
            flush()
            section = line[:120]
            continue
        if answer is not None:
            answer.append(line)
        elif question is not None:
            question.append(line)
    flush()
    return items


# ---------------------------------------------------------------------------
# The book's own exercises
# ---------------------------------------------------------------------------

EXERCISE_HEADING = re.compile(
    r"^\s*(exercises?|let us enhance our learning|keep the curiosity alive|figure it out|"
    r"questions|think and answer|check your progress|review questions|let us practise)\b",
    re.IGNORECASE,
)
# A new numbered section of the chapter ("4.3 Making Magnets") ends an exercise block.
SECTION_NUMBER = re.compile(r"^\s*\d{1,2}\.\d{1,2}\s+[A-Z]")
EXERCISE_STOP = re.compile(r"^\s*(summary|key ?words|reprint|activity\s+\d|let us (?:explore|recall|find))\b", re.IGNORECASE)
MAX_EXERCISE_LINES = 160
BARE_NUMBER = re.compile(r"^\d{1,2}\s*[.)]?$")


def extract_book_questions(content: str) -> list[BankItem]:
    """The end-of-chapter (and in-chapter) exercise questions printed in the book."""
    lines = [l.strip() for l in (content or "").splitlines()]
    items: list[BankItem] = []
    seen: set[str] = set()

    def keep(current: list[str], section: str) -> None:
        item = _book_item(current, section)
        if item and fingerprint(item.text) not in seen:
            seen.add(fingerprint(item.text))
            items.append(item)

    index = 0
    while index < len(lines):
        if not EXERCISE_HEADING.match(lines[index]) or len(lines[index]) > 60:
            index += 1
            continue
        section = lines[index][:120]
        current: list[str] | None = None
        stop = min(len(lines), index + MAX_EXERCISE_LINES)
        cursor = index + 1
        while cursor < stop:
            line = lines[cursor]
            if SECTION_NUMBER.match(line) or EXERCISE_STOP.match(line) or (
                EXERCISE_HEADING.match(line) and len(line) <= 60
            ):
                break
            number = NUMBERED_START.match(line)
            if number or BARE_NUMBER.match(line):
                if current:
                    keep(current, section)
                current = [number.group(2)] if number and number.group(2) else []
            elif current is not None and line:
                current.append(line)
            cursor += 1
        if current:
            keep(current, section)
        index = max(cursor, index + 1)
    return items


def _book_item(lines: list[str], section: str) -> BankItem | None:
    item = _finish_item(lines, [], section, None)
    if item is None:
        return None
    # No answers in the book: a choice question without its key is still a fine
    # written question for a paper.
    item.type = "short_answer"
    words = len(item.text.split())
    if words < 4 or words > 120:
        return None
    item.marks = 2.0 if words < 30 else 3.0
    return item


# ---------------------------------------------------------------------------
# Fill-in-the-blank questions from the chapter's own sentences
# ---------------------------------------------------------------------------

STOPWORDS = set(
    """a an the and or but if then than that this these those is are was were be been being to of in on at by
    for with from as it its into about over under such can could will would should may might must do does did
    not no yes we you your our they them their he she his her i me my also very more most some many much any
    each every other another which who whom whose what when where why how there here all both only own same so
    too just one two three first second called known used use uses using make made like get got has have had
    while because through between during before after above below around again further once""".split()
)


def _sentences(content: str) -> list[str]:
    flat = re.sub(r"\s+", " ", content or "")
    parts = re.split(r"(?<=[.!])\s+(?=[A-Z])", flat)
    good = []
    for part in parts:
        words = part.split()
        if not 8 <= len(words) <= 32 or "?" in part or not part[0].isupper():
            continue
        if re.search(r"\b(fig\.?|figure|activity|table|page|exercise|you|your)\b", part, re.IGNORECASE):
            continue
        if sum(ch.isdigit() for ch in part) > 6:
            continue
        good.append(part.strip())
    return good


# Words every chapter uses that are never what a blank should test.
SCHOOL_WORDS = set(
    """activity activities observe observed observation table figure example examples picture pictures student
    students teacher class chapter question questions answer answers write written notebook following below above
    given shown along between together piece pieces thing things place places kept keep take taken tried find found
    different similar various several certain usually always often another around small large number numbers
    little great important simple common another right left side sides three seven eight might whether
    instead almost enough really maybe perhaps today which while those these there their other others
    grade textbook reprint curiosity science think comes closer""".split()
)


def _noun_like(word: str) -> bool:
    w = word.lower()
    if w in STOPWORDS or w in SCHOOL_WORDS:
        return False
    # Adverbs, past tenses and -ing forms make poor blanks and give away wrong options.
    return not re.search(r"(ly|ed|ing|ings)$", w)


def _key_terms(content: str) -> Counter:
    words = re.findall(r"[A-Za-z][A-Za-z-]{3,}", content or "")
    counts = Counter(w.lower() for w in words if _noun_like(w))
    return Counter({w: c for w, c in counts.items() if c >= 2 and len(w) >= 5})


def cloze_questions(content: str, count: int, seed: int | None = None) -> list[BankItem]:
    """Fill-in-the-blank multiple-choice questions, built from important sentences of
    the chapter. The blank is a term the chapter uses repeatedly; the wrong options
    are other such terms, so they are plausible but checkably wrong."""
    if count <= 0:
        return []
    rng = random.Random(seed)
    terms = _key_terms(content)
    if len(terms) < 4:
        return []
    ranked_terms = [t for t, _ in terms.most_common(60)]
    candidates = []
    for sentence in _sentences(content):
        tokens = re.findall(r"[A-Za-z][A-Za-z-]{3,}", sentence)
        lowered = [t.lower() for t in tokens]
        in_sentence = [t for t in tokens if t.lower() in terms and lowered.count(t.lower()) == 1]
        if not in_sentence:
            continue
        best = max(in_sentence, key=lambda t: terms[t.lower()])
        definitional = bool(re.search(r"\b(is|are|called|known as|means|refers)\b", sentence))
        candidates.append((definitional, terms[best.lower()], sentence, best))
    rng.shuffle(candidates)
    candidates.sort(key=lambda c: (c[0], c[1]), reverse=True)

    items: list[BankItem] = []
    used_terms: set[str] = set()
    for _definitional, _score, sentence, term in candidates:
        if len(items) >= count:
            break
        if term.lower() in used_terms:
            continue
        pool = [t for t in ranked_terms if t != term.lower() and t not in sentence.lower()]
        # Wrong options in the same form as the answer (plural with plural), so the
        # grammar of the sentence does not give the answer away.
        plural = term.lower().endswith("s")
        same_form = [t for t in pool if t.endswith("s") == plural]
        similar = [t for t in same_form if abs(len(t) - len(term)) <= 4] or same_form or pool
        if len(similar) < 3:
            continue
        wrong = rng.sample(similar[:15], 3)
        options = [term.lower()] + wrong
        rng.shuffle(options)
        blanked = re.sub(rf"\b{re.escape(term)}\b", "_____", sentence, count=1)
        items.append(
            BankItem(text=f"Fill in the blank: {blanked}", type="mcq", options=options, answer=term.lower(),
                     marks=1.0, section="Fill in the blanks")
        )
        used_terms.add(term.lower())
    return items


# ---------------------------------------------------------------------------
# Matching pages and links to chapters
# ---------------------------------------------------------------------------

_MATCH_IGNORE = STOPWORDS | {
    "class", "extra", "question", "questions", "answer", "answers", "chapter", "cbse", "ncert", "important",
    "solutions", "solution", "notes", "mcq", "mcqs", "worksheet", "worksheets", "with", "hindi", "pdf", "free",
    "download", "std", "grade", "6th", "7th", "8th", "9th", "10th",
}


def _match_words(text: str) -> set[str]:
    words = re.findall(r"[a-z]+|[\u0900-\u097f]+", (text or "").lower())
    stems = set()
    for w in words:
        if w in _MATCH_IGNORE or len(w) < 3:
            continue
        stems.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)
    return stems


def title_match(chapter_title: str, other: str) -> float:
    """Share of the chapter title's words found in `other` (0..1)."""
    chapter = _match_words(chapter_title)
    if not chapter:
        return 0.0
    return len(chapter & _match_words(other)) / len(chapter)


MIN_TITLE_MATCH = 0.75


def best_topic_for(title: str, topics: list):
    scored = sorted(((title_match(t.title, title), t) for t in topics), key=lambda p: p[0], reverse=True)
    if scored and scored[0][0] >= MIN_TITLE_MATCH and (len(scored) == 1 or scored[1][0] < scored[0][0]):
        return scored[0][1]
    return None


def chapter_links(page: WebPage, topics: list) -> dict[int, str]:
    """For an index page, the link that belongs to each chapter (topic id -> url)."""
    found: dict[int, tuple[float, str]] = {}
    for url, text in page.links:
        if urlparse(url).scheme not in {"http", "https"} or url.rstrip("/") == page.url.rstrip("/"):
            continue
        # A "Hindi" link on an English book's page is the Hindi-medium version of the
        # chapter; on a Hindi book's page it is the chapter itself.
        hindi_link = bool(re.search(r"\bhindi\b", text, re.IGNORECASE))
        for topic in topics:
            if hindi_link and not re.search(r"[\u0900-\u097f]", topic.title):
                continue
            score = title_match(topic.title, text)
            if score >= MIN_TITLE_MATCH and score > found.get(topic.id, (0.0, ""))[0]:
                found[topic.id] = (score, url)
    return {topic_id: url for topic_id, (_s, url) in found.items()}


# ---------------------------------------------------------------------------
# Storing
# ---------------------------------------------------------------------------


def save_items(db: Session, student_id: int, topic_id: int, items: list[BankItem], source: str) -> int:
    """Add new questions to a chapter's bank, skipping ones it already has."""
    existing = {fp for (fp,) in db.query(BankQuestion.fingerprint).filter(BankQuestion.topic_id == topic_id).all()}
    added = 0
    for item in items:
        fp = fingerprint(item.text)
        if fp in existing:
            continue
        existing.add(fp)
        db.add(
            BankQuestion(
                student_id=student_id,
                topic_id=topic_id,
                source=source,
                source_url=item.source_url[:500] if item.source_url else None,
                section=item.section[:120] if item.section else None,
                text=item.text,
                type=item.type,
                options=item.options,
                answer=item.answer,
                marks=item.marks,
                fingerprint=fp,
            )
        )
        added += 1
    db.flush()
    return added


def add_book_exercises(db: Session, student_id: int, topics: list) -> int:
    """Put each chapter's printed exercises into its bank. Safe to repeat."""
    total = 0
    for topic in topics:
        if topic.content:
            total += save_items(db, student_id, topic.id, extract_book_questions(topic.content), "book")
    return total


MAX_INDEX_PAGES = 30


def import_from_url(db: Session, student_id: int, topics: list, url: str, topic_id: int | None = None) -> list[dict]:
    """Import a web page into the bank.

    A chapter page goes to the chosen chapter, or to the chapter its title names. A
    subject index page (a list of links, one per chapter) is followed: every link
    whose text names one of the book's chapters is fetched and filed under it."""
    page = fetch_page(url)
    items = parse_qa_text(page.text, page.url)
    by_id = {t.id: t for t in topics}

    target = by_id.get(topic_id) if topic_id else best_topic_for(page.title, topics)
    if len(items) >= 3 and target is not None:
        added = save_items(db, student_id, target.id, items, "web")
        return [{"topic_id": target.id, "chapter": target.title, "url": page.url, "found": len(items), "added": added}]

    links = chapter_links(page, topics)
    if topic_id:
        links = {topic_id: links[topic_id]} if topic_id in links else {}
    if not links:
        if items:
            raise ValueError(
                f"Found {len(items)} questions, but could not tell which chapter they belong to. "
                "Pick the chapter and import again."
            )
        raise ValueError(
            "No questions or chapter links found on that page. Open the page for one chapter and use its "
            "address, or copy the questions and paste them instead."
        )

    results = []
    for chapter_id, link in list(links.items())[:MAX_INDEX_PAGES]:
        topic = by_id[chapter_id]
        try:
            chapter_page = fetch_page(link)
        except ValueError as exc:
            results.append({"topic_id": chapter_id, "chapter": topic.title, "url": link, "found": 0, "added": 0,
                            "error": str(exc)})
            continue
        found = parse_qa_text(chapter_page.text, chapter_page.url)
        added = save_items(db, student_id, chapter_id, found, "web")
        results.append({"topic_id": chapter_id, "chapter": topic.title, "url": link, "found": len(found), "added": added})
    return results


# ---------------------------------------------------------------------------
# Backup quizzes and papers
# ---------------------------------------------------------------------------

BACKUP_NOTE = "The AI is unavailable right now (every key has run out), so these questions come from your question bank."


# Offline marking compares key words, which is fair for a short answer ("Lodestone",
# "At the poles") and unfair for a paragraph, so longer answers stay out of quizzes.
MAX_OFFLINE_ANSWER_CHARS = 120


def _markable(question: BankQuestion) -> bool:
    if question.type == "mcq":
        return bool(question.options and question.answer and question.answer in question.options)
    return bool(question.answer and len(question.answer) <= MAX_OFFLINE_ANSWER_CHARS)


def backup_quiz(
    db: Session,
    topics: list,
    count: int,
    materials: dict[int, str] | None = None,
    seed: int | None = None,
    prefer_written: bool = False,
) -> GeneratedQuiz:
    """A quiz with no AI: answered bank questions first, then fill-in-the-blanks from
    the chapters' own text. Everything in it can be marked offline."""
    rng = random.Random(seed)
    bank = [q for q in db.query(BankQuestion).filter(BankQuestion.topic_id.in_([t.id for t in topics])).all() if _markable(q)]
    rng.shuffle(bank)
    # Choice questions are the most dependable to mark offline: put them first. Written
    # answers make up at most half, the rest are fill-in-the-blanks.
    bank.sort(key=lambda q: q.type != "mcq")
    choices = [q for q in bank if q.type == "mcq"]
    if prefer_written:
        # The end-of-day test: written answers first, longest (most marks) first.
        written = sorted((q for q in bank if q.type != "mcq"), key=lambda q: -(q.marks or 1))
        picked = (written[: count - count // 4] + choices)[:count]
    else:
        written = [q for q in bank if q.type != "mcq"][: max(1, count // 2)]
        picked = (choices + written)[: max(1, count - count // 3)]

    chosen: list[GeneratedQuestion] = []
    for q in picked:
        chosen.append(
            GeneratedQuestion(
                text=q.text,
                type="mcq" if q.type == "mcq" else "short_answer",
                options=q.options if q.type == "mcq" else None,
                correct_answer=q.answer,
                difficulty="easy" if (q.marks or 1) <= 1 else "medium",
            )
        )
    needed = count - len(chosen)
    if needed > 0:
        per_topic = max(1, -(-needed // max(1, len(topics))))
        fills: list[BankItem] = []
        for topic in topics:
            text = (materials or {}).get(topic.id) or topic.content or ""
            fills += cloze_questions(text, per_topic + 1, seed=rng.randint(0, 10**6))
        rng.shuffle(fills)
        for item in fills[:needed]:
            chosen.append(
                GeneratedQuestion(text=item.text, type="mcq", options=item.options, correct_answer=item.answer,
                                  difficulty="easy")
            )
    # Too few blanks (a Hindi chapter gets none): fill the quiz from the rest of the bank.
    for q in [q for q in bank if q not in picked][: max(0, count - len(chosen))]:
        chosen.append(
            GeneratedQuestion(
                text=q.text,
                type="mcq" if q.type == "mcq" else "short_answer",
                options=q.options if q.type == "mcq" else None,
                correct_answer=q.answer,
                difficulty="easy" if (q.marks or 1) <= 1 else "medium",
            )
        )
    if not chosen:
        raise ValueError(
            "The AI is unavailable and this chapter has no backup questions yet. Upload the book's PDF or add a "
            "question bank for it on the Books page, or add another AI key."
        )
    rng.shuffle(chosen)
    return GeneratedQuiz(questions=chosen[:count])


DEFAULT_PAPER_MARKS = 40


def default_scheme(total: float) -> list[tuple[float, int]]:
    """A usual A/B/C layout: about a quarter one-markers, then threes, then fives."""
    ones = max(1, int(total * 0.25))
    threes = max(1, int(total * 0.375 // 3))
    fives = max(0, int((total - ones - threes * 3) // 5))
    ones += int(total - ones - threes * 3 - fives * 5)  # make the marks add up exactly
    return [(1.0, ones), (3.0, threes), (5.0, fives)]


def backup_paper(
    db: Session,
    topics: list,
    title: str,
    scheme: list[tuple[float, int]] | None = None,
    total_marks: float | None = None,
    materials: dict[int, str] | None = None,
    seed: int | None = None,
) -> ParsedQuestionPaper:
    """A question paper with no AI, from every bank question of the chosen chapters
    (book exercises included) plus fill-in-the-blanks for the one-mark section.

    With a marking scheme, each "count x marks" slot is filled with the bank question
    closest in weight; without one, a usual A/B/C layout is built up to the total."""
    rng = random.Random(seed)
    pool = db.query(BankQuestion).filter(BankQuestion.topic_id.in_([t.id for t in topics])).all()
    rng.shuffle(pool)
    fills: list[BankItem] = []
    for topic in topics:
        text = (materials or {}).get(topic.id) or topic.content or ""
        fills += cloze_questions(text, 8, seed=rng.randint(0, 10**6))
    rng.shuffle(fills)

    def weight(q) -> float:
        return float(q.marks or (5.0 if q.type == "long_answer" else 2.0))

    one_markers: list = fills + [q for q in pool if weight(q) <= 1]
    scheme = scheme or default_scheme(float(total_marks or DEFAULT_PAPER_MARKS))

    questions: list[ParsedPaperQuestion] = []
    used: set[int] = set()
    number = 1
    for slot, (marks, count) in enumerate(sorted(scheme, key=lambda s: s[0])):
        section = f"Section {'ABCDEFGH'[slot % 8]}"
        for _ in range(count):
            pick = None
            if marks <= 1:
                while one_markers and pick is None:
                    candidate = one_markers.pop()
                    if isinstance(candidate, BankItem) or candidate.id not in used:
                        pick = candidate
            if pick is None:
                spare = [q for q in pool if q.id not in used]
                if spare:
                    pick = min(spare, key=lambda q: abs(weight(q) - marks))
            if pick is None:
                break
            if isinstance(pick, BankQuestion):
                used.add(pick.id)
            text = pick.text
            if pick.options:
                text += "\n" + "\n".join(f"({chr(97 + i)}) {o}" for i, o in enumerate(pick.options))
            questions.append(
                ParsedPaperQuestion(
                    number=str(number), text=text, marks=marks, section=section,
                    expected_answer=pick.answer or None,
                    marking_points=f"{marks:g} - matches the expected answer" if pick.answer else None,
                )
            )
            number += 1
    if not questions:
        raise ValueError(
            "The AI is unavailable and these chapters have no backup questions yet. Upload the book's PDF or add a "
            "question bank on the Books page, or add another AI key."
        )
    return ParsedQuestionPaper(
        title=f"{title} (from your question bank)",
        total_marks=sum(q.marks or 0 for q in questions),
        questions=questions,
    )


# ---------------------------------------------------------------------------
# Marking written answers without AI
# ---------------------------------------------------------------------------


def _answer_words(text: str) -> set[str]:
    found = re.findall(r"[a-z0-9]+", (text or "").lower())
    return {
        w[:-1] if w.endswith("s") and len(w) > 4 else w
        for w in found
        if w not in STOPWORDS and (len(w) > 2 or w.isdigit())
    }


def keyword_mark(reference: str, student_answer: str) -> float:
    """Share of the reference answer's key words that the student's answer contains.

    A rough stand-in for the AI marker, used only when no key works: generous on
    wording, strict on the facts that matter. Returns 0..1 in quarter steps."""
    key = _answer_words(reference)
    given = _answer_words(student_answer)
    if not key or not given:
        return 0.0
    if len(key) <= 3:
        return 1.0 if key <= given else (0.5 if key & given else 0.0)
    recall = len(key & given) / len(key)
    if recall >= 0.6:
        return 1.0
    return round(min(1.0, recall / 0.6) * 4) / 4


def split_by_chapters(text: str, topics: list) -> dict[int, str]:
    """Cut a whole-book question bank into chapters at the lines that name them.

    Question banks for a full book print each chapter's name as a heading; the text
    under a heading belongs to that chapter until the next one."""
    parts: dict[int, list[str]] = {}
    current: int | None = None
    for line in clean_text(text).splitlines():
        stripped = line.strip()
        if stripped and len(stripped) <= 90 and "?" not in stripped and not QUESTION_START.match(stripped):
            topic = best_topic_for(stripped, topics)
            if topic is not None:
                current = topic.id
                continue
        if current is not None:
            parts.setdefault(current, []).append(line)
    return {topic_id: "\n".join(lines) for topic_id, lines in parts.items()}
