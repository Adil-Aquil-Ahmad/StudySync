import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401 registers all models on Base.metadata
from app.core.database import Base, get_db
from app.main import app as fastapi_app
from app.models.quiz import Quiz
from app.models.question import Question
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic


@pytest.fixture()
def engine():
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    yield test_engine
    Base.metadata.drop_all(test_engine)


@pytest.fixture(autouse=True)
def _background_jobs_use_the_test_database(engine, monkeypatch):
    """Background jobs (grading, indexing, embeddings) open their own session through
    SessionLocal instead of the request's. Left alone they reach the real Postgres
    database: on a machine without it the tests fail, and on one with it they write
    to the developer's data."""
    import app.core.database as database
    import app.services.answer_grading_service as grading

    test_sessions = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(database, "SessionLocal", test_sessions)
    monkeypatch.setattr(grading, "SessionLocal", test_sessions)

    # No test may reach a real AI service. Background grading gets a model that refuses
    # every call, so short answers stay pending; tests about grading install their own.
    class _OfflineModel:
        def __getattr__(self, name):
            def refuse(*_args, **_kwargs):
                raise RuntimeError("tests run offline")
            return refuse

    monkeypatch.setattr(grading, "get_llm_service", lambda: _OfflineModel())


@pytest.fixture()
def db_session(engine):
    testing_session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = testing_session_local()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    fastapi_app.dependency_overrides[get_db] = override_get_db
    with TestClient(fastapi_app) as test_client:
        yield test_client
    fastapi_app.dependency_overrides.clear()


@pytest.fixture()
def seeded_quiz(client, db_session):
    """A subject (owned by a signed-up student) with one topic and one quiz per
    question type (mcq, numerical, short_answer)."""
    from app.models.student import Student

    token = signup(client)
    owner = db_session.query(Student).filter(Student.email == "student@example.com").first()

    subject = Subject(
        student_id=owner.id, course="B.Tech CSE", semester=4, name="Database Management Systems", code="DBMS"
    )
    db_session.add(subject)
    db_session.flush()

    topic = SyllabusTopic(subject_id=subject.id, title="Normalization", order=1, description="1NF-3NF")
    db_session.add(topic)
    db_session.flush()

    quiz = Quiz(subject_id=subject.id, type="topic_test", title="DBMS Topic Test")
    db_session.add(quiz)
    db_session.flush()

    mcq = Question(
        quiz_id=quiz.id, topic_id=topic.id, text="2NF or 3NF?", type="mcq",
        options=["2NF", "3NF"], correct_answer="2NF", difficulty="medium",
    )
    numerical = Question(
        quiz_id=quiz.id, topic_id=topic.id, text="How many ACID properties?", type="numerical",
        options=None, correct_answer="4", tolerance=0, difficulty="easy",
    )
    short_answer = Question(
        quiz_id=quiz.id, topic_id=topic.id, text="Explain 3NF.", type="short_answer",
        options=None, correct_answer="", difficulty="hard",
    )
    db_session.add_all([mcq, numerical, short_answer])
    db_session.commit()

    return {
        "token": token,
        "student_id": owner.id,
        "subject": subject,
        "topic": topic,
        "quiz": quiz,
        "mcq": mcq,
        "numerical": numerical,
        "short_answer": short_answer,
    }


def signup(client, email="student@example.com", course="B.Tech CSE", year=2, semester=4):
    response = client.post(
        "/auth/signup",
        json={
            "name": "Test Student",
            "email": email,
            "password": "password123",
            "course": course,
            "year": year,
            "semester": semester,
            "academic_year": "2026-27",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["access_token"]
