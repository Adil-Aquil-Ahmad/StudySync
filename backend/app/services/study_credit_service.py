"""Credited study time and the daily lock state.

Only deliberate study earns credit: a quiz, a video actually watched, pages read,
mentor work. Idle time earns nothing. The desktop lock reads one endpoint backed by
this service, so what unlocks the machine is decided here and nowhere else.
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy.orm import Session

from app.models.study_lock import DailyStudyGoal, DailyStudyProgress
from app.models.study_session import StudySession, StudySessionEvent

DEFAULT_REQUIRED_MINUTES = 60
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


def credited_seconds_for_day(db: Session, student_id: int, day: date, tz: ZoneInfo) -> int:
    """Sum capped credit from this student's events within the local day."""
    from app.models.paper_submission import PaperSubmission

    start_utc, end_utc = local_day_bounds(day, tz)
    rows = (
        db.query(
            StudySessionEvent.type,
            StudySessionEvent.duration_seconds,
            StudySessionEvent.paper_id,
        )
        .join(StudySession, StudySession.id == StudySessionEvent.session_id)
        .filter(
            StudySession.student_id == student_id,
            StudySessionEvent.created_at >= start_utc,
            StudySessionEvent.created_at < end_utc,
        )
        .all()
    )

    # Which papers have an answer copy, fetched once rather than per event.
    paper_ids = {paper_id for _t, _d, paper_id in rows if paper_id is not None}
    answered: set[int] = set()
    if paper_ids:
        answered = {
            row[0]
            for row in db.query(PaperSubmission.paper_id)
            .filter(PaperSubmission.paper_id.in_(paper_ids))
            .distinct()
            .all()
        }

    total = 0
    for event_type, duration, paper_id in rows:
        if event_type in REQUIRES_ANSWER_COPY and (paper_id is None or paper_id not in answered):
            continue  # recorded, but earns nothing until the work is shown
        total += credit_for_event(event_type, duration)
    return total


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


def refresh_today(db: Session, student_id: int, now: datetime | None = None) -> dict:
    """Recompute today's credit and return the lock state the desktop app acts on."""
    goal = get_goal(db, student_id)
    tz = resolve_timezone(goal.timezone if goal else DEFAULT_TIMEZONE)
    day = local_today(tz, now)

    required_minutes = goal.required_minutes if goal else DEFAULT_REQUIRED_MINUTES
    required_seconds = max(0, required_minutes * 60)
    enforced = bool(goal.enforced) if goal else False

    credited = credited_seconds_for_day(db, student_id, day, tz)
    progress = get_or_create_progress(db, student_id, day)
    progress.credited_seconds = credited

    completed = credited >= required_seconds
    if completed and progress.completed_at is None:
        progress.completed_at = datetime.now(timezone.utc)
    db.commit()

    return {
        "local_date": day,
        "enforced": enforced,
        "required_seconds": required_seconds,
        "credited_seconds": credited,
        "remaining_seconds": max(0, required_seconds - credited),
        "completed": completed,
        "completed_at": progress.completed_at,
        "override_count": progress.override_count,
        # A day with no goal set, or enforcement off, must never hold the machine.
        "should_lock": enforced and not completed,
    }


def record_override(db: Session, student_id: int, now: datetime | None = None) -> int:
    """Note that the lock was bypassed, so a parent can see it happened."""
    goal = get_goal(db, student_id)
    tz = resolve_timezone(goal.timezone if goal else DEFAULT_TIMEZONE)
    progress = get_or_create_progress(db, student_id, local_today(tz, now))
    progress.override_count += 1
    db.commit()
    return progress.override_count
