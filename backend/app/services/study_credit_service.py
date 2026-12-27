"""Credited study time and the daily lock state.

Only deliberate study earns credit: a quiz, a video actually watched, pages read,
mentor work. Idle time earns nothing. The desktop lock reads one endpoint backed by
this service, so what unlocks the machine is decided here and nowhere else.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.models.study_lock import DailyStudyGoal, DailyStudyProgress
from app.models.study_session import StudySession, StudySessionEvent

DEFAULT_REQUIRED_MINUTES = 60
DEFAULT_QUIZ_PASS_PERCENT = 60
# Quiz.type of the end-of-day check that releases the lock.
DAILY_QUIZ_TYPE = "daily_check"
DEFAULT_TIMEZONE = "UTC"

# Per-event ceilings. A child can leave a 6-minute video open for an hour; crediting
# wall-clock time would make the lock trivial to game, so one event can never be worth
# more than a sensible maximum.
MAX_CREDIT_PER_EVENT_SECONDS = {
    "video": 30 * 60,
    "quiz": 45 * 60,
    "pdf": 30 * 60,
    "book": 30 * 60,
    "mentor": 15 * 60,
    # A full paper legitimately runs to three hours.
    "paper": 180 * 60,
}

# Sitting on a question paper proves nothing on its own - the work has to be shown.
# Paper time therefore earns credit only once an answer copy has been uploaded, and
# then earns the full time spent on it.
REQUIRES_ANSWER_COPY = {"paper"}
DEFAULT_MAX_CREDIT_SECONDS = 30 * 60

# Ceilings per day. Time is reported every 30 seconds while a page is in use, so the
# per-event ceilings above cannot stop a chat window being kept open all afternoon;
# these can. Reading, quizzes and papers are the real work and have no daily ceiling.
DAILY_CAP_SECONDS = {
    "mentor": 15 * 60,
    "video": 30 * 60,
    "pdf": 60 * 60,
}

# A chapter studied on an earlier day (or from an earlier class) is revision: it still
# counts, but at half the time, so the day's minutes cannot be met by redoing what the
# student already knows.
REVISION_SHARE = 0.5

# Every day must include a new chapter: at least this much credited time on a chapter
# never studied before. Waived once every chapter of the current class has been started.
NEW_TOPIC_MIN_SECONDS = 15 * 60

# The end-of-day test is a short paper, not a quick check: it cannot be handed in
# sooner than this after it is set.
DAILY_TEST_MIN_SECONDS = 30 * 60

CREDITED_EVENT_TYPES = set(MAX_CREDIT_PER_EVENT_SECONDS)


def resolve_timezone(name: str | None) -> ZoneInfo:
    """Fall back to UTC rather than failing: a bad timezone string must never be able
    to keep a child locked out."""
    try:
        return ZoneInfo(name or DEFAULT_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(DEFAULT_TIMEZONE)


def local_today(tz: ZoneInfo, now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(tz).date()


def local_day_bounds(day: date, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """UTC window covering one local calendar day, so a day boundary is the student's
    midnight rather than UTC midnight."""
    start_local = datetime(day.year, day.month, day.day, tzinfo=tz)
    return start_local.astimezone(timezone.utc), (start_local + timedelta(days=1)).astimezone(timezone.utc)


def credit_for_event(event_type: str, duration_seconds: int) -> int:
    """Seconds an event is worth, capped by type. Unknown types earn nothing."""
    if event_type not in CREDITED_EVENT_TYPES or duration_seconds <= 0:
        return 0
    return min(duration_seconds, MAX_CREDIT_PER_EVENT_SECONDS[event_type])


def get_goal(db: Session, student_id: int) -> DailyStudyGoal | None:
    return db.query(DailyStudyGoal).filter(DailyStudyGoal.student_id == student_id).first()


@dataclass
class DayCredit:
    """How today's credited time breaks down."""

    total: int = 0
    new_topic_seconds: int = 0
    revision_seconds: int = 0
    new_topic_ids: list[int] = field(default_factory=list)
    by_type: dict[str, int] = field(default_factory=dict)


def _aware(value: datetime | None) -> datetime | None:
    """SQLite hands back naive datetimes; they are stored in UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def known_topic_ids(db: Session, student_id: int, before: datetime) -> set[int]:
    """Chapters that count as revision today: studied on an earlier day, completed
    earlier, or from a book of an earlier class."""
    from app.models.progress import StudentTopicProgress
    from app.models.subject import Subject
    from app.models.syllabus_topic import SyllabusTopic
    from app.services import enrollment_service

    known = {
        row[0]
        for row in db.query(StudySessionEvent.topic_id)
        .join(StudySession, StudySession.id == StudySessionEvent.session_id)
        .filter(
            StudySession.student_id == student_id,
            StudySessionEvent.topic_id.isnot(None),
            StudySessionEvent.created_at < before,
        )
        .distinct()
        .all()
    }
    for topic_id, completed_at, updated_at in (
        db.query(StudentTopicProgress.topic_id, StudentTopicProgress.completed_at, StudentTopicProgress.updated_at)
        .filter(StudentTopicProgress.student_id == student_id, StudentTopicProgress.status == "completed")
        .all()
    ):
        when = _aware(completed_at or updated_at)
        if when is None or when < before:
            known.add(topic_id)

    enrollment = enrollment_service.active(db, student_id)
    grade = enrollment.grade if enrollment is not None else None
    if grade is not None:
        known |= {
            row[0]
            for row in db.query(SyllabusTopic.id)
            .join(Subject, Subject.id == SyllabusTopic.subject_id)
            .filter(Subject.student_id == student_id, Subject.grade.isnot(None), Subject.grade != grade)
            .all()
        }
    return known


def new_topics_left(db: Session, student_id: int, known: set[int]) -> bool:
    """Whether any chapter is still unstudied, so a new one can be asked for."""
    from app.models.subject import Subject
    from app.models.syllabus_topic import SyllabusTopic

    ids = [
        row[0]
        for row in db.query(SyllabusTopic.id)
        .join(Subject, Subject.id == SyllabusTopic.subject_id)
        .filter(Subject.student_id == student_id)
        .all()
    ]
    return any(topic_id not in known for topic_id in ids)


def _quiz_topics(db: Session, quiz_ids: set[int]) -> dict[int, int]:
    """The chapter each quiz is about, so quiz time is new study or revision too."""
    from app.models.question import Question

    if not quiz_ids:
        return {}
    out: dict[int, int] = {}
    for quiz_id, topic_id in (
        db.query(Question.quiz_id, Question.topic_id)
        .filter(Question.quiz_id.in_(quiz_ids), Question.topic_id.isnot(None))
        .all()
    ):
        out.setdefault(quiz_id, topic_id)
    return out


def credit_for_day(db: Session, student_id: int, day: date, tz: ZoneInfo) -> DayCredit:
    """Credited time within the local day: capped per event and per day, revision at
    half time, and the time on new chapters counted separately."""
    from app.models.paper_submission import PaperSubmission

    start_utc, end_utc = local_day_bounds(day, tz)
    rows = (
        db.query(
            StudySessionEvent.type,
            StudySessionEvent.duration_seconds,
            StudySessionEvent.paper_id,
            StudySessionEvent.topic_id,
            StudySessionEvent.reference_id,
        )
        .join(StudySession, StudySession.id == StudySessionEvent.session_id)
        .filter(
            StudySession.student_id == student_id,
            StudySessionEvent.created_at >= start_utc,
            StudySessionEvent.created_at < end_utc,
        )
        .order_by(StudySessionEvent.created_at, StudySessionEvent.id)
        .all()
    )

    # Which papers have an answer copy, fetched once rather than per event.
    paper_ids = {row[2] for row in rows if row[2] is not None}
    answered: set[int] = set()
    if paper_ids:
        answered = {
            row[0]
            for row in db.query(PaperSubmission.paper_id)
            .filter(PaperSubmission.paper_id.in_(paper_ids))
            .distinct()
            .all()
        }
    quiz_ids = {int(ref) for t, _d, _p, _tid, ref in rows if t == "quiz" and ref and str(ref).isdigit()}
    quiz_topic = _quiz_topics(db, quiz_ids)
    known = known_topic_ids(db, student_id, start_utc)

    credit = DayCredit()
    used: dict[str, int] = defaultdict(int)
    new_ids: dict[int, int] = defaultdict(int)
    for event_type, duration, paper_id, topic_id, reference_id in rows:
        if event_type in REQUIRES_ANSWER_COPY and (paper_id is None or paper_id not in answered):
            continue  # recorded, but earns nothing until the work is shown
        seconds = credit_for_event(event_type, duration)
        if topic_id is None and event_type == "quiz" and reference_id and str(reference_id).isdigit():
            topic_id = quiz_topic.get(int(reference_id))
        revision = topic_id is not None and topic_id in known
        if revision:
            seconds = int(seconds * REVISION_SHARE)
        cap = DAILY_CAP_SECONDS.get(event_type)
        if cap is not None:
            seconds = max(0, min(seconds, cap - used[event_type]))
        used[event_type] += seconds
        credit.total += seconds
        if revision:
            credit.revision_seconds += seconds
        elif topic_id is not None:
            credit.new_topic_seconds += seconds
            new_ids[topic_id] += seconds
    credit.by_type = dict(used)
    credit.new_topic_ids = [tid for tid, _s in sorted(new_ids.items(), key=lambda item: -item[1])]
    return credit


def credited_seconds_for_day(db: Session, student_id: int, day: date, tz: ZoneInfo) -> int:
    """Total credited seconds within the local day."""
    return credit_for_day(db, student_id, day, tz).total


def get_or_create_progress(db: Session, student_id: int, day: date) -> DailyStudyProgress:
    progress = (
        db.query(DailyStudyProgress)
        .filter(DailyStudyProgress.student_id == student_id, DailyStudyProgress.local_date == day)
        .first()
    )
    if progress is None:
        progress = DailyStudyProgress(student_id=student_id, local_date=day, credited_seconds=0)
        db.add(progress)
        db.flush()
    return progress


def daily_quiz_passed(db: Session, student_id: int, day: date, tz: ZoneInfo, pass_percent: int) -> bool:
    """Whether a daily test was passed within the local day.

    An attempt counts only once every written answer is marked: the first score leaves
    unmarked answers out, so five right choices with ten written answers still being
    marked would otherwise read as 100%."""
    from app.models.attempt import QuizAttempt
    from app.models.quiz import Quiz
    from app.models.response import QuestionResponse

    start_utc, end_utc = local_day_bounds(day, tz)
    attempts = (
        db.query(QuizAttempt.id)
        .join(Quiz, Quiz.id == QuizAttempt.quiz_id)
        .filter(
            QuizAttempt.student_id == student_id,
            Quiz.type == DAILY_QUIZ_TYPE,
            QuizAttempt.completed_at.isnot(None),
            QuizAttempt.completed_at >= start_utc,
            QuizAttempt.completed_at < end_utc,
            QuizAttempt.score >= pass_percent,
        )
        .all()
    )
    for (attempt_id,) in attempts:
        unmarked = (
            db.query(QuestionResponse.id)
            .filter(QuestionResponse.attempt_id == attempt_id, QuestionResponse.awarded_fraction.is_(None))
            .first()
        )
        if unmarked is None:
            return True
    return False


def refresh_today(db: Session, student_id: int, now: datetime | None = None) -> dict:
    """Recompute today's credit and return the lock state the desktop app acts on.

    The day moves through phases: "study" until the minutes are earned, then "quiz"
    until a daily check on what was studied is passed, then "done".
    """
    goal = get_goal(db, student_id)
    tz = resolve_timezone(goal.timezone if goal else DEFAULT_TIMEZONE)
    day = local_today(tz, now)

    required_minutes = goal.required_minutes if goal else DEFAULT_REQUIRED_MINUTES
    required_seconds = max(0, required_minutes * 60)
    enforced = bool(goal.enforced) if goal else False
    require_quiz = bool(goal.require_quiz) if goal is not None and goal.require_quiz is not None else False
    pass_percent = (goal.quiz_pass_percent if goal and goal.quiz_pass_percent else DEFAULT_QUIZ_PASS_PERCENT)

    credit = credit_for_day(db, student_id, day, tz)
    credited = credit.total
    progress = get_or_create_progress(db, student_id, day)
    progress.credited_seconds = credited
    # A new chapter is required every day, unless every chapter has been started.
    new_required = min(NEW_TOPIC_MIN_SECONDS, required_seconds)
    if credit.new_topic_seconds < new_required:
        start_utc, _end = local_day_bounds(day, tz)
        if not new_topics_left(db, student_id, known_topic_ids(db, student_id, start_utc)):
            new_required = 0
    minutes_done = credited >= required_seconds and credit.new_topic_seconds >= new_required

    quiz_passed = progress.quiz_passed_at is not None
    if require_quiz and minutes_done and not quiz_passed:
        if daily_quiz_passed(db, student_id, day, tz, pass_percent):
            progress.quiz_passed_at = datetime.now(timezone.utc)
            quiz_passed = True

    completed = minutes_done and (quiz_passed or not require_quiz)
    if completed and progress.completed_at is None:
        progress.completed_at = datetime.now(timezone.utc)
    db.commit()

    phase = "done" if completed else ("quiz" if minutes_done else "study")
    return {
        "local_date": day,
        "enforced": enforced,
        "required_seconds": required_seconds,
        "credited_seconds": credited,
        "remaining_seconds": max(0, required_seconds - credited),
        "new_topic_seconds": credit.new_topic_seconds,
        "new_topic_required_seconds": new_required,
        "revision_seconds": credit.revision_seconds,
        "daily_caps": {kind: {"used": credit.by_type.get(kind, 0), "cap": cap} for kind, cap in DAILY_CAP_SECONDS.items()},
        "test_min_seconds": DAILY_TEST_MIN_SECONDS,
        "completed": completed,
        "completed_at": progress.completed_at,
        "override_count": progress.override_count,
        "phase": phase,
        "quiz_required": require_quiz,
        "quiz_passed": quiz_passed,
        "quiz_pass_percent": pass_percent,
        # A day with no goal set, or enforcement off, must never hold the machine.
        "should_lock": enforced and not completed,
    }


def new_topics_today(db: Session, student_id: int, now: datetime | None = None, limit: int = 3) -> list[int]:
    """Chapters first studied today, most time first: what the daily test is set on."""
    goal = get_goal(db, student_id)
    tz = resolve_timezone(goal.timezone if goal else DEFAULT_TIMEZONE)
    return credit_for_day(db, student_id, local_today(tz, now), tz).new_topic_ids[:limit]


def topics_studied_today(db: Session, student_id: int, now: datetime | None = None, limit: int = 3) -> list[int]:
    """Topic ids the student spent the most credited time on today, most first."""
    from sqlalchemy import func as sa_func

    goal = get_goal(db, student_id)
    tz = resolve_timezone(goal.timezone if goal else DEFAULT_TIMEZONE)
    start_utc, end_utc = local_day_bounds(local_today(tz, now), tz)
    rows = (
        db.query(StudySessionEvent.topic_id, sa_func.sum(StudySessionEvent.duration_seconds).label("secs"))
        .join(StudySession, StudySession.id == StudySessionEvent.session_id)
        .filter(
            StudySession.student_id == student_id,
            StudySessionEvent.topic_id.isnot(None),
            StudySessionEvent.created_at >= start_utc,
            StudySessionEvent.created_at < end_utc,
        )
        .group_by(StudySessionEvent.topic_id)
        .order_by(sa_func.sum(StudySessionEvent.duration_seconds).desc())
        .limit(limit)
        .all()
    )
    return [topic_id for topic_id, _secs in rows]


def record_override(db: Session, student_id: int, now: datetime | None = None) -> int:
    """Note that the lock was bypassed, so a parent can see it happened."""
    goal = get_goal(db, student_id)
    tz = resolve_timezone(goal.timezone if goal else DEFAULT_TIMEZONE)
    progress = get_or_create_progress(db, student_id, local_today(tz, now))
    progress.override_count += 1
    db.commit()
    return progress.override_count
