from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.attempt import QuizAttempt
from app.models.question import Question
from app.models.quiz import Quiz
from app.models.response import QuestionResponse
from app.models.student import Student
from app.schemas.quiz import AttemptResult, AttemptSubmit, AttemptSummary, QuizListItem, QuizPublic, ResponseResult

router = APIRouter(prefix="/quizzes", tags=["quizzes"])


@router.get("/attempts/me", response_model=list[AttemptSummary])
def list_my_attempts(
    current: Student = Depends(get_current_student), db: Session = Depends(get_db)
) -> list[AttemptSummary]:
    rows = (
        db.query(QuizAttempt, Quiz.title)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .filter(QuizAttempt.student_id == current.id, QuizAttempt.completed_at.isnot(None))
        .order_by(QuizAttempt.completed_at.desc())
        .limit(10)
        .all()
    )
    return [
        AttemptSummary(id=attempt.id, quiz_title=title, score=attempt.score, completed_at=attempt.completed_at)
        for attempt, title in rows
    ]


@router.get("", response_model=list[QuizListItem])
def list_quizzes(subject_id: int | None = None, db: Session = Depends(get_db)) -> list[Quiz]:
    query = db.query(Quiz)
    if subject_id is not None:
        query = query.filter(Quiz.subject_id == subject_id)
    return query.all()


@router.get("/{quiz_id}", response_model=QuizPublic)
def get_quiz(quiz_id: int, db: Session = Depends(get_db)) -> Quiz:
    quiz = db.query(Quiz).options(selectinload(Quiz.questions)).filter(Quiz.id == quiz_id).first()
    if quiz is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz not found")
    return quiz


def _score_answer(question: Question, submitted: str) -> tuple[bool | None, bool]:
    """Returns (is_correct, pending_review). MCQ is exact match, numerical is
    tolerance-based, short_answer is deferred to manual/LLM review in Phase 2."""
    if question.type == "mcq":
        return submitted.strip() == question.correct_answer.strip(), False
    if question.type == "numerical":
        try:
            tolerance = question.tolerance or 0.0
            return abs(float(submitted) - float(question.correct_answer)) <= tolerance, False
        except ValueError:
            return False, False
    return None, True


@router.post("/{quiz_id}/attempts", response_model=AttemptResult, status_code=status.HTTP_201_CREATED)
def submit_attempt(
    quiz_id: int,
    payload: AttemptSubmit,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> AttemptResult:
    quiz = db.query(Quiz).options(selectinload(Quiz.questions)).filter(Quiz.id == quiz_id).first()
    if quiz is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz not found")

    questions_by_id = {q.id: q for q in quiz.questions}
    attempt = QuizAttempt(student_id=current.id, quiz_id=quiz_id)
    db.add(attempt)
    db.flush()

    results: list[ResponseResult] = []
    graded_correct = 0
    graded_total = 0

    for answer in payload.answers:
        question = questions_by_id.get(answer.question_id)
        if question is None:
            continue

        is_correct, pending_review = _score_answer(question, answer.answer)
        db.add(
            QuestionResponse(
                attempt_id=attempt.id,
                question_id=question.id,
                student_answer=answer.answer,
                is_correct=is_correct,
                pending_review=pending_review,
                time_taken_seconds=answer.time_taken_seconds,
            )
        )

        if not pending_review:
            graded_total += 1
            if is_correct:
                graded_correct += 1

        results.append(
            ResponseResult(
                question_id=question.id,
                is_correct=is_correct,
                correct_answer=None if pending_review else question.correct_answer,
            )
        )

    attempt.score = round((graded_correct / graded_total * 100), 1) if graded_total else 0.0
    attempt.completed_at = datetime.now(timezone.utc)

    db.commit()

    return AttemptResult(attempt_id=attempt.id, score=attempt.score, max_score=100, results=results)
