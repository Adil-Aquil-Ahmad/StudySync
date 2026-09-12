from tests.conftest import signup


def test_create_goal_rejects_when_no_topics_provided(client, seeded_quiz):
    token = seeded_quiz["token"]
    response = client.post(
        "/goals",
        headers={"Authorization": f"Bearer {token}"},
        json={"description": "Finish revision", "target_date": "2026-09-20", "topic_ids": []},
    )
    assert response.status_code == 422


def test_create_goal_with_owned_topics(client, seeded_quiz):
    token = seeded_quiz["token"]
    topic = seeded_quiz["topic"]
    response = client.post(
        "/goals",
        headers={"Authorization": f"Bearer {token}"},
        json={"description": "Master normalization", "target_date": "2026-09-20", "topic_ids": [topic.id]},
    )
    assert response.status_code == 201
    body = response.json()
    assert len(body["topics"]) == 1
    assert body["topics"][0] == {"id": topic.id, "title": topic.title}


def test_create_goal_rejects_topic_not_owned_by_student(client, seeded_quiz):
    other_token = signup(client, email="other@example.com")
    topic = seeded_quiz["topic"]  # owned by seeded_quiz's own student, not "other"

    response = client.post(
        "/goals",
        headers={"Authorization": f"Bearer {other_token}"},
        json={"description": "Sneaky goal", "target_date": "2026-09-20", "topic_ids": [topic.id]},
    )
    assert response.status_code == 404


def test_list_my_goals_includes_topics(client, seeded_quiz):
    token = seeded_quiz["token"]
    topic = seeded_quiz["topic"]
    headers = {"Authorization": f"Bearer {token}"}
    client.post(
        "/goals",
        headers=headers,
        json={"description": "Master normalization", "target_date": "2026-09-20", "topic_ids": [topic.id]},
    )

    response = client.get("/goals/me", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["topics"][0]["title"] == topic.title


def test_goal_auto_completes_when_all_linked_topics_completed(client, db_session, seeded_quiz):
    from app.models.syllabus_topic import SyllabusTopic

    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    subject = seeded_quiz["subject"]
    topic_a = seeded_quiz["topic"]
    topic_b = SyllabusTopic(subject_id=subject.id, title="1NF", order=2, description="First normal form")
    db_session.add(topic_b)
    db_session.commit()

    goal_id = client.post(
        "/goals",
        headers=headers,
        json={
            "description": "Finish normalization",
            "target_date": "2026-09-20",
            "topic_ids": [topic_a.id, topic_b.id],
        },
    ).json()["id"]

    client.patch(f"/syllabus/topics/{topic_a.id}/progress", json={"status": "completed"}, headers=headers)
    still_active = client.get("/goals/me", headers=headers).json()
    assert next(g for g in still_active if g["id"] == goal_id)["status"] == "active"

    client.patch(f"/syllabus/topics/{topic_b.id}/progress", json={"status": "completed"}, headers=headers)
    now_completed = client.get("/goals/me", headers=headers).json()
    assert next(g for g in now_completed if g["id"] == goal_id)["status"] == "completed"


def test_goal_created_already_completed_when_topics_are_already_done(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    topic = seeded_quiz["topic"]

    client.patch(f"/syllabus/topics/{topic.id}/progress", json={"status": "completed"}, headers=headers)

    response = client.post(
        "/goals",
        headers=headers,
        json={"description": "Already done", "target_date": "2026-09-20", "topic_ids": [topic.id]},
    )
    assert response.json()["status"] == "completed"


def test_goal_reverts_to_active_if_a_topic_is_uncompleted_again(client, seeded_quiz):
    token = seeded_quiz["token"]
    headers = {"Authorization": f"Bearer {token}"}
    topic = seeded_quiz["topic"]

    goal_id = client.post(
        "/goals",
        headers=headers,
        json={"description": "Master normalization", "target_date": "2026-09-20", "topic_ids": [topic.id]},
    ).json()["id"]

    client.patch(f"/syllabus/topics/{topic.id}/progress", json={"status": "completed"}, headers=headers)
    completed = client.get("/goals/me", headers=headers).json()
    assert next(g for g in completed if g["id"] == goal_id)["status"] == "completed"

    client.patch(f"/syllabus/topics/{topic.id}/progress", json={"status": "in_progress"}, headers=headers)
    reverted = client.get("/goals/me", headers=headers).json()
    assert next(g for g in reverted if g["id"] == goal_id)["status"] == "active"
