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
