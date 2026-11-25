import json

import pymupdf
import pytest

from app.models.student import Student
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from tests.conftest import signup


def school_signup(client, email="kid@example.com", grade=8):
    response = client.post(
        "/auth/signup",
        json={
            "name": "School Student",
            "email": email,
            "password": "password123",
            "education_level": "school",
            "grade": grade,
            "academic_year": "2026-27",
        },
    )
    return response


class StubLLM:
    """Returns a canned payload for whichever call the route makes."""

    def __init__(self, document_response="", generate_response=""):
        self._document_response = document_response
        self._generate_response = generate_response
        self.document_prompts = []
        self.generate_prompts = []

    def extract_document(self, prompt, file_bytes, mime_type):
        self.document_prompts.append(prompt)
        return self._document_response

    def generate(self, prompt, context, **kwargs):
        self.generate_prompts.append(prompt)
        return self._generate_response


# --------------------------- school enrolment ---------------------------


def test_school_signup_records_grade_and_leaves_university_fields_empty(client, db_session):
    response = school_signup(client, grade=8)
    assert response.status_code == 201, response.text

    student = db_session.query(Student).filter(Student.email == "kid@example.com").first()
    enrollment = student.enrollments[0]
    assert enrollment.education_level == "school"
    assert enrollment.grade == 8
    assert enrollment.course is None
    assert enrollment.semester is None
    assert enrollment.label == "Class 8"


def test_school_signup_requires_a_grade(client):
    response = client.post(
        "/auth/signup",
        json={
            "name": "No Grade",
            "email": "nograde@example.com",
            "password": "password123",
            "education_level": "school",
            "academic_year": "2026-27",
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize("grade", [5, 13])
def test_school_signup_rejects_grades_outside_6_to_12(client, grade):
    assert school_signup(client, email=f"g{grade}@example.com", grade=grade).status_code == 422


def test_university_signup_still_works(client, db_session):
    signup(client, email="uni@example.com")
    student = db_session.query(Student).filter(Student.email == "uni@example.com").first()
    enrollment = student.enrollments[0]
    assert enrollment.education_level == "university"
    assert enrollment.course == "B.Tech CSE"
    assert enrollment.grade is None


# --------------------------- book import ---------------------------


def test_preview_book_returns_chapter_structure(client, monkeypatch):
    token = school_signup(client).json()["access_token"]
    stub = StubLLM(document_response=json.dumps({
        "book_title": "Science Class 8",
        "subject_code": "SCI",
        "grade": 8,
        "chapters": [
            {"number": "1", "title": "Crop Production", "summary": "Farming practices."},
            {"number": "2", "title": "Microorganisms", "summary": "Friend and foe."},
        ],
    }))
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: stub)

    response = client.post(
        "/books/preview",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("book.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["book_title"] == "Science Class 8"
    assert [c["number"] for c in body["chapters"]] == ["1", "2"]


def test_confirm_book_saves_chapters_as_topics(client, db_session):
    token = school_signup(client).json()["access_token"]
    response = client.post(
        "/books/confirm",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "book_title": "Science Class 8",
            "subject_code": "SCI",
            "grade": 8,
            "chapters": [
                {"number": "1", "title": "Crop Production", "summary": "Farming.", "content": "Full text here."},
                {"number": "2", "title": "Microorganisms", "summary": "Microbes."},
            ],
        },
    )
    assert response.status_code == 201, response.text
    book_id = response.json()["book_id"]
    assert response.json()["chapters_created"] == 2

    book = db_session.get(Subject, book_id)
    assert book.kind == "book"
    assert book.grade == 8
    assert book.course is None

    chapters = db_session.query(SyllabusTopic).filter(SyllabusTopic.subject_id == book_id).all()
    assert {c.module for c in chapters} == {"1", "2"}
    assert any(c.content == "Full text here." for c in chapters)


def test_book_detail_and_chapter_content_roundtrip(client):
    token = school_signup(client).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    book_id = client.post(
        "/books/confirm",
        headers=headers,
        json={
            "book_title": "Maths Class 7", "subject_code": "MATH", "grade": 7,
            "chapters": [{"number": "1", "title": "Integers", "content": "Integers are..."}],
        },
    ).json()["book_id"]

    detail = client.get(f"/books/{book_id}", headers=headers).json()
    assert detail["chapter_count"] == 1
    chapter = detail["chapters"][0]
    assert chapter["has_content"] is True and chapter["content_chars"] > 0

    full = client.get(f"/books/chapters/{chapter['id']}", headers=headers).json()
    assert full["content"] == "Integers are..."


def test_a_student_cannot_read_another_students_book(client, db_session):
    owner_token = school_signup(client, email="owner@example.com").json()["access_token"]
    book_id = client.post(
        "/books/confirm",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={"book_title": "Private", "subject_code": "SCI", "grade": 8,
              "chapters": [{"number": "1", "title": "Ch1"}]},
    ).json()["book_id"]

    other_token = school_signup(client, email="other@example.com").json()["access_token"]
    response = client.get(f"/books/{book_id}", headers={"Authorization": f"Bearer {other_token}"})
    assert response.status_code == 404


# --------------------------- blueprint papers ---------------------------


def _blueprint_paper_json():
    return json.dumps({
        "title": "Science - Annual Examination",
        "total_marks": 40,
        "questions": (
            [{"number": str(i), "text": f"One mark question {i}", "marks": 1, "section": "Section A"}
             for i in range(1, 11)]
            + [{"number": str(i + 10), "text": f"Three mark question {i}", "marks": 3, "section": "Section B"}
               for i in range(1, 6)]
            + [{"number": "16", "text": "Fifteen mark essay", "marks": 15, "section": "Section C"}]
        ),
    })


def test_generate_from_blueprint_needs_no_past_papers(client, seeded_quiz, monkeypatch):
    stub = StubLLM(generate_response=_blueprint_paper_json())
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: stub)

    response = client.post(
        "/question-papers/generate",
        headers={"Authorization": f"Bearer {seeded_quiz['token']}"},
        json={
            "subject_id": seeded_quiz["subject"].id,
            "paper_type": "annual",
            "blueprint": {
                "total_marks": 40,
                "scheme": [{"marks": 1, "count": 10}, {"marks": 3, "count": 5}, {"marks": 15, "count": 1}],
                "duration_minutes": 120,
            },
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["source"] == "generated"
    assert body["total_marks"] == 40
    assert len(body["questions"]) == 16

    prompt = stub.generate_prompts[0]
    assert "10 question(s) worth 1 mark(s) each" in prompt
    assert "5 question(s) worth 3 mark(s) each" in prompt
    assert "120 minutes" in prompt


def test_blueprint_rejected_when_scheme_does_not_match_total(client, seeded_quiz):
    response = client.post(
        "/question-papers/generate",
        headers={"Authorization": f"Bearer {seeded_quiz['token']}"},
        json={
            "subject_id": seeded_quiz["subject"].id,
            "paper_type": "annual",
            "blueprint": {"total_marks": 100, "scheme": [{"marks": 5, "count": 3}]},
        },
    )
    assert response.status_code == 422
    assert "adds up to 15" in response.text


def test_generate_without_blueprint_still_requires_past_papers(client, seeded_quiz):
    response = client.post(
        "/question-papers/generate",
        headers={"Authorization": f"Bearer {seeded_quiz['token']}"},
        json={"subject_id": seeded_quiz["subject"].id, "paper_type": "midterm"},
    )
    assert response.status_code == 422
    assert "marking scheme" in response.text


def test_blueprint_prompt_includes_chapter_content(client, db_session, seeded_quiz, monkeypatch):
    topic = seeded_quiz["topic"]
    topic.content = "Normalization removes redundancy by decomposing relations."
    db_session.commit()

    stub = StubLLM(generate_response=_blueprint_paper_json())
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: stub)

    client.post(
        "/question-papers/generate",
        headers={"Authorization": f"Bearer {seeded_quiz['token']}"},
        json={
            "subject_id": seeded_quiz["subject"].id,
            "paper_type": "unit_test",
            "blueprint": {"total_marks": 40,
                          "scheme": [{"marks": 1, "count": 10}, {"marks": 3, "count": 5}, {"marks": 15, "count": 1}]},
        },
    )
    assert "decomposing relations" in stub.generate_prompts[0]


# --------------------------- profile serialisation ---------------------------


def test_school_student_can_load_their_profile(client):
    """A school enrolment has no course/year/semester - the response model must allow
    that, or /students/me 500s and the whole dashboard fails to load."""
    token = school_signup(client, email="profile@example.com", grade=6).json()["access_token"]
    response = client.get("/students/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text

    enrollment = response.json()["enrollments"][0]
    assert enrollment["education_level"] == "school"
    assert enrollment["grade"] == 6
    assert enrollment["course"] is None
    assert enrollment["label"] == "Class 6"


def test_university_student_profile_still_serialises(client):
    signup(client, email="uniprofile@example.com")
    token = client.post(
        "/auth/login", json={"email": "uniprofile@example.com", "password": "password123"}
    ).json()["access_token"]

    response = client.get("/students/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200, response.text
    enrollment = response.json()["enrollments"][0]
    assert enrollment["education_level"] == "university"
    assert enrollment["course"] == "B.Tech CSE"
    assert enrollment["grade"] is None
    assert "Year 2" in enrollment["label"]


# --------------------------- chapters in scope ---------------------------


def _subject_with_chapters(client, db_session, email, titles):
    from app.models.student import Student
    from app.models.subject import Subject
    from app.models.syllabus_topic import SyllabusTopic

    signup(client, email=email)
    student = db_session.query(Student).filter(Student.email == email).first()
    subject = Subject(student_id=student.id, course="B.Tech CSE", semester=4, name="Maths", code="MATH")
    db_session.add(subject)
    db_session.flush()
    topics = []
    for i, title in enumerate(titles, start=1):
        t = SyllabusTopic(subject_id=subject.id, title=title, order=i, module=str(i))
        db_session.add(t)
        topics.append(t)
    db_session.commit()
    token = client.post("/auth/login", json={"email": email, "password": "password123"}).json()["access_token"]
    return token, subject, topics


def test_only_the_selected_chapters_reach_the_paper_prompt(client, db_session, monkeypatch):
    """Syllabi get trimmed before an exam; dropped chapters must not be examined."""
    token, subject, topics = _subject_with_chapters(
        client, db_session, "scope1@example.com", ["Patterns", "Lines and Angles", "Dropped Chapter"]
    )
    stub = StubLLM(generate_response=_blueprint_paper_json())
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: stub)

    response = client.post(
        "/question-papers/generate",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "subject_id": subject.id,
            "paper_type": "midterm",
            "topic_ids": [topics[0].id, topics[1].id],
            "blueprint": {"total_marks": 40,
                          "scheme": [{"marks": 1, "count": 10}, {"marks": 3, "count": 5}, {"marks": 15, "count": 1}]},
        },
    )
    assert response.status_code == 201, response.text

    prompt = stub.generate_prompts[0]
    assert "Patterns" in prompt
    assert "Lines and Angles" in prompt
    assert "Dropped Chapter" not in prompt, "a chapter left out of the exam must not be examined"


def test_omitting_the_selection_uses_every_chapter(client, db_session, monkeypatch):
    token, subject, _topics = _subject_with_chapters(
        client, db_session, "scope2@example.com", ["Patterns", "Dropped Chapter"]
    )
    stub = StubLLM(generate_response=_blueprint_paper_json())
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: stub)

    client.post(
        "/question-papers/generate",
        headers={"Authorization": f"Bearer {token}"},
        json={"subject_id": subject.id, "paper_type": "midterm",
              "blueprint": {"total_marks": 40,
                            "scheme": [{"marks": 1, "count": 10}, {"marks": 3, "count": 5}, {"marks": 15, "count": 1}]}},
    )
    prompt = stub.generate_prompts[0]
    assert "Patterns" in prompt and "Dropped Chapter" in prompt


def test_selecting_a_chapter_from_another_subject_is_rejected(client, db_session, monkeypatch):
    token, subject, _ = _subject_with_chapters(client, db_session, "scope3@example.com", ["Patterns"])
    _other_token, _other_subject, other_topics = _subject_with_chapters(
        client, db_session, "scope4@example.com", ["Someone Elses Chapter"]
    )
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: StubLLM())

    response = client.post(
        "/question-papers/generate",
        headers={"Authorization": f"Bearer {token}"},
        json={"subject_id": subject.id, "paper_type": "midterm", "topic_ids": [other_topics[0].id],
              "blueprint": {"total_marks": 5, "scheme": [{"marks": 5, "count": 1}]}},
    )
    assert response.status_code == 422
    assert "selected chapters" in response.json()["detail"]


# ---------------- working out a book's title, code and grade ----------------


def _opener_page(entries):
    """A page built like a textbook chapter opener: (font size, text) pairs."""
    doc = pymupdf.open()
    page = doc.new_page()
    y = 80
    for size, text in entries:
        page.insert_text((60, y), text, fontsize=size)
        y += size + 14
    return doc, page


def test_a_title_is_not_the_giant_chapter_number():
    """Openers set the number far larger than the title - 72pt against 23pt."""
    from app.services.pdf_text_service import biggest_text_on_page

    doc, page = _opener_page([(72, "1"), (23, "The Wonderful World of Science"), (13, "As human beings...")])
    try:
        assert biggest_text_on_page(page) == "The Wonderful World of Science"
    finally:
        doc.close()


def test_a_display_glyph_is_not_mistaken_for_a_title():
    """This book's opener carries a decorative '?' at 54pt, above the real title."""
    from app.services.pdf_text_service import biggest_text_on_page

    doc, page = _opener_page([(72, "1"), (54, "?"), (23, "The Wonderful World of Science")])
    try:
        assert biggest_text_on_page(page) == "The Wonderful World of Science"
    finally:
        doc.close()


def test_a_title_that_wraps_onto_two_lines_is_joined():
    from app.services.pdf_text_service import biggest_text_on_page

    doc, page = _opener_page([(72, "3"), (23, "Mindful Eating: A Path"), (23, "to a Healthy Body")])
    try:
        assert biggest_text_on_page(page) == "Mindful Eating: A Path to a Healthy Body"
    finally:
        doc.close()


def test_a_page_of_only_numbers_yields_no_title():
    from app.services.pdf_text_service import biggest_text_on_page

    doc, page = _opener_page([(72, "7"), (20, "7.1")])
    try:
        assert biggest_text_on_page(page) == ""
    finally:
        doc.close()


@pytest.mark.parametrize(
    "filename,code,grade",
    [
        ("Class_6_Science_Curiosity_Complete_Book.pdf", "SCI", 6),
        ("Ganita_Prakash_Class_6_Maths.pdf", "MATH", 6),
        ("Class 8 Social Science History.pdf", "SST", 8),
        ("Grade-10-Physics-Textbook.pdf", "PHY", 10),
        ("Class_7_Hindi.pdf", "HIN", 7),
        ("some_unknown_title.pdf", "SUT", None),
    ],
)
def test_a_books_code_and_grade_come_from_its_name(filename, code, grade):
    from app.services.pdf_text_service import book_identity

    _title, derived_code, derived_grade = book_identity(filename)
    assert derived_code == code
    assert derived_grade == grade


def test_two_different_books_do_not_share_a_code():
    """A shared code silently merged one book's chapters into another's."""
    from app.services.pdf_text_service import book_identity

    _, science, _ = book_identity("Class_6_Science_Curiosity_Complete_Book.pdf")
    _, maths, _ = book_identity("Ganita_Prakash_Class_6_Maths.pdf")
    assert science != maths


def test_social_science_is_not_read_as_science():
    from app.services.pdf_text_service import subject_code_for

    assert subject_code_for("Class 8 Social Science") == "SST"
    assert subject_code_for("Class 6 Science Curiosity") == "SCI"


def test_the_title_drops_filename_noise():
    from app.services.pdf_text_service import book_identity

    title, _, _ = book_identity("Class_6_Science_Curiosity_Complete_Book.pdf")
    assert title == "Class 6 Science Curiosity"


@pytest.mark.parametrize(
    "title",
    ["Index and preliminary pages", "Preface", "Table of Contents", "Answer Key",
     "Appendix A", "Glossary", "Acknowledgements"],
)
def test_front_and_back_matter_is_not_a_chapter(title):
    from app.services.pdf_text_service import _is_front_or_back_matter

    assert _is_front_or_back_matter(title) is True


@pytest.mark.parametrize(
    "title",
    ["The Wonderful World of Science", "Beyond Earth", "Nature's Treasures",
     "Methods of Separation in Everyday Life"],
)
def test_real_chapters_are_not_filtered_out(title):
    from app.services.pdf_text_service import _is_front_or_back_matter

    assert _is_front_or_back_matter(title) is False


@pytest.mark.parametrize("title", ["Chapter 1", "Unit 3", "Lesson 2", "7", "Ch. 4", ""])
def test_placeholder_outline_labels_are_recognised(title):
    from app.services.pdf_text_service import _is_placeholder_title

    assert _is_placeholder_title(title) is True


def test_a_real_title_is_not_treated_as_a_placeholder():
    from app.services.pdf_text_service import _is_placeholder_title

    assert _is_placeholder_title("Exploring Magnets") is False
