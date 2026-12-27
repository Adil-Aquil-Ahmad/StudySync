from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_student
from app.core.database import get_db
from app.core.security import hash_password, verify_password
from app.models.student import Student
from app.models.study_lock import DailyStudyGoal
from app.schemas.study_lock import (
    DailyQuizCreated,
    StudyGoalPublic,
    StudyGoalUpdate,
    StudyLockState,
    UnlockRequest,
    UnlockResult,
)
from app.services.study_credit_service import (
    DAILY_QUIZ_TYPE,
    DEFAULT_REQUIRED_MINUTES,
    new_topics_today,
    topics_studied_today,
    get_goal,
    record_override,
    refresh_today,
)

router = APIRouter(prefix="/study-lock", tags=["study-lock"])

# The end-of-day test is a short paper on today's new chapters: mostly hard written
# answers, and it cannot be handed in sooner than 30 minutes after it is set.
DAILY_QUIZ_SLOTS = ["medium"] * 4 + ["hard"] * 8


def _goal_public(goal: DailyStudyGoal) -> StudyGoalPublic:
    return StudyGoalPublic(
        required_minutes=goal.required_minutes,
        timezone=goal.timezone,
        enforced=bool(goal.enforced),
        has_unlock_code=bool(goal.unlock_code_hash),
        require_quiz=bool(goal.require_quiz),
        quiz_pass_percent=goal.quiz_pass_percent or 60,
    )


@router.get("/today", response_model=StudyLockState)
def get_today(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudyLockState:
    """The single source of truth for the desktop lock: how much has been earned
    today, and whether the machine should still be held."""
    return StudyLockState(**refresh_today(db, current.id))


@router.get("/goal", response_model=StudyGoalPublic)
def get_my_goal(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudyGoalPublic:
    goal = get_goal(db, current.id)
    if goal is None:
        return StudyGoalPublic(
            required_minutes=DEFAULT_REQUIRED_MINUTES, timezone="UTC", enforced=False, has_unlock_code=False
        )
    return _goal_public(goal)


@router.put("/goal", response_model=StudyGoalPublic)
def set_my_goal(
    payload: StudyGoalUpdate,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> StudyGoalPublic:
    """Set the daily requirement. Turning enforcement on without an unlock code is
    refused: without one, a bug or an unreachable backend has no escape hatch."""
    goal = get_goal(db, current.id)
    if goal is None:
        goal = DailyStudyGoal(student_id=current.id)
        db.add(goal)

    if goal.unlock_code_hash and not (
        payload.current_unlock_code and verify_password(payload.current_unlock_code, goal.unlock_code_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Enter the parent unlock code to change the study lock.",
        )

    if payload.unlock_code:
        goal.unlock_code_hash = hash_password(payload.unlock_code)

    if payload.enforced and not goal.unlock_code_hash:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Set a parent unlock code before turning the study lock on.",
        )

    goal.required_minutes = payload.required_minutes
    goal.timezone = payload.timezone
    goal.enforced = 1 if payload.enforced else 0
    goal.require_quiz = 1 if payload.require_quiz else 0
    goal.quiz_pass_percent = payload.quiz_pass_percent
    db.commit()
    db.refresh(goal)
    return _goal_public(goal)


@router.post("/unlock", response_model=UnlockResult)
def unlock(
    payload: UnlockRequest,
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> UnlockResult:
    """Parent override. Recorded so repeated bypasses are visible."""
    goal = get_goal(db, current.id)
    if goal is None or not goal.unlock_code_hash:
        return UnlockResult(unlocked=True, reason="No lock is configured for this account.")

    if not verify_password(payload.unlock_code, goal.unlock_code_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect unlock code.")

    count = record_override(db, current.id)
    return UnlockResult(unlocked=True, reason=f"Unlocked by parent code (override #{count} today).")


@router.post("/quiz", response_model=DailyQuizCreated, status_code=status.HTTP_201_CREATED)
def create_daily_quiz(
    current: Student = Depends(get_current_student),
    db: Session = Depends(get_db),
) -> DailyQuizCreated:
    """The end-of-day test. Passing it releases the lock.

    Set on the chapters first studied today, never on ones the student already knew,
    from their own material on those chapters. A paper of mostly written answers that
    cannot be handed in sooner than 30 minutes after it is set. A failed test can be
    retaken with a fresh one.
    """
    from app.models.question import Question
    from app.models.quiz import Quiz
    from app.models.subject import Subject
    from app.models.syllabus_topic import SyllabusTopic
    from app.services import rag_service
    from app.services.audience import describe_audience
    from app.services.llm_service import get_llm_service
    from app.services.quiz_generation_service import PAPER_TYPE_MIX, generate_quiz_questions

    state = refresh_today(db, current.id)
    if state["phase"] != "quiz":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The daily quiz opens once today's study minutes are done."
            if state["phase"] == "study"
            else "Today's study is already complete.",
        )

    # Today's new chapters. Only when no new chapter was required (every chapter already
    # started) does it fall back to whatever was studied today.
    topic_ids = new_topics_today(db, current.id)
    if not topic_ids and state.get("new_topic_required_seconds", 0) == 0:
        topic_ids = topics_studied_today(db, current.id)
    topics = [t for t in (db.get(SyllabusTopic, tid) for tid in topic_ids) if t is not None]
    topics = [t for t in topics if (s := db.get(Subject, t.subject_id)) is not None and s.student_id == current.id]
    if not topics:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No new chapter was studied today - study a chapter you have not done before, then take the test.",
        )

    budget = 8000 // len(topics)
    material = "\n\n".join(
        f"=== {t.title} ===\n{rag_service.material_for_topic(db, current.id, t, budget=budget)[:budget]}"
        for t in topics
    )
    subject = db.get(Subject, topics[0].subject_id)
    title = "Today's test: " + ", ".join(t.title for t in topics)
    try:
        generated = generate_quiz_questions(
            get_llm_service(),
            title,
            "An end-of-day test paper on the chapters the student studied for the first time today, "
            "covering each listed chapter.",
            DAILY_QUIZ_SLOTS,
            content=material,
            audience=describe_audience(db, current.id, subject),
            type_mix=PAPER_TYPE_MIX,
        )
    except Exception as exc:
        # The lock must never hang on a dead AI key: fall back to the question bank
        # and the chapters' own text, which can be marked without AI too.
        from app.services import question_bank_service

        materials = {t.id: rag_service.material_for_topic(db, current.id, t, budget=budget) for t in topics}
        try:
            generated = question_bank_service.backup_quiz(
                db, topics, len(DAILY_QUIZ_SLOTS), materials=materials, prefer_written=True
            )
        except ValueError as backup_error:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"The daily quiz could not be generated right now: {exc}. {backup_error}",
            ) from exc

    quiz = Quiz(subject_id=subject.id, type=DAILY_QUIZ_TYPE, title=title[:255])
    db.add(quiz)
    db.flush()
    for question in generated.questions:
        db.add(
            Question(
                quiz_id=quiz.id,
                topic_id=topics[0].id,
                text=question.text,
                type=question.type,
                options=question.options,
                correct_answer=question.correct_answer,
                tolerance=question.tolerance,
                difficulty=question.difficulty,
            )
        )
    db.commit()
    return DailyQuizCreated(quiz_id=quiz.id, topics=[t.title for t in topics])
