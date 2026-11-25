"""The mentor must be able to answer from a specific chapter's real text."""
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.services.chapter_retrieval_service import build_chapter_context, find_relevant_chapters


def _seed_book(db_session, student_id):
    book = Subject(student_id=student_id, kind="book", grade=6, name="Ganita Prakash", code="MATH")
    db_session.add(book)
    db_session.flush()
    chapters = [
        ("3", "Number Play", "Figure it Out: 1. Colour the supercells. 2. Fill the table with 4-digit numbers."),
        ("6", "Perimeter and Area", "Exercise 6.1: Find the perimeter of a rectangle of length 12 cm."),
        ("9", "Symmetry", "Exercise 9.1: Draw the lines of symmetry for a square."),
    ]
    for number, title, content in chapters:
        db_session.add(SyllabusTopic(
            subject_id=book.id, title=title, order=int(number),
            module=number, content=content,
        ))
    db_session.commit()
    return book


def test_explicit_chapter_number_wins(client, db_session):
    from app.models.student import Student
    client.post("/auth/signup", json={
        "name": "Kid", "email": "ret@example.com", "password": "password123",
        "education_level": "school", "grade": 6, "academic_year": "2026-27"})
    student = db_session.query(Student).filter(Student.email == "ret@example.com").first()
    _seed_book(db_session, student.id)

    found = find_relevant_chapters(db_session, student.id, "help me solve maths chapter 6 exercise")
    assert found, "an explicit chapter reference must match"
    assert found[0].module == "6"
    assert "perimeter of a rectangle" in found[0].content


def test_chapter_matched_by_title_without_a_number(client, db_session):
    from app.models.student import Student
    client.post("/auth/signup", json={
        "name": "Kid", "email": "ret2@example.com", "password": "password123",
        "education_level": "school", "grade": 6, "academic_year": "2026-27"})
    student = db_session.query(Student).filter(Student.email == "ret2@example.com").first()
    _seed_book(db_session, student.id)

    found = find_relevant_chapters(db_session, student.id, "explain symmetry to me")
    assert found and found[0].title == "Symmetry"


def test_unrelated_question_matches_nothing(client, db_session):
    from app.models.student import Student
    client.post("/auth/signup", json={
        "name": "Kid", "email": "ret3@example.com", "password": "password123",
        "education_level": "school", "grade": 6, "academic_year": "2026-27"})
    student = db_session.query(Student).filter(Student.email == "ret3@example.com").first()
    _seed_book(db_session, student.id)

    assert find_relevant_chapters(db_session, student.id, "what should I eat for lunch") == []


def test_chapter_text_reaches_the_mentor_prompt(client, db_session, monkeypatch):
    from app.models.student import Student
    token = client.post("/auth/signup", json={
        "name": "Kid", "email": "ret4@example.com", "password": "password123",
        "education_level": "school", "grade": 6, "academic_year": "2026-27"}).json()["access_token"]
    student = db_session.query(Student).filter(Student.email == "ret4@example.com").first()
    _seed_book(db_session, student.id)

    captured = {}

    class StubLLM:
        def chat(self, messages, context):
            captured["context"] = context
            return "Here is how to solve it."

    monkeypatch.setattr("app.api.routes.mentor.get_llm_service", lambda: StubLLM())
    response = client.post("/mentor/messages", headers={"Authorization": f"Bearer {token}"},
                           json={"content": "help me solve maths chapter 6 exercise"})
    assert response.status_code == 201, response.text
    # The mentor must have been given the chapter's actual exercise text.
    assert "perimeter of a rectangle" in captured["context"]
    assert "RETRIEVED PASSAGES" in captured["context"]


def test_long_chapter_is_truncated_not_dumped_whole(db_session):
    topic = SyllabusTopic(subject_id=1, title="Huge", order=1, module="1", content="x" * 50_000)
    topic.subject = None
    context = build_chapter_context([topic])
    assert "truncated" in context
    assert len(context) < 20_000
