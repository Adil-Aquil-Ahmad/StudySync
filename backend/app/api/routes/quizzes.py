from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_student
from app.core.database import get_db
from app.models.attempt import QuizAttempt
from app.models.question import Question
from app.models.quiz import Quiz
from app.models.response import QuestionResponse
from app.models.student import Student
from app.models.progress import StudentTopicProgress
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.schemas.quiz import (
    AttemptResult,
    AttemptSubmit,
    AttemptSummary,
    QuizListItem,
    QuizPublic,
    ResponseResult,
    TopicCompletionPrompt,
)
from app.schemas.quiz_generation import QuizGenerateRequest
from app.services.answer_grading_service import grade_pending_responses
from app.services.llm_service import get_llm_service
from app.core.config import get_settings
from app.services.difficulty_service import plan_for_topic
from app.services import question_bank_service, rag_service
from app.services.audience import describe_audience
from app.services.quiz_generation_service import generate_quiz_questions
from app.services.topic_progress_service import mark_topic_in_progress_if_new

COMPLETION_SCORE_THRESHOLD = 80.0

router = APIRouter(prefix="/quizzes", tags=["quizzes"])


@router.post("/generate", response_model=QuizPublic, status_code=status.HTTP_201_CREATED)
def generate_quiz(
    payload: QuizGenerateRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> Quiz:
    topic = db.get(SyllabusTopic, payload.topic_id)
    if topic is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")

    subject = db.get(Subject, topic.subject_id)
    if subject is None or subject.student_id != current.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Topic not found")

    # Read the student's latest graded performance on this topic and set the mix:
    # easier after a weak attempt, harder after a strong one (design doc §4.2.3).
    plan = plan_for_topic(db, current.id, topic.id, topic.title, get_settings().quiz_question_count)

    llm = get_llm_service()
    material = rag_service.material_for_topic(db, current.id, topic)
    reason = plan.reason
    try:
        generated = generate_quiz_questions(
            llm,
            topic.title,
            topic.description or "",
            plan.slots(),
            content=material,
            audience=describe_audience(db, current.id, subject),
        )
    except Exception as exc:
        # No working AI key: build it from the question bank instead of failing.
        try:
            generated = question_bank_service.backup_quiz(
                db, [topic], len(plan.slots()), materials={topic.id: material}
            )
        except ValueError as backup_error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Quiz generation is temporarily unavailable: {exc}. {backup_error}",
            ) from exc
        reason = question_bank_service.BACKUP_NOTE

    quiz = Quiz(
        subject_id=topic.subject_id,
        type="topic_test",
        title=f"{topic.title} Quiz",
        difficulty_band=plan.band,
        target_mix=plan.mix,
        difficulty_reason=reason,
    )
    db.add(quiz)
    db.flush()

    for question in generated.questions:
        db.add(
            Question(
                quiz_id=quiz.id,
                topic_id=topic.id,
                text=question.text,
                type=question.type,
                options=question.options,
                correct_answer=question.correct_answer,
                tolerance=question.tolerance,
                difficulty=question.difficulty,
            )
        )
    db.commit()

    return db.query(Quiz).options(selectinload(Quiz.questions)).filter(Quiz.id == quiz.id).first()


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
        AttemptSummary(
            id=attempt.id,
            quiz_id=attempt.quiz_id,
            quiz_title=title,
            score=attempt.score,
            completed_at=attempt.completed_at,
        )
        for attempt, title in rows
    ]


@router.get("/attempts/{attempt_id}", response_model=AttemptResult)
def get_attempt(
    attempt_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> AttemptResult:
    attempt = (
        db.query(QuizAttempt)
        .options(selectinload(QuizAttempt.responses))
        .filter(QuizAttempt.id == attempt_id, QuizAttempt.student_id == current.id)
        .first()
    )
    if attempt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attempt not found")

    questions_by_id = {q.id: q for q in db.query(Question).filter(Question.quiz_id == attempt.quiz_id).all()}

    results: list[ResponseResult] = []
    eligible_for_completion: list[TopicCompletionPrompt] = []
    topic_ids_seen: set[int] = set()

    for response in attempt.responses:
        question = questions_by_id.get(response.question_id)
        results.append(
            ResponseResult(
                question_id=response.question_id,
                question_text=question.text if question else "",
                student_answer=response.student_answer,
                is_correct=response.is_correct,
                correct_answer=None if response.pending_review else (question.correct_answer if question else None),
                awarded_fraction=response.awarded_fraction,
                pending_review=response.pending_review,
            )
        )

        if (
            question is not None
            and question.topic_id is not None
            and question.topic_id not in topic_ids_seen
            and attempt.score is not None
            and attempt.score > COMPLETION_SCORE_THRESHOLD
        ):
            topic_ids_seen.add(question.topic_id)
            progress = (
                db.query(StudentTopicProgress)
                .filter(
                    StudentTopicProgress.student_id == current.id,
                    StudentTopicProgress.topic_id == question.topic_id,
                )
                .first()
            )
            if progress is None or progress.status != "completed":
                topic = db.get(SyllabusTopic, question.topic_id)
                if topic is not None:
                    eligible_for_completion.append(TopicCompletionPrompt(topic_id=topic.id, title=topic.title))

    return AttemptResult(
        attempt_id=attempt.id,
        score=attempt.score or 0.0,
        max_score=100,
        results=results,
        eligible_for_completion=eligible_for_completion,
    )


@router.get("", response_model=list[QuizListItem])
def list_quizzes(
    subject_id: int | None = None,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> list[Quiz]:
    query = db.query(Quiz).join(Subject, Subject.id == Quiz.subject_id).filter(Subject.student_id == current.id)
    if subject_id is not None:
        query = query.filter(Quiz.subject_id == subject_id)
    return query.all()


@router.get("/{quiz_id}", response_model=QuizPublic)
def get_quiz(
    quiz_id: int,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> Quiz:
    quiz = (
        db.query(Quiz)
        .join(Subject, Subject.id == Quiz.subject_id)
        .options(selectinload(Quiz.questions))
        .filter(Quiz.id == quiz_id, Subject.student_id == current.id)
        .first()
    )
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
    background_tasks: BackgroundTasks,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> AttemptResult:
    quiz = (
        db.query(Quiz)
        .join(Subject, Subject.id == Quiz.subject_id)
        .options(selectinload(Quiz.questions))
        .filter(Quiz.id == quiz_id, Subject.student_id == current.id)
        .first()
    )
    if quiz is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz not found")

    # The end-of-day test is a paper: handing it in after two minutes means it was not
    # attempted, so the server refuses it until the minimum time has passed.
    opens_at = quiz.submit_opens_at
    if opens_at is not None and datetime.now(timezone.utc) < opens_at:
        left = int((opens_at - datetime.now(timezone.utc)).total_seconds() // 60) + 1
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This test needs at least 30 minutes. You can hand it in in {left} minute{'s' if left != 1 else ''}.",
        )

    answers_by_question_id = {a.question_id: a for a in payload.answers}
    attempt = QuizAttempt(student_id=current.id, quiz_id=quiz_id)
    db.add(attempt)
    db.flush()

    results: list[ResponseResult] = []
    graded_correct = 0
    graded_total = 0
    has_pending = False

    # Iterate every question in the quiz - not just the ones the student submitted an
    # answer for - so a skipped question is scored as incorrect instead of being left
    # out of both the numerator and denominator (which previously let one correct
    # answer out of ten score 100%).
    for question in quiz.questions:
        submitted = answers_by_question_id.get(question.id)
        student_answer = submitted.answer if submitted is not None else ""
        time_taken_seconds = submitted.time_taken_seconds if submitted is not None else None

        if not student_answer.strip():
            is_correct, pending_review = False, False
        else:
            is_correct, pending_review = _score_answer(question, student_answer)
        awarded_fraction = None if pending_review else (1.0 if is_correct else 0.0)
        db.add(
            QuestionResponse(
                attempt_id=attempt.id,
                question_id=question.id,
                student_answer=student_answer,
                is_correct=is_correct,
                pending_review=pending_review,
                awarded_fraction=awarded_fraction,
                time_taken_seconds=time_taken_seconds,
            )
        )

        if pending_review:
            has_pending = True
        else:
            graded_total += 1
            if is_correct:
                graded_correct += 1

        results.append(
            ResponseResult(
                question_id=question.id,
                question_text=question.text,
                student_answer=student_answer,
                is_correct=is_correct,
                correct_answer=None if pending_review else question.correct_answer,
                awarded_fraction=awarded_fraction,
                pending_review=pending_review,
            )
        )

    attempt.score = round((graded_correct / graded_total * 100), 1) if graded_total else 0.0
    attempt.completed_at = datetime.now(timezone.utc)

    topic_ids = {q.topic_id for q in quiz.questions if q.topic_id is not None}
    eligible_for_completion: list[TopicCompletionPrompt] = []
    for topic_id in topic_ids:
        progress = (
            db.query(StudentTopicProgress)
            .filter(StudentTopicProgress.student_id == current.id, StudentTopicProgress.topic_id == topic_id)
            .first()
        )
        if progress is not None and progress.status == "completed":
            continue

        mark_topic_in_progress_if_new(db, current.id, topic_id)

        if attempt.score > COMPLETION_SCORE_THRESHOLD:
            topic = db.get(SyllabusTopic, topic_id)
            if topic is not None:
                eligible_for_completion.append(TopicCompletionPrompt(topic_id=topic.id, title=topic.title))

    db.commit()

    if has_pending:
        background_tasks.add_task(grade_pending_responses, attempt.id)

    return AttemptResult(
        attempt_id=attempt.id,
        score=attempt.score,
        max_score=100,
        results=results,
        eligible_for_completion=eligible_for_completion,
    )
