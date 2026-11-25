"""The daily study lock. This logic decides whether a child's machine stays held,
so the failure modes that matter most are the ones that lock someone out wrongly."""
from datetime import datetime, timedelta, timezone

import pytest

from app.models.student import Student
from app.models.study_session import StudySession, StudySessionEvent
from app.services.study_credit_service import (
    credit_for_event,
    local_day_bounds,
    local_today,
    refresh_today,
    resolve_timezone,
)
from tests.conftest import signup


def _student(client, db_session, email="lock@example.com"):
    token = signup(client, email=email)
    student = db_session.query(Student).filter(Student.email == email).first()
    return token, student


def _log(db_session, student_id, event_type, seconds, when=None):
    session = (
        db_session.query(StudySession)
        .filter(StudySession.student_id == student_id, StudySession.status == "active")
        .first()
    )
    if session is None:
        session = StudySession(student_id=student_id, status="active")
        db_session.add(session)
        db_session.flush()
    event = StudySessionEvent(
        session_id=session.id, type=event_type, title=f"{event_type} work", duration_seconds=seconds
    )
    if when is not None:
        event.created_at = when
    db_session.add(event)
    db_session.commit()


# ---------------- what earns credit ----------------

@pytest.mark.parametrize("event_type", ["video", "quiz", "pdf", "book", "mentor"])
def test_study_activities_earn_credit(event_type):
    assert credit_for_event(event_type, 300) == 300


def test_unknown_activity_earns_nothing():
    assert credit_for_event("idle", 3600) == 0
    assert credit_for_event("browsing", 3600) == 0


def test_a_single_event_cannot_be_worth_an_unbounded_amount():
    """Leaving a video open all day must not clear the day's requirement."""
    assert credit_for_event("video", 8 * 3600) == 30 * 60
    assert credit_for_event("mentor", 8 * 3600) == 15 * 60


def test_negative_or_zero_duration_earns_nothing():
    assert credit_for_event("quiz", 0) == 0
    assert credit_for_event("quiz", -600) == 0


# ---------------- the day boundary ----------------

def test_the_day_is_the_students_local_day_not_utc():
    tz = resolve_timezone("Asia/Kolkata")
    # 20:00 UTC is already the next day in Kolkata (+5:30)
    evening_utc = datetime(2026, 11, 1, 20, 0, tzinfo=timezone.utc)
    assert local_today(tz, evening_utc).isoformat() == "2026-11-02"


def test_a_bad_timezone_falls_back_to_utc_instead_of_failing():
    """A malformed timezone must never be able to hold the machine."""
    assert resolve_timezone("Not/AZone").key == "UTC"
    assert resolve_timezone(None).key == "UTC"


def test_day_bounds_cover_exactly_24_hours():
    tz = resolve_timezone("Asia/Kolkata")
    start, end = local_day_bounds(local_today(tz), tz)
    assert end - start == timedelta(days=1)


# ---------------- progress and completion ----------------

def test_credit_accumulates_across_activities(client, db_session):
    _unused_token, student = _student(client, db_session, "acc@example.com")
    _log(db_session, student.id, "quiz", 600)
    _log(db_session, student.id, "pdf", 900)
    _log(db_session, student.id, "video", 300)

    state = refresh_today(db_session, student.id)
    assert state["credited_seconds"] == 1800


def test_lock_releases_once_the_requirement_is_met(client, db_session):
    token, student = _student(client, db_session, "done@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 30, "timezone": "UTC", "enforced": True, "unlock_code": "parent99"})

    before = client.get("/study-lock/today", headers=headers).json()
    assert before["should_lock"] is True and before["completed"] is False

    _log(db_session, student.id, "quiz", 30 * 60)

    after = client.get("/study-lock/today", headers=headers).json()
    assert after["completed"] is True
    assert after["should_lock"] is False
    assert after["remaining_seconds"] == 0
    assert after["completed_at"] is not None


def test_yesterdays_work_does_not_count_towards_today(client, db_session):
    _unused_token, student = _student(client, db_session, "yday@example.com")
    yesterday = datetime.now(timezone.utc) - timedelta(days=1, hours=2)
    _log(db_session, student.id, "quiz", 3600, when=yesterday)

    state = refresh_today(db_session, student.id)
    assert state["credited_seconds"] == 0, "the lock must re-arm on a new day"


def test_a_completed_day_keeps_its_completion_timestamp(client, db_session):
    _unused_token, student = _student(client, db_session, "stamp@example.com")
    _log(db_session, student.id, "quiz", 3600)
    first = refresh_today(db_session, student.id)
    second = refresh_today(db_session, student.id)
    assert first["completed_at"] == second["completed_at"]


# ---------------- fail-open safety ----------------

def test_no_goal_configured_means_no_lock(client, db_session):
    token, student = _student(client, db_session, "nogoal@example.com")
    state = client.get("/study-lock/today", headers={"Authorization": f"Bearer {token}"}).json()
    assert state["enforced"] is False
    assert state["should_lock"] is False, "a student with no goal must never be held"


def test_enforcement_cannot_be_enabled_without_an_unlock_code(client, db_session):
    token, _unused = _student(client, db_session, "nocode@example.com")
    response = client.put("/study-lock/goal", headers={"Authorization": f"Bearer {token}"},
                          json={"required_minutes": 60, "timezone": "UTC", "enforced": True})
    assert response.status_code == 422
    assert "unlock code" in response.json()["detail"].lower()


def test_turning_enforcement_off_releases_the_lock(client, db_session):
    token, _unused = _student(client, db_session, "off@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 60, "timezone": "UTC", "enforced": True, "unlock_code": "parent99"})
    assert client.get("/study-lock/today", headers=headers).json()["should_lock"] is True

    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 60, "timezone": "UTC", "enforced": False})
    assert client.get("/study-lock/today", headers=headers).json()["should_lock"] is False


# ---------------- parent override ----------------

def test_correct_parent_code_unlocks_and_is_recorded(client, db_session):
    token, _unused = _student(client, db_session, "ovr@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 60, "timezone": "UTC", "enforced": True, "unlock_code": "parent99"})

    response = client.post("/study-lock/unlock", headers=headers, json={"unlock_code": "parent99"})
    assert response.status_code == 200 and response.json()["unlocked"] is True
    assert client.get("/study-lock/today", headers=headers).json()["override_count"] == 1


def test_wrong_parent_code_is_rejected(client, db_session):
    token, _unused = _student(client, db_session, "bad@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 60, "timezone": "UTC", "enforced": True, "unlock_code": "parent99"})

    assert client.post("/study-lock/unlock", headers=headers, json={"unlock_code": "guess"}).status_code == 401
    assert client.get("/study-lock/today", headers=headers).json()["override_count"] == 0


def test_the_unlock_code_is_never_stored_or_returned_in_the_clear(client, db_session):
    token, student = _student(client, db_session, "secret@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 60, "timezone": "UTC", "enforced": True, "unlock_code": "parent99"})

    from app.models.study_lock import DailyStudyGoal
    goal = db_session.query(DailyStudyGoal).filter(DailyStudyGoal.student_id == student.id).first()
    assert goal.unlock_code_hash and "parent99" not in goal.unlock_code_hash
    assert "parent99" not in client.get("/study-lock/goal", headers=headers).text


def test_one_students_work_never_unlocks_anothers_machine(client, db_session):
    token_a, student_a = _student(client, db_session, "a@example.com")
    _unused_token_b, student_b = _student(client, db_session, "b@example.com")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    client.put("/study-lock/goal", headers=headers_a,
               json={"required_minutes": 30, "timezone": "UTC", "enforced": True, "unlock_code": "parent99"})

    _log(db_session, student_b.id, "quiz", 3600)

    state = client.get("/study-lock/today", headers=headers_a).json()
    assert state["credited_seconds"] == 0
    assert state["should_lock"] is True


# ---------------- question paper time ----------------


def _paper_with_event(client, db_session, email, seconds, submitted):
    """A student who spent `seconds` on a paper, with or without an answer copy."""
    from app.models.paper_submission import PaperSubmission
    from app.models.question_paper import QuestionPaper
    from app.models.student import Student
    from app.models.subject import Subject

    signup(client, email=email)
    student = db_session.query(Student).filter(Student.email == email).first()
    subject = Subject(student_id=student.id, course="B.Tech CSE", semester=4, name="Maths", code="MATH")
    db_session.add(subject)
    db_session.flush()
    paper = QuestionPaper(subject_id=subject.id, paper_type="midterm", source="generated",
                          title="Maths Mid Term", total_marks=30)
    db_session.add(paper)
    db_session.flush()
    if submitted:
        db_session.add(PaperSubmission(paper_id=paper.id, student_id=student.id))
    db_session.commit()

    session = StudySession(student_id=student.id, status="active")
    db_session.add(session)
    db_session.flush()
    db_session.add(StudySessionEvent(
        session_id=session.id, type="paper", title=paper.title,
        paper_id=paper.id, duration_seconds=seconds,
    ))
    db_session.commit()
    return student, paper


def test_paper_time_earns_nothing_without_an_answer_copy(client, db_session):
    student, _paper = _paper_with_event(client, db_session, "nocopy@example.com", 3600, submitted=False)
    state = refresh_today(db_session, student.id)
    assert state["credited_seconds"] == 0, "sitting on a paper proves nothing on its own"


def test_paper_time_counts_in_full_once_answers_are_submitted(client, db_session):
    student, _paper = _paper_with_event(client, db_session, "withcopy@example.com", 3600, submitted=True)
    state = refresh_today(db_session, student.id)
    assert state["credited_seconds"] == 3600, "the full time on the paper should count"


def test_submitting_later_retroactively_credits_the_time(client, db_session):
    """The answer copy usually arrives after the paper is solved."""
    from app.models.paper_submission import PaperSubmission

    student, paper = _paper_with_event(client, db_session, "later@example.com", 1800, submitted=False)
    assert refresh_today(db_session, student.id)["credited_seconds"] == 0

    db_session.add(PaperSubmission(paper_id=paper.id, student_id=student.id))
    db_session.commit()

    assert refresh_today(db_session, student.id)["credited_seconds"] == 1800


def test_other_activities_are_unaffected_by_the_answer_copy_rule(client, db_session):
    from app.models.student import Student

    signup(client, email="mixed@example.com")
    student = db_session.query(Student).filter(Student.email == "mixed@example.com").first()
    session = StudySession(student_id=student.id, status="active")
    db_session.add(session)
    db_session.flush()
    db_session.add(StudySessionEvent(session_id=session.id, type="quiz", title="Quiz", duration_seconds=600))
    db_session.add(StudySessionEvent(session_id=session.id, type="paper", title="Paper", duration_seconds=600))
    db_session.commit()

    # the quiz counts, the unanswered paper does not
    assert refresh_today(db_session, student.id)["credited_seconds"] == 600


def test_a_very_long_paper_is_still_capped(client, db_session):
    student, _paper = _paper_with_event(client, db_session, "long@example.com", 10 * 3600, submitted=True)
    assert refresh_today(db_session, student.id)["credited_seconds"] == 180 * 60
