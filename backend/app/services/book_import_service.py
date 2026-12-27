import json
import re

from app.schemas.book import ExtractedBook, ExtractedChapter
from app.services.llm_service import LLMService

# Pass 1 - cheap structural read of the whole book. Content is deliberately NOT
# requested here: asking for every chapter's full text in one response reliably
# blows the output-token limit on a real textbook and truncates mid-book.
STRUCTURE_PROMPT = """You are reading a school textbook (PDF). Extract its chapter structure.

Instructions:
1. Identify the book's title, and the class/grade it is meant for if printed (6-12). If the grade is not
   stated anywhere, return null for it - do not guess.
2. Propose a short subject code of 2-6 uppercase letters for the book's subject (e.g. "SCI", "MATH",
   "HIST", "PHY", "BIO").
3. List EVERY chapter in order. For each chapter capture:
   - "number": the chapter label exactly as printed ("1", "7", "12").
   - "title": the chapter's title.
   - "summary": one sentence describing what the chapter covers.
4. Include only real chapters. Skip the preface, table of contents, answer keys, appendices and index.

Return STRICT JSON only - no markdown code fences, no commentary - matching exactly this shape:
{
  "book_title": "string",
  "subject_code": "string",
  "grade": number | null,
  "chapters": [
    {"number": "string", "title": "string", "summary": "string"}
  ]
}"""

# Pass 2 - one call per chapter, so each response only has to carry one chapter's text.
CHAPTER_CONTENT_PROMPT = """From the attached textbook (PDF), extract the FULL text of this chapter only:

CHAPTER {number}: {title}

Instructions:
- Reproduce the chapter's body text in reading order, preserving its section headings.
- Include worked examples, definitions, formulae and end-of-chapter exercises.
- Do not summarise, shorten or rewrite. Do not add commentary of your own.
- Start at this chapter's first heading and stop before the next chapter begins.

Return the chapter text as plain text, with no markdown code fences and no preamble."""


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


def extract_book_structure(llm: LLMService, file_bytes: bytes, mime_type: str) -> ExtractedBook:
    """Read a whole book PDF and return its chapter list (without full content)."""
    raw = llm.extract_document(STRUCTURE_PROMPT, file_bytes, mime_type)
    cleaned = _strip_code_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the book structure as JSON: {exc}") from exc
    book = ExtractedBook.model_validate(data)
    if not book.chapters:
        raise ValueError("No chapters could be identified in this document.")
    return book


def extract_chapter_content(
    llm: LLMService, file_bytes: bytes, mime_type: str, chapter: ExtractedChapter
) -> str:
    """Extract one chapter's full text from the book PDF."""
    prompt = CHAPTER_CONTENT_PROMPT.format(number=chapter.number, title=chapter.title)
    text = llm.extract_document(prompt, file_bytes, mime_type)
    return _strip_code_fences(text).strip()


def delete_subject_and_contents(db, subject) -> dict[str, int]:
    """Delete a book/subject and everything hanging off it.

    Done explicitly and in dependency order because these foreign keys have no
    ON DELETE CASCADE - removing the subject first would just raise an integrity
    error and leave orphaned quizzes and attempts behind.
    """
    from pathlib import Path

    from app.models.attempt import QuizAttempt
    from app.models.paper_submission import PaperQuestionMark, PaperSubmission, PaperSubmissionImage
    from app.models.study_session import StudySessionEvent
    from app.models.progress import StudentTopicProgress
    from app.models.question import Question
    from app.models.question_paper import PastPaperQuestion, QuestionPaper
    from app.models.quiz import Quiz
    from app.models.response import QuestionResponse
    from app.models.syllabus_topic import SyllabusTopic
    from app.models.video_check import VideoCheck

    topic_ids = [t.id for t in db.query(SyllabusTopic.id).filter(SyllabusTopic.subject_id == subject.id).all()]
    topic_ids = [row[0] if isinstance(row, tuple) else row for row in topic_ids] or [-1]
    quiz_ids = [row[0] for row in db.query(Quiz.id).filter(Quiz.subject_id == subject.id).all()] or [-1]
    question_ids = [
        row[0] for row in db.query(Question.id).filter(
            (Question.quiz_id.in_(quiz_ids)) | (Question.topic_id.in_(topic_ids))
        ).all()
    ] or [-1]
    attempt_ids = [row[0] for row in db.query(QuizAttempt.id).filter(QuizAttempt.quiz_id.in_(quiz_ids)).all()] or [-1]
    paper_ids = [row[0] for row in db.query(QuestionPaper.id).filter(QuestionPaper.subject_id == subject.id).all()] or [-1]

    removed = {}
    opts = {"synchronize_session": False}

    removed["responses"] = db.query(QuestionResponse).filter(
        (QuestionResponse.attempt_id.in_(attempt_ids)) | (QuestionResponse.question_id.in_(question_ids))
    ).delete(**opts)
    removed["attempts"] = db.query(QuizAttempt).filter(QuizAttempt.id.in_(attempt_ids)).delete(**opts)
    removed["questions"] = db.query(Question).filter(Question.id.in_(question_ids)).delete(**opts)
    removed["quizzes"] = db.query(Quiz).filter(Quiz.id.in_(quiz_ids)).delete(**opts)
    # Marked answer sheets point at the paper's questions, so they go first.
    submission_ids = [
        row[0] for row in db.query(PaperSubmission.id).filter(PaperSubmission.paper_id.in_(paper_ids)).all()
    ] or [-1]
    db.query(PaperQuestionMark).filter(PaperQuestionMark.submission_id.in_(submission_ids)).delete(**opts)
    db.query(PaperSubmissionImage).filter(PaperSubmissionImage.submission_id.in_(submission_ids)).delete(**opts)
    removed["submissions"] = db.query(PaperSubmission).filter(PaperSubmission.id.in_(submission_ids)).delete(**opts)
    # Study sessions keep their history; they just stop pointing at the deleted book.
    db.query(StudySessionEvent).filter(StudySessionEvent.paper_id.in_(paper_ids)).update({StudySessionEvent.paper_id: None}, **opts)
    db.query(StudySessionEvent).filter(StudySessionEvent.topic_id.in_(topic_ids)).update({StudySessionEvent.topic_id: None}, **opts)
    removed["paper_questions"] = db.query(PastPaperQuestion).filter(
        PastPaperQuestion.paper_id.in_(paper_ids)).delete(**opts)
    removed["papers"] = db.query(QuestionPaper).filter(QuestionPaper.id.in_(paper_ids)).delete(**opts)
    removed["progress"] = db.query(StudentTopicProgress).filter(
        StudentTopicProgress.topic_id.in_(topic_ids)).delete(**opts)
    # video checks keep their history; they just stop pointing at a deleted topic
    db.query(VideoCheck).filter(VideoCheck.topic_id.in_(topic_ids)).update(
        {VideoCheck.topic_id: None}, **opts)
    removed["chapters"] = db.query(SyllabusTopic).filter(SyllabusTopic.subject_id == subject.id).delete(**opts)

    stored = subject.file_path
    db.delete(subject)
    db.commit()

    if stored:
        try:
            Path(stored).unlink(missing_ok=True)
        except OSError:
            pass  # the row is gone; a stray file is not worth failing the request

    return removed
