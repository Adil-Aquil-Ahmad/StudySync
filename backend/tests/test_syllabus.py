from tests.conftest import signup


def test_topic_progress_upsert_and_completion_percent(client, seeded_quiz):
    token = signup(client)
    headers = {"Authorization": f"Bearer {token}"}
    topic_id = seeded_quiz["topic"].id

    response = client.get("/syllabus/me", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["overall_completion_percent"] == 0.0
    assert body["subjects"][0]["topics"][0]["status"] == "not_started"

    response = client.patch(
        f"/syllabus/topics/{topic_id}/progress", json={"status": "completed"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json()["status"] == "completed"

    response = client.get("/syllabus/me", headers=headers)
    assert response.json()["overall_completion_percent"] == 100.0

    # upsert: same student/topic updates the existing row rather than creating a duplicate
    response = client.patch(
        f"/syllabus/topics/{topic_id}/progress", json={"status": "in_progress"}, headers=headers
    )
    assert response.status_code == 200
    response = client.get("/syllabus/me", headers=headers)
    assert response.json()["overall_completion_percent"] == 0.0
    assert response.json()["subjects"][0]["topics"][0]["status"] == "in_progress"


def test_progress_update_unknown_topic_returns_404(client, seeded_quiz):
    token = signup(client)
    response = client.patch(
        "/syllabus/topics/99999/progress",
        json={"status": "completed"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 404
