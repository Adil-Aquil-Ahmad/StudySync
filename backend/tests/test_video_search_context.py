"""A bare chapter title is meaningless to YouTube; the search must carry its context."""
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.services.youtube_service import build_search_query


class StubLLM:
    def generate(self, prompt, context, **kwargs):
        return '{"relevant": true, "matched_subject": "Ganita Prakash", "reasoning": "matches"}'


def _school_student(client, db_session, email, grade=6):
    from app.models.student import Student
    token = client.post("/auth/signup", json={
        "name": "Kid", "email": email, "password": "password123",
        "education_level": "school", "grade": grade, "academic_year": "2026-27",
    }).json()["access_token"]
    student = db_session.query(Student).filter(Student.email == email).first()
    book = Subject(student_id=student.id, kind="book", grade=grade, name="Ganita Prakash", code="MATH")
    db_session.add(book)
    db_session.flush()
    topic = SyllabusTopic(subject_id=book.id, title="Bela's Building of Fun", order=10, module="10")
    db_session.add(topic)
    db_session.commit()
    return token, topic


# ---------- query construction ----------

def test_chapter_title_gains_subject_and_class():
    q = build_search_query("Bela's Building of Fun", subject_name="Ganita Prakash",
                           education_level="school", grade=6)
    assert q == "Bela's Building of Fun Ganita Prakash Class 6"


def test_university_student_gets_their_course_not_a_class():
    q = build_search_query("Normalization", subject_name="DBMS",
                           education_level="university", course="B.Tech CSE")
    assert q == "Normalization DBMS B.Tech CSE"
    assert "Class" not in q


def test_context_already_typed_is_not_repeated():
    q = build_search_query("Class 6 Maths fractions", subject_name="Maths",
                           education_level="school", grade=6)
    assert q.lower().count("class 6") == 1
    assert q.lower().count("maths") == 1


def test_query_without_context_is_unchanged():
    assert build_search_query("fractions") == "fractions"


# ---------- the route ----------

def test_search_sends_enriched_query_to_youtube(client, db_session, monkeypatch):
    token, topic = _school_student(client, db_session, "vid1@example.com")
    sent = {}

    def fake_search(query, max_results=12):
        sent["query"] = query
        return [{"video_id": "abc12345678", "title": "T", "channel_title": "C", "thumbnail_url": ""}]

    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: StubLLM())
    monkeypatch.setattr("app.api.routes.youtube.search_videos", fake_search)

    response = client.post("/youtube/search", headers={"Authorization": f"Bearer {token}"},
                           json={"query": "Bela's Building of Fun", "topic_id": topic.id})
    assert response.status_code == 200, response.text

    # YouTube sees the enriched query...
    assert "Ganita Prakash" in sent["query"]
    assert "Class 6" in sent["query"]
    # ...and the response reports it without changing what the student typed.
    assert response.json()["search_query"] == sent["query"]


def test_enrichment_uses_the_topics_real_subject_not_the_gate_guess(client, db_session, monkeypatch):
    token, topic = _school_student(client, db_session, "vid2@example.com")
    sent = {}

    class WrongGuessLLM:
        def generate(self, prompt, context, **kwargs):
            return '{"relevant": true, "matched_subject": "Science", "reasoning": "x"}'

    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: WrongGuessLLM())
    monkeypatch.setattr("app.api.routes.youtube.search_videos",
                        lambda q, max_results=12: sent.update(query=q) or [])

    client.post("/youtube/search", headers={"Authorization": f"Bearer {token}"},
                json={"query": "Bela's Building of Fun", "topic_id": topic.id})
    assert "Ganita Prakash" in sent["query"], "the topic's own subject must win"
    assert "Science" not in sent["query"]


def test_search_without_a_topic_still_adds_the_class(client, db_session, monkeypatch):
    token, _topic = _school_student(client, db_session, "vid3@example.com")
    sent = {}
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: StubLLM())
    monkeypatch.setattr("app.api.routes.youtube.search_videos",
                        lambda q, max_results=12: sent.update(query=q) or [])

    client.post("/youtube/search", headers={"Authorization": f"Bearer {token}"},
                json={"query": "fractions", "topic_id": None})
    assert "Class 6" in sent["query"]


def test_another_students_topic_cannot_steer_your_search(client, db_session, monkeypatch):
    _owner_token, other_topic = _school_student(client, db_session, "vid4@example.com")
    token, _ = _school_student(client, db_session, "vid5@example.com", grade=8)
    sent = {}
    monkeypatch.setattr("app.api.routes.youtube.get_llm_service", lambda: StubLLM())
    monkeypatch.setattr("app.api.routes.youtube.search_videos",
                        lambda q, max_results=12: sent.update(query=q) or [])

    client.post("/youtube/search", headers={"Authorization": f"Bearer {token}"},
                json={"query": "fractions", "topic_id": other_topic.id})
    assert "Class 8" in sent["query"], "must use the caller's own enrolment"
