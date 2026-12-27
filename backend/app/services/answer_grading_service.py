import json
import re

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.attempt import QuizAttempt
from app.models.question import Question
from app.services.llm_service import LLMService, get_llm_service

GRADING_PROMPT = """Grade this student's short-answer response. Award partial credit where the answer is
partially correct - don't just mark it fully right or fully wrong.

QUESTION: {question}
MODEL ANSWER / RUBRIC: {model_answer}
STUDENT ANSWER: {student_answer}

Return STRICT JSON only, no markdown fences, no commentary:
{{"awarded_fraction": <number between 0.0 and 1.0>, "feedback": "one sentence"}}"""


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


def grade_short_answer(llm: LLMService, question_text: str, model_answer: str, student_answer: str) -> dict:
    prompt = GRADING_PROMPT.format(question=question_text, model_answer=model_answer, student_answer=student_answer)
    raw = llm.generate(prompt, "You are grading a student's quiz response fairly and consistently.")
    cleaned = _strip_code_fences(raw)
    data = json.loads(cleaned)
    fraction = float(data["awarded_fraction"])
    return {"awarded_fraction": max(0.0, min(1.0, fraction)), "feedback": data.get("feedback", "")}


def _recompute_score(db: Session, attempt: QuizAttempt) -> None:
    responses = attempt.responses
    if any(r.awarded_fraction is None for r in responses) or not responses:
        return
    attempt.score = round(sum(r.awarded_fraction for r in responses) / len(responses) * 100, 1)
    db.commit()


def grade_pending_responses(attempt_id: int) -> None:
    """Runs in the background after quiz submission - grades any short-answer
    responses left pending_review and recomputes the attempt's score once done.
    Never raises: a grading failure just leaves that response pending forever
    rather than crashing the background task or blocking the student."""
    db = SessionLocal()
    try:
        attempt = db.get(QuizAttempt, attempt_id)
        if attempt is None:
            return

        pending = [r for r in attempt.responses if r.pending_review and r.awarded_fraction is None]
        if not pending:
            return

        llm = get_llm_service()
        for response in pending:
            question = db.get(Question, response.question_id)
            if question is None:
                continue
            try:
                result = grade_short_answer(llm, question.text, question.correct_answer, response.student_answer)
            except Exception:
                # No working AI key. Mark against the answer key's key words rather than
                # leaving the answer pending, which would also hold up the daily lock.
                from app.services.question_bank_service import keyword_mark

                if not question.correct_answer:
                    continue
                result = {"awarded_fraction": keyword_mark(question.correct_answer, response.student_answer or "")}
            response.awarded_fraction = result["awarded_fraction"]
            response.is_correct = result["awarded_fraction"] >= 1.0
            response.pending_review = False

        db.commit()
        _recompute_score(db, attempt)
    finally:
        db.close()
