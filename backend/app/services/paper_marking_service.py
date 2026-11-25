"""Marking answer sheets, and letting a strong result complete the chapters examined."""
import json
import re
from dataclasses import dataclass
from types import SimpleNamespace
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.paper_submission import PaperQuestionMark, PaperSubmission
from app.models.progress import StudentTopicProgress
from app.models.question_paper import QuestionPaper
from app.services.llm_service import LLMService

# A paper scored at or above this is treated as mastery of the chapters it examined,
# matching how a strong quiz completes its topic.
COMPLETION_THRESHOLD_PERCENT = 80.0

# Transcription quality gates. Marking from a bad read is worse than not marking:
# it puts a wrong score on a child's work and can wrongly complete chapters.
MIN_CHARS_PER_PAGE_TO_MARK = 40
ILLEGIBLE_MARKER = "(illegible)"
MAX_ILLEGIBLE_RATIO = 0.4

# Marking is deterministic by design; see the comment at the call site.
GRADING_TEMPERATURE = 0.0

TRANSCRIBE_PROMPT = """This image is one page of a student's handwritten answer sheet.

Transcribe everything on the page as faithfully as you can:
- Keep the question numbers exactly as the student wrote them.
- Transcribe working, equations and final answers, not just the answers.
- For a diagram, describe what has been drawn and any labels or measurements on it.
- Write "(illegible)" for anything you genuinely cannot read, rather than guessing.

Return plain text only, with no commentary of your own."""

MARKING_PROMPT = """You are marking a student's exam answers against the answer key below.

QUESTION PAPER AND ANSWER KEY
{questions_block}

THE STUDENT'S ANSWER SHEET (transcribed from photographs)
{answers_block}

How to mark:
1. Mark every question in the paper. If the student did not attempt one, award 0.
2. Work through a question's marking points one at a time. Award a point's marks when the
   student's answer shows that point, even if they word it differently or less formally
   than the key. Add the earned points together for that question's mark.
3. A correct answer reached by a different valid method earns full marks.
4. A correct final value with no working earns the marks for the result but not the marks
   allocated to method.
5. Never award more than a question's maximum marks.
6. A transcription marked "(illegible)" means the photo was unclear, not that the student
   was wrong. Award what the visible work supports and say so in the comment.
7. Keep each comment to one sentence a student can act on, naming the point they missed.

Return STRICT JSON only - no markdown fences, no commentary - matching exactly:
{{
  "marks": [
    {{"number": "<question number exactly as printed>", "awarded_marks": number, "comment": "string"}}
  ],
  "feedback": "two or three sentences on what to work on next"
}}"""


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


@dataclass
class Transcription:
    """The read of an answer sheet, separated from any judgement about it.

    Transcription and marking are deliberately distinct steps: when a mark looks
    wrong, the first question is always whether the page was read correctly.
    """

    text: str
    pages_read: int
    pages_failed: int
    source: str  # "ocr" | "vision" | "mixed"

    @property
    def illegible_ratio(self) -> float:
        words = max(1, len(self.text.split()))
        return self.text.count(ILLEGIBLE_MARKER) / words

    @property
    def is_reliable(self) -> bool:
        """Whether this is good enough to mark from."""
        if self.pages_read == 0:
            return False
        if len(self.text.strip()) < MIN_CHARS_PER_PAGE_TO_MARK * self.pages_read:
            return False
        return self.illegible_ratio <= MAX_ILLEGIBLE_RATIO

    @property
    def may_complete_chapters(self) -> bool:
        """Whether a strong score from this read should retire chapters automatically.

        Only an OCR-sourced read qualifies. A local vision model was measured
        fabricating content - given a page reading "12 x 7 = 84" it returned
        "2 x (8 + 5) = 26" - and because that output is fluent and confident it passes
        every length and legibility check here. So a vision-sourced read may still be
        marked, but it must not silently mark a chapter complete.
        """
        return self.is_reliable and self.source == "ocr"

    @property
    def problem(self) -> str | None:
        if self.pages_read == 0:
            return "None of the pages could be read."
        if len(self.text.strip()) < MIN_CHARS_PER_PAGE_TO_MARK * self.pages_read:
            return "Too little text was recovered from these photos to mark fairly."
        if self.illegible_ratio > MAX_ILLEGIBLE_RATIO:
            return "Too much of the handwriting was unreadable to mark fairly."
        return None


def transcribe_pages(llm: LLMService, pages: list[tuple[bytes, str]]) -> Transcription:
    """Read answer pages, preferring OCR for printed text and vision for handwriting.

    OCR is tried first because it is far faster on CPU and better on printed text; the
    model is used when OCR is unavailable or unsure, which is the handwriting case.
    """
    from app.services import ocr_service

    transcripts: list[str] = []
    read = failed = 0
    sources: set[str] = set()

    for index, (data, mime_type) in enumerate(pages, start=1):
        text = ""
        ocr = ocr_service.read_image(data)
        if ocr.is_reliable:
            text = ocr.text
            sources.add("ocr")
        else:
            try:
                text = _strip_code_fences(llm.extract_document(TRANSCRIBE_PROMPT, data, mime_type)).strip()
                sources.add("vision")
            except Exception as exc:
                transcripts.append(f"--- Page {index} ---\n(this page could not be read: {exc})")
                failed += 1
                continue

        if text:
            transcripts.append(f"--- Page {index} ---\n{text}")
            read += 1
        else:
            transcripts.append(f"--- Page {index} ---\n{ILLEGIBLE_MARKER}")
            failed += 1

    source = "mixed" if len(sources) > 1 else (sources.pop() if sources else "vision")
    return Transcription(
        text="\n\n".join(transcripts), pages_read=read, pages_failed=failed, source=source
    )


def transcribe_answer_pages(llm: LLMService, pages: list[tuple[bytes, str]]) -> str:
    """Read each photographed page. One call per page: a single call carrying several
    images is far likelier to skip or conflate pages."""
    transcripts = []
    for index, (data, mime_type) in enumerate(pages, start=1):
        try:
            text = llm.extract_document(TRANSCRIBE_PROMPT, data, mime_type)
        except Exception as exc:  # one unreadable page must not lose the rest
            text = f"(this page could not be read: {exc})"
        transcripts.append(f"--- Page {index} ---\n{_strip_code_fences(text).strip()}")
    return "\n\n".join(transcripts)


def _questions_with_answer_key(paper: QuestionPaper) -> str:
    """Render each question with its model answer and marking points.

    A question imported from a PDF has no key, so it is rendered without one and the
    model falls back to judging from its own knowledge - weaker, but still marked.
    """
    blocks = []
    for q in paper.questions:
        block = [f"{q.number}. [{q.marks or 0:g} marks] {q.text}"]
        if q.expected_answer:
            block.append(f"   MODEL ANSWER: {q.expected_answer}")
        if q.marking_points:
            points = "\n".join(f"     {line.strip()}" for line in q.marking_points.splitlines() if line.strip())
            block.append(f"   MARKING POINTS:\n{points}")
        if not q.expected_answer and not q.marking_points:
            block.append("   (no answer key stored - judge this one on your own knowledge)")
        blocks.append("\n".join(block))
    return "\n\n".join(blocks)


def mark_with_ai(llm: LLMService, paper: QuestionPaper, transcript: str) -> dict:
    questions_block = _questions_with_answer_key(paper) or "No questions recorded."
    prompt = MARKING_PROMPT.format(questions_block=questions_block, answers_block=transcript)
    # Zero temperature: a mark decides whether a chapter counts as complete, so the
    # same answer sheet must always produce the same score. Measured on a local 3B
    # model, the same sheet scored between 5 and 8 out of 10 at temperature 0.2.
    raw = llm.generate(
        prompt,
        "You are an experienced examiner marking a school exam fairly.",
        temperature=GRADING_TEMPERATURE,
    )
    try:
        return json.loads(_strip_code_fences(raw))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the marking result: {exc}") from exc


def apply_marks(
    db: Session,
    submission: PaperSubmission,
    paper: QuestionPaper,
    awarded_by_number: dict[str, float],
    comments_by_number: dict[str, str] | None,
    marked_by: str,
    feedback: str | None = None,
    may_complete_chapters: bool = True,
) -> PaperSubmission:
    """Replace this submission's marks and recompute its score.

    `may_complete_chapters` is False when the marks came from a transcription that
    cannot be trusted to that degree. The score is still recorded either way.
    """
    comments_by_number = comments_by_number or {}
    submission.marks.clear()
    db.flush()

    awarded_total = 0.0
    max_total = 0.0
    for question in paper.questions:
        maximum = float(question.marks or 0)
        # Clamp: neither a model nor a typo may award more than the question is worth.
        awarded = max(0.0, min(float(awarded_by_number.get(question.number, 0.0)), maximum))
        awarded_total += awarded
        max_total += maximum
        db.add(
            PaperQuestionMark(
                submission_id=submission.id,
                question_id=question.id,
                awarded_marks=awarded,
                max_marks=maximum,
                comment=comments_by_number.get(question.number),
            )
        )

    submission.awarded_marks = round(awarded_total, 2)
    submission.total_marks = round(max_total, 2)
    submission.score_percent = round((awarded_total / max_total * 100), 1) if max_total > 0 else 0.0
    submission.marked_by = marked_by
    submission.marked_at = datetime.now(timezone.utc)
    submission.feedback = feedback

    if may_complete_chapters:
        _complete_chapters_on_strong_score(db, submission, paper)
    db.commit()
    db.refresh(submission)
    return submission


def _complete_chapters_on_strong_score(
    db: Session, submission: PaperSubmission, paper: QuestionPaper
) -> None:
    """A strong paper completes the chapters it examined, the same way a strong quiz
    completes its topic. Progress is only ever upgraded, never pulled back."""
    if (submission.score_percent or 0) < COMPLETION_THRESHOLD_PERCENT:
        return

    for topic in paper.topics:
        progress = (
            db.query(StudentTopicProgress)
            .filter(
                StudentTopicProgress.student_id == submission.student_id,
                StudentTopicProgress.topic_id == topic.id,
            )
            .first()
        )
        if progress is None:
            db.add(
                StudentTopicProgress(
                    student_id=submission.student_id, topic_id=topic.id, status="completed"
                )
            )
        elif progress.status != "completed":
            progress.status = "completed"

# ---------------------------------------------------------------------------
# Per-question marking against the key
# ---------------------------------------------------------------------------

# A marking point line looks like "2 - substitutes correctly".
MARKING_POINT = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*[-–:]\s*(.+)$")

POINT_PROMPT = """Decide which marking points a student earned.

QUESTION: {question}
MODEL ANSWER: {expected}

MARKING POINTS:
{points_block}

THE STUDENT WROTE:
{answer}

For each marking point, decide whether the student's answer shows it. Award a point when
the student shows it, even if worded differently, less formally, or reached by another
valid method. Do not require the student to match the model answer's wording.

Return STRICT JSON only, one entry per marking point, in the same order:
{{"earned": [true, false, ...], "comment": "one short sentence naming what was missed"}}"""


def parse_marking_points(marking_points: str | None) -> list[tuple[float, str]]:
    """Split stored marking points into (marks, description) pairs."""
    if not marking_points:
        return []
    parsed = []
    for line in marking_points.splitlines():
        match = MARKING_POINT.match(line)
        if match:
            parsed.append((float(match.group(1)), match.group(2).strip()))
    return parsed


def mark_question_by_points(
    llm: LLMService, question, student_answer: str
) -> tuple[float, str] | None:
    """Mark one question by asking which marking points were earned.

    The model makes a yes/no judgement per point and **this function does the
    arithmetic**. That split is deliberate: measured on a local 3B model, binary
    judgements were reliable while picking a mark out of a total was not - asked to
    score a whole paper it under-credited answers that were fully correct.

    Returns None when the question has no usable marking points, so the caller can fall
    back to whole-paper marking.
    """
    points = parse_marking_points(question.marking_points)
    if not points:
        return None

    points_block = "\n".join(f"{i + 1}. [{m:g} marks] {d}" for i, (m, d) in enumerate(points))
    prompt = POINT_PROMPT.format(
        question=question.text,
        expected=question.expected_answer or "(not recorded)",
        points_block=points_block,
        answer=student_answer or "(nothing written for this question)",
    )
    raw = llm.generate(
        prompt,
        "You are an experienced examiner deciding which marking points a student earned.",
        temperature=GRADING_TEMPERATURE,
    )
    try:
        data = json.loads(_strip_code_fences(raw))
        earned = data.get("earned") or []
    except (json.JSONDecodeError, AttributeError):
        return None

    if not isinstance(earned, list):
        return None

    # We add the marks up, not the model.
    awarded = sum(
        marks for (marks, _), was_earned in zip(points, earned) if bool(was_earned)
    )
    maximum = question.marks if question.marks is not None else sum(m for m, _ in points)
    awarded = min(awarded, maximum)
    return awarded, str(data.get("comment", ""))[:500]

def split_transcript_by_question(transcript: str, questions) -> dict[str, str]:
    """Split an answer sheet into each question's answer.

    Answer sheets are numbered, so the split is done by locating each question's number
    at the start of a line. A number that never appears returns an empty answer, which
    is marked as unattempted rather than skipped.
    """
    numbers = [str(q.number) for q in questions]
    # Longest first, so "10" is not matched by the pattern for "1".
    by_length = sorted(numbers, key=len, reverse=True)
    positions: list[tuple[int, str]] = []

    for number in by_length:
        pattern = re.compile(rf"^\s*{re.escape(number)}\s*[.).:]", re.MULTILINE)
        match = pattern.search(transcript)
        if match and not any(number == n for _, n in positions):
            positions.append((match.start(), number))

    positions.sort()
    answers = {number: "" for number in numbers}
    for index, (start, number) in enumerate(positions):
        end = positions[index + 1][0] if index + 1 < len(positions) else len(transcript)
        body = transcript[start:end].strip()
        # Drop page separators the transcription inserted.
        body = re.sub(r"^--- Page \d+ ---\s*", "", body, flags=re.MULTILINE).strip()
        answers[number] = body
    return answers


def mark_paper(llm: LLMService, paper: QuestionPaper, transcript: str) -> dict:
    """Mark a paper, question by question wherever an answer key allows it.

    Measured on a local 3B model against a hand-marked sheet, point-by-point marking
    had an absolute error of 1 mark out of 10 where marking the whole paper in one call
    had an error of 4 - it under-credited answers that were fully correct. Questions
    without marking points fall back to the whole-paper prompt.
    """
    answers = split_transcript_by_question(transcript, paper.questions)

    marks: list[dict] = []
    unkeyed = []
    for question in paper.questions:
        result = mark_question_by_points(llm, question, answers.get(str(question.number), ""))
        if result is None:
            unkeyed.append(question)
            continue
        awarded, comment = result
        marks.append({"number": str(question.number), "awarded_marks": awarded, "comment": comment})

    # Anything without a usable key is marked the old way, in one call.
    if unkeyed:
        fallback_paper = SimpleNamespace(title=paper.title, questions=unkeyed)
        try:
            fallback = mark_with_ai(llm, fallback_paper, transcript)
            marks.extend(fallback.get("marks", []))
            feedback = fallback.get("feedback", "")
        except ValueError:
            feedback = ""
    else:
        feedback = _overall_feedback(llm, paper, marks)

    return {"marks": marks, "feedback": feedback}


def _overall_feedback(llm: LLMService, paper: QuestionPaper, marks: list[dict]) -> str:
    """One short note on what to work on, based on where marks were lost."""
    lost = [
        f"{m['number']} ({m['awarded_marks']:g}/{q.marks or 0:g}): {m.get('comment', '')}"
        for m in marks
        for q in paper.questions
        if str(q.number) == m["number"] and m["awarded_marks"] < (q.marks or 0)
    ]
    if not lost:
        return "Full marks - every marking point was covered."
    try:
        return llm.generate(
            "A student lost marks on these questions:\n" + "\n".join(lost[:8]) +
            "\n\nWrite two or three sentences telling them what to work on next. No preamble.",
            "You are an encouraging but honest teacher.",
            temperature=GRADING_TEMPERATURE,
        ).strip()
    except Exception:
        # Feedback is a nicety; losing it must not cost the student their marks.
        return "Review the questions where marks were lost."
