"""Find which chapter(s) a mentor question is about, and supply their text.

The mentor's base context lists every topic by title only - it has to stay small. But
a question like "help me solve the chapter 6 exercise" can only be answered if the
chapter's actual questions are in the prompt. This picks the chapters a question refers
to and returns their stored text, so the mentor answers from the real book.
"""
import re

from sqlalchemy.orm import Session

from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic

# "chapter 6", "ch 6", "chapter-6", "ch.6", "lesson 6", "unit 6"
CHAPTER_REFERENCE = re.compile(r"\b(?:chapter|chap|ch|unit|lesson)\s*\.?\s*-?\s*(\d{1,2})\b", re.IGNORECASE)

# Words too common to identify a chapter by title.
STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "with", "my", "me",
    "is", "are", "what", "how", "why", "can", "you", "help", "solve", "explain", "from",
    "chapter", "exercise", "exercises", "question", "questions", "problem", "problems",
    "book", "maths", "math", "please", "give", "about", "this", "that", "it", "do",
}

def _limits() -> tuple[int, int]:
    """Context budget, from settings so it can be tuned to the local model."""
    from app.core.config import get_settings

    settings = get_settings()
    return settings.max_chapters_in_context, settings.chapter_context_chars


# Kept for callers and tests that want the defaults without a settings load.
MAX_CHAPTERS = 2
MAX_CHARS_PER_CHAPTER = 12000


def _title_overlap(question_words: set[str], title: str) -> int:
    title_words = {w for w in re.findall(r"[a-z]+", title.lower()) if w not in STOPWORDS and len(w) > 2}
    return len(question_words & title_words)


def find_relevant_chapters(db: Session, student_id: int, question: str) -> list[SyllabusTopic]:
    """Rank the student's chapters against the question and return the best matches
    that actually have text stored."""
    topics = (
        db.query(SyllabusTopic)
        .join(Subject, Subject.id == SyllabusTopic.subject_id)
        .filter(Subject.student_id == student_id, SyllabusTopic.content.isnot(None))
        .all()
    )
    if not topics:
        return []

    numbers = {m.group(1) for m in CHAPTER_REFERENCE.finditer(question)}
    question_words = {
        w for w in re.findall(r"[a-z]+", question.lower()) if w not in STOPWORDS and len(w) > 2
    }

    scored: list[tuple[int, SyllabusTopic]] = []
    for topic in topics:
        score = 0
        if numbers and str(topic.module or "").strip() in numbers:
            score += 10  # an explicit "chapter 6" is a strong, deliberate signal
        subject_name = topic.subject.name.lower() if topic.subject else ""
        if subject_name and any(w in subject_name for w in question_words):
            score += 2
        score += _title_overlap(question_words, topic.title) * 3
        if score > 0:
            scored.append((score, topic))

    scored.sort(key=lambda pair: (-pair[0], pair[1].order))
    max_chapters, _ = _limits()
    return [topic for _score, topic in scored[:max_chapters]]


def build_chapter_context(topics: list[SyllabusTopic]) -> str:
    """Render matched chapters as prompt context, truncated so one long chapter can't
    crowd out the rest of the prompt."""
    if not topics:
        return ""
    _, budget = _limits()
    blocks = ["", "CHAPTER MATERIAL (from the student's own book - answer from this)"]
    for topic in topics:
        label = f"Chapter {topic.module}: {topic.title}" if topic.module else topic.title
        subject = topic.subject.name if topic.subject else ""
        text = (topic.content or "")[:budget]
        truncated = " [...truncated]" if len(topic.content or "") > budget else ""
        blocks.append(f"\n--- {subject} / {label} ---\n{text}{truncated}")
    return "\n".join(blocks)
