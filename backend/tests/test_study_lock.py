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


def _log(db_session, student_id, event_type, seconds, when=None, topic_id=None):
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
        session_id=session.id, type=event_type, title=f"{event_type} work", duration_seconds=seconds,
        topic_id=topic_id,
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
    # Minutes-only mode: a parent can switch the quiz off.
    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 30, "timezone": "UTC", "enforced": True, "unlock_code": "parent99",
                     "require_quiz": False})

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
               json={"required_minutes": 60, "timezone": "UTC", "enforced": False,
                     "current_unlock_code": "parent99"})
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


# ---------------- minutes, then a passed daily quiz ----------------

import json as _json

from app.models.attempt import QuizAttempt
from app.models.quiz import Quiz
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic


def _quiz_goal(client, token):
    headers = {"Authorization": f"Bearer {token}"}
    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 10, "timezone": "UTC", "enforced": True, "unlock_code": "parent99"})
    return headers


def _topic(db_session, student_id):
    subject = Subject(student_id=student_id, name="Science", code="SCI", kind="book", grade=6)
    db_session.add(subject)
    db_session.flush()
    topic = SyllabusTopic(subject_id=subject.id, title="Exploring Magnets", order=1,
                          content="A magnet has a north pole and a south pole.")
    db_session.add(topic)
    db_session.commit()
    return subject, topic


def _attempt(db_session, student_id, subject_id, score, quiz_type="daily_check"):
    quiz = Quiz(subject_id=subject_id, type=quiz_type, title="check")
    db_session.add(quiz)
    db_session.flush()
    db_session.add(QuizAttempt(student_id=student_id, quiz_id=quiz.id, score=score,
                               completed_at=datetime.now(timezone.utc)))
    db_session.commit()


def test_minutes_alone_move_the_day_to_the_quiz_but_keep_the_lock(client, db_session):
    token, student = _student(client, db_session, "quizphase@example.com")
    headers = _quiz_goal(client, token)
    assert client.get("/study-lock/today", headers=headers).json()["phase"] == "study"

    _log(db_session, student.id, "quiz", 10 * 60)
    state = client.get("/study-lock/today", headers=headers).json()
    assert state["phase"] == "quiz"
    assert state["should_lock"] is True
    assert state["quiz_required"] is True


def test_passing_the_daily_quiz_releases_the_lock(client, db_session):
    token, student = _student(client, db_session, "quizpass@example.com")
    headers = _quiz_goal(client, token)
    subject, topic_row = _topic(db_session, student.id)
    _log(db_session, student.id, "book", 10 * 60, topic_id=topic_row.id)

    _attempt(db_session, student.id, subject.id, 40.0)  # failed check
    assert client.get("/study-lock/today", headers=headers).json()["should_lock"] is True

    _attempt(db_session, student.id, subject.id, 80.0, quiz_type="topic_test")  # wrong kind of quiz
    assert client.get("/study-lock/today", headers=headers).json()["should_lock"] is True

    _attempt(db_session, student.id, subject.id, 60.0)  # exactly the pass mark
    state = client.get("/study-lock/today", headers=headers).json()
    assert state["phase"] == "done"
    assert state["quiz_passed"] is True
    assert state["should_lock"] is False


def test_daily_quiz_waits_for_the_minutes(client, db_session):
    token, _student_row = _student(client, db_session, "quizearly@example.com")
    headers = _quiz_goal(client, token)
    response = client.post("/study-lock/quiz", headers=headers)
    assert response.status_code == 409


def test_daily_quiz_is_built_from_what_was_studied_today(client, db_session, monkeypatch):
    token, student = _student(client, db_session, "quizbuild@example.com")
    headers = _quiz_goal(client, token)
    _subject, topic = _topic(db_session, student.id)
    _log(db_session, student.id, "book", 10 * 60, topic_id=topic.id)

    seen = {}

    class StubLLM:
        def generate(self, prompt, context, temperature=None):
            seen["prompt"], seen["context"] = prompt, context
            return _json.dumps({"questions": [
                {"text": f"Q{i}", "type": "mcq", "options": ["a", "b", "c", "d"], "correct_answer": "a",
                 "tolerance": None, "difficulty": d}
                for i, d in enumerate(["medium"] * 4 + ["hard"] * 8)
            ]})

    monkeypatch.setattr("app.services.llm_service.get_llm_service", lambda: StubLLM())
    response = client.post("/study-lock/quiz", headers=headers)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["topics"] == ["Exploring Magnets"]
    quiz = db_session.get(Quiz, body["quiz_id"])
    assert quiz.type == "daily_check"
    # The quiz page must be able to open it.
    assert client.get(f"/quizzes/{body['quiz_id']}", headers=headers).status_code == 200
    assert "north pole and a south pole" in seen["prompt"]
    assert "Class 6" in seen["context"]
    # A paper, not a quick check.
    assert "TEST PAPER" in seen["prompt"]


def test_daily_quiz_needs_a_chapter_studied_today(client, db_session):
    token, student = _student(client, db_session, "quiznotopic@example.com")
    headers = _quiz_goal(client, token)
    _log(db_session, student.id, "video", 10 * 60)  # no chapter linked
    assert client.post("/study-lock/quiz", headers=headers).status_code == 422


def test_changing_the_goal_needs_the_parent_code(client, db_session):
    token, _student_row = _student(client, db_session, "tamper@example.com")
    headers = _quiz_goal(client, token)  # sets code "parent99"
    off = {"required_minutes": 10, "timezone": "UTC", "enforced": False}
    assert client.put("/study-lock/goal", headers=headers, json=off).status_code == 403
    assert client.put("/study-lock/goal", headers=headers,
                      json={**off, "current_unlock_code": "wrong"}).status_code == 403
    ok = client.put("/study-lock/goal", headers=headers, json={**off, "current_unlock_code": "parent99"})
    assert ok.status_code == 200 and ok.json()["enforced"] is False


# ---------------- desktop installs ----------------

def _node_style_scrypt(pin: str) -> str:
    import hashlib
    import os

    salt = os.urandom(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt:{salt.hex()}:{digest.hex()}"


def test_desktop_signup_starts_with_the_parents_lock(client, db_session, monkeypatch):
    from app.core.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "studysync_desktop_pin_hash", _node_style_scrypt("4321"))
    monkeypatch.setattr(settings, "studysync_default_minutes", 45)
    monkeypatch.setattr(settings, "studysync_timezone", "Asia/Kolkata")

    token, _student_row = _student(client, db_session, "desktopkid@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    goal = client.get("/study-lock/goal", headers=headers).json()
    assert goal["enforced"] is True and goal["required_minutes"] == 45 and goal["timezone"] == "Asia/Kolkata"
    assert goal["require_quiz"] is True
    assert client.get("/study-lock/today", headers=headers).json()["should_lock"] is True

    # The wizard's PIN unlocks through the server too.
    assert client.post("/study-lock/unlock", headers=headers, json={"unlock_code": "0000"}).status_code == 401
    assert client.post("/study-lock/unlock", headers=headers, json={"unlock_code": "4321"}).json()["unlocked"] is True


def test_web_signup_has_no_lock(client, db_session):
    token, _student_row = _student(client, db_session, "webkid@example.com")
    goal = client.get("/study-lock/goal", headers={"Authorization": f"Bearer {token}"}).json()
    assert goal["enforced"] is False


# ---------------- new chapters, revision and daily ceilings ----------------

def _chapter(db_session, subject, title, order, grade=None):
    topic = SyllabusTopic(subject_id=subject.id, title=title, order=order, content=f"{title} text.")
    db_session.add(topic)
    db_session.commit()
    return topic


def _today(client, headers):
    return client.get("/study-lock/today", headers=headers).json()


def test_revising_a_chapter_from_an_earlier_day_counts_half(client, db_session):
    token, student = _student(client, db_session, "revise@example.com")
    headers = _quiz_goal(client, token)
    _subject, topic = _topic(db_session, student.id)
    _log(db_session, student.id, "book", 20 * 60, when=datetime.now(timezone.utc) - timedelta(days=1), topic_id=topic.id)
    _log(db_session, student.id, "book", 10 * 60, topic_id=topic.id)
    state = _today(client, headers)
    assert state["credited_seconds"] == 5 * 60
    assert state["revision_seconds"] == 5 * 60


def test_a_chat_kept_open_earns_at_most_fifteen_minutes_a_day(client, db_session):
    token, student = _student(client, db_session, "chatty@example.com")
    headers = _quiz_goal(client, token)
    for _ in range(240):  # two hours, reported every 30 seconds
        _log(db_session, student.id, "mentor", 30)
    state = _today(client, headers)
    assert state["credited_seconds"] == 15 * 60
    assert state["daily_caps"]["mentor"] == {"used": 15 * 60, "cap": 15 * 60}


def test_a_day_of_only_revision_does_not_finish_while_new_chapters_remain(client, db_session):
    token, student = _student(client, db_session, "norevise@example.com")
    headers = _quiz_goal(client, token)  # 10 minutes a day
    subject, old = _topic(db_session, student.id)
    new = _chapter(db_session, subject, "Light", 2)
    _log(db_session, student.id, "book", 5 * 60, when=datetime.now(timezone.utc) - timedelta(days=1), topic_id=old.id)
    _log(db_session, student.id, "book", 40 * 60, topic_id=old.id)  # 20 credited minutes of revision
    state = _today(client, headers)
    assert state["credited_seconds"] >= 10 * 60
    assert state["phase"] == "study"
    assert state["new_topic_required_seconds"] == 10 * 60

    _log(db_session, student.id, "book", 10 * 60, topic_id=new.id)
    state = _today(client, headers)
    assert state["new_topic_seconds"] == 10 * 60
    assert state["phase"] == "quiz"


def test_the_new_chapter_rule_is_waived_once_every_chapter_is_started(client, db_session):
    token, student = _student(client, db_session, "allstarted@example.com")
    headers = _quiz_goal(client, token)
    _subject, topic = _topic(db_session, student.id)
    _log(db_session, student.id, "book", 5 * 60, when=datetime.now(timezone.utc) - timedelta(days=1), topic_id=topic.id)
    _log(db_session, student.id, "book", 20 * 60, topic_id=topic.id)
    state = _today(client, headers)
    assert state["new_topic_required_seconds"] == 0
    assert state["phase"] == "quiz"


def test_books_from_an_earlier_class_count_as_revision(client, db_session):
    from app.models.enrollment import StudentEnrollment

    token, student = _student(client, db_session, "movedup@example.com")
    headers = _quiz_goal(client, token)
    db_session.query(StudentEnrollment).filter(StudentEnrollment.student_id == student.id).delete()
    db_session.add(StudentEnrollment(student_id=student.id, education_level="school", grade=7,
                                    academic_year="2027-28", active=True))
    db_session.commit()
    _subject, old_class_topic = _topic(db_session, student.id)  # a Class 6 book
    _log(db_session, student.id, "book", 10 * 60, topic_id=old_class_topic.id)
    assert _today(client, headers)["revision_seconds"] == 5 * 60


def _stub_test_llm(monkeypatch):
    class StubLLM:
        def generate(self, prompt, context, temperature=None):
            return _json.dumps({"questions": [
                {"text": f"Q{i}", "type": "mcq", "options": ["a", "b", "c", "d"], "correct_answer": "a",
                 "tolerance": None, "difficulty": "hard"} for i in range(12)
            ]})

    monkeypatch.setattr("app.services.llm_service.get_llm_service", lambda: StubLLM())


def test_the_daily_test_is_set_only_on_new_chapters(client, db_session, monkeypatch):
    token, student = _student(client, db_session, "testnew@example.com")
    headers = _quiz_goal(client, token)
    subject, old = _topic(db_session, student.id)
    new = _chapter(db_session, subject, "Light", 2)
    _log(db_session, student.id, "book", 5 * 60, when=datetime.now(timezone.utc) - timedelta(days=1), topic_id=old.id)
    _log(db_session, student.id, "book", 30 * 60, topic_id=old.id)
    _log(db_session, student.id, "book", 10 * 60, topic_id=new.id)
    _stub_test_llm(monkeypatch)
    response = client.post("/study-lock/quiz", headers=headers)
    assert response.status_code == 201, response.text
    assert response.json()["topics"] == ["Light"]


def test_the_daily_test_cannot_be_handed_in_before_thirty_minutes(client, db_session, monkeypatch):
    token, student = _student(client, db_session, "testtime@example.com")
    headers = _quiz_goal(client, token)
    _subject, topic = _topic(db_session, student.id)
    _log(db_session, student.id, "book", 10 * 60, topic_id=topic.id)
    _stub_test_llm(monkeypatch)
    quiz_id = client.post("/study-lock/quiz", headers=headers).json()["quiz_id"]
    body = client.get(f"/quizzes/{quiz_id}", headers=headers).json()
    assert body["submit_opens_at"] is not None

    early = client.post(f"/quizzes/{quiz_id}/attempts", headers=headers, json={"answers": []})
    assert early.status_code == 409
    assert "30 minutes" in early.json()["detail"]

    quiz = db_session.get(Quiz, quiz_id)
    quiz.created_at = datetime.now(timezone.utc) - timedelta(minutes=31)
    db_session.commit()
    late = client.post(f"/quizzes/{quiz_id}/attempts", headers=headers, json={"answers": []})
    assert late.status_code == 201


def test_a_test_with_answers_still_being_marked_does_not_unlock(client, db_session):
    from app.models.question import Question
    from app.models.response import QuestionResponse

    token, student = _student(client, db_session, "testmarking@example.com")
    headers = _quiz_goal(client, token)
    subject, topic = _topic(db_session, student.id)
    _log(db_session, student.id, "book", 10 * 60, topic_id=topic.id)
    _attempt(db_session, student.id, subject.id, 100.0)
    attempt = db_session.query(QuizAttempt).order_by(QuizAttempt.id.desc()).first()
    question = Question(quiz_id=attempt.quiz_id, topic_id=topic.id, text="Explain.", type="short_answer",
                        correct_answer="Because.", difficulty="hard")
    db_session.add(question)
    db_session.flush()
    db_session.add(QuestionResponse(attempt_id=attempt.id, question_id=question.id, student_answer="x",
                                    pending_review=True, awarded_fraction=None))
    db_session.commit()
    assert _today(client, headers)["quiz_passed"] is False
