from datetime import timedelta

from app.models.study_session import StudySession
from tests.conftest import signup


def test_start_session_creates_active_session(client, seeded_quiz):
    token = seeded_quiz["token"]
    response = client.post("/study-sessions", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "active"
    assert body["ended_at"] is None
    assert body["events"] == []


def test_log_video_event_adds_duration_and_appears_in_events(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    session_id = client.post("/study-sessions", headers=headers).json()["id"]

    response = client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={"type": "video", "title": "Intro to NLP", "reference_id": "abc123", "duration_seconds": 40},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["video_seconds"] == 40
    assert body["quiz_seconds"] == 0
    assert body["events"][0] == {
        "id": body["events"][0]["id"],
        "type": "video",
        "title": "Intro to NLP",
        "reference_id": "abc123",
        "score": None,
        "duration_seconds": 40,
        "topic_id": None,
        "topic_title": None,
        "subject_name": None,
        "paper_id": None,
        "paper_title": None,
        "paper_type": None,
        "has_answer_copy": None,
        "created_at": body["events"][0]["created_at"],
    }


def test_log_quiz_event_with_score_adds_to_quiz_seconds(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    session_id = client.post("/study-sessions", headers=headers).json()["id"]

    response = client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={"type": "quiz", "title": "Normalization Quiz", "score": 92.0, "duration_seconds": 120},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["quiz_seconds"] == 120
    assert body["video_seconds"] == 0
    assert body["events"][0]["score"] == 92.0


def test_end_session_computes_idle_seconds(client, db_session, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    session_id = client.post("/study-sessions", headers=headers).json()["id"]

    session = db_session.get(StudySession, session_id)
    session.started_at = session.started_at - timedelta(seconds=100)
    db_session.commit()

    client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={"type": "video", "title": "Intro to NLP", "duration_seconds": 40},
    )
    client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={"type": "quiz", "title": "NLP Quiz", "score": 90, "duration_seconds": 30},
    )

    response = client.post(f"/study-sessions/{session_id}/end", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ended"
    assert body["ended_at"] is not None
    assert body["video_seconds"] == 40
    assert body["quiz_seconds"] == 30
    # ~100s backdated total minus 70s of logged activity, small slack for real elapsed test time
    assert 29 <= body["idle_seconds"] <= 32


def test_cannot_log_event_to_ended_session(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    session_id = client.post("/study-sessions", headers=headers).json()["id"]
    client.post(f"/study-sessions/{session_id}/end", headers=headers)

    response = client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={"type": "video", "title": "x", "duration_seconds": 5},
    )
    assert response.status_code == 409


def test_events_and_end_require_ownership(client, seeded_quiz):
    owner_token = seeded_quiz["token"]
    session_id = client.post(
        "/study-sessions", headers={"Authorization": f"Bearer {owner_token}"}
    ).json()["id"]

    other_token = signup(client, email="other-session@example.com")
    other_headers = {"Authorization": f"Bearer {other_token}"}

    event_response = client.post(
        f"/study-sessions/{session_id}/events",
        headers=other_headers,
        json={"type": "video", "title": "x", "duration_seconds": 10},
    )
    assert event_response.status_code == 404

    end_response = client.post(f"/study-sessions/{session_id}/end", headers=other_headers)
    assert end_response.status_code == 404


def test_list_my_sessions_orders_newest_first_with_events(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    first_id = client.post("/study-sessions", headers=headers).json()["id"]
    client.post(f"/study-sessions/{first_id}/end", headers=headers)

    second_id = client.post("/study-sessions", headers=headers).json()["id"]
    client.post(
        f"/study-sessions/{second_id}/events",
        headers=headers,
        json={"type": "quiz", "title": "Q", "score": 75, "duration_seconds": 20},
    )

    response = client.get("/study-sessions/me", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert [s["id"] for s in body] == [second_id, first_id]
    assert body[0]["events"][0]["title"] == "Q"
    assert body[0]["events"][0]["score"] == 75


def test_starting_a_session_closes_any_still_open(client, db_session):
    """A crash or force-quit leaves a session active forever; the next start must
    tidy up, or 'time studied' totals drift upwards without limit."""
    from app.models.student import Student
    from app.models.study_session import StudySession
    from tests.conftest import signup

    token = signup(client, email="stale@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    student = db_session.query(Student).filter(Student.email == "stale@example.com").first()

    for _ in range(3):
        db_session.add(StudySession(student_id=student.id, status="active"))
    db_session.commit()

    response = client.post("/study-sessions", headers=headers)
    assert response.status_code == 201, response.text

    active = (
        db_session.query(StudySession)
        .filter(StudySession.student_id == student.id, StudySession.status == "active")
        .all()
    )
    assert len(active) == 1, "exactly one session may be open at a time"
    assert active[0].id == response.json()["id"]

    ended = (
        db_session.query(StudySession)
        .filter(StudySession.student_id == student.id, StudySession.status == "ended")
        .all()
    )
    assert len(ended) == 3
    assert all(s.ended_at is not None for s in ended), "closed sessions need an end time"


def test_another_students_open_session_is_left_alone(client, db_session):
    from app.models.student import Student
    from app.models.study_session import StudySession
    from tests.conftest import signup

    other_token = signup(client, email="other-open@example.com")
    client.post("/study-sessions", headers={"Authorization": f"Bearer {other_token}"})
    other = db_session.query(Student).filter(Student.email == "other-open@example.com").first()

    mine = signup(client, email="mine-open@example.com")
    client.post("/study-sessions", headers={"Authorization": f"Bearer {mine}"})

    still_open = (
        db_session.query(StudySession)
        .filter(StudySession.student_id == other.id, StudySession.status == "active")
        .count()
    )
    assert still_open == 1, "one student's start must not end another's session"


def test_event_reports_the_chapter_it_was_spent_on(client, db_session, seeded_quiz):
    """A parent needs to see which chapter the time went to, not just how long."""
    headers = {"Authorization": f"Bearer {seeded_quiz['token']}"}
    topic = seeded_quiz["topic"]
    session_id = client.post("/study-sessions", headers=headers).json()["id"]

    response = client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={
            "type": "pdf",
            "title": "Read chapter",
            "topic_id": topic.id,
            "duration_seconds": 300,
        },
    )
    assert response.status_code == 201, response.text
    event = response.json()["events"][0]
    assert event["topic_id"] == topic.id
    assert event["topic_title"] == topic.title
    assert event["subject_name"] == seeded_quiz["subject"].name
    assert response.json()["reading_seconds"] == 300


def test_event_without_a_chapter_still_works(client, seeded_quiz):
    """Not every activity belongs to a chapter; those must not break the list."""
    headers = {"Authorization": f"Bearer {seeded_quiz['token']}"}
    session_id = client.post("/study-sessions", headers=headers).json()["id"]
    response = client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={"type": "mentor", "title": "Asked a question", "duration_seconds": 120},
    )
    assert response.status_code == 201, response.text
    event = response.json()["events"][0]
    assert event["topic_id"] is None and event["topic_title"] is None
    assert response.json()["mentor_seconds"] == 120


def test_chapter_names_survive_the_session_list(client, seeded_quiz):
    """The /me list is what the UI renders, so the names must resolve there too."""
    headers = {"Authorization": f"Bearer {seeded_quiz['token']}"}
    topic = seeded_quiz["topic"]
    session_id = client.post("/study-sessions", headers=headers).json()["id"]
    client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={"type": "quiz", "title": "Topic quiz", "topic_id": topic.id, "duration_seconds": 600},
    )

    sessions = client.get("/study-sessions/me", headers=headers).json()
    current = next(s for s in sessions if s["id"] == session_id)
    assert current["events"][0]["topic_title"] == topic.title
    assert current["events"][0]["subject_name"] == seeded_quiz["subject"].name


def test_paper_event_reports_its_paper_and_answer_copy_state(client, db_session, seeded_quiz):
    """The breakdown must show which paper, what type, and whether answers exist."""
    from app.models.paper_submission import PaperSubmission
    from app.models.question_paper import QuestionPaper

    headers = {"Authorization": f"Bearer {seeded_quiz['token']}"}
    paper = QuestionPaper(subject_id=seeded_quiz["subject"].id, paper_type="half_yearly",
                          source="generated", title="Half Yearly Paper", total_marks=80)
    db_session.add(paper)
    db_session.commit()

    session_id = client.post("/study-sessions", headers=headers).json()["id"]
    response = client.post(
        f"/study-sessions/{session_id}/events",
        headers=headers,
        json={"type": "paper", "title": paper.title, "paper_id": paper.id, "duration_seconds": 1800},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["paper_seconds"] == 1800

    event = body["events"][0]
    assert event["paper_id"] == paper.id
    assert event["paper_title"] == "Half Yearly Paper"
    assert event["paper_type"] == "half_yearly"
    assert event["has_answer_copy"] is False, "no answers yet, so this time is not credited"

    db_session.add(PaperSubmission(paper_id=paper.id, student_id=seeded_quiz["student_id"]))
    db_session.commit()

    listed = client.get("/study-sessions/me", headers=headers).json()
    current = next(s for s in listed if s["id"] == session_id)
    assert current["events"][0]["has_answer_copy"] is True
