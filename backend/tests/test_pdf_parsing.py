"""A text-layer textbook must be read by the parser, never by the model."""
import pymupdf
import pytest

from app.services.pdf_text_service import has_text_layer, parse_book

TITLES = ["Patterns in Mathematics", "Lines and Angles", "Number Play", "Data Handling", "Prime Time"]


def build_book(with_outline=True, pages_per_chapter=2):
    doc = pymupdf.open()
    toc = []
    for i, title in enumerate(TITLES, start=1):
        for p in range(pages_per_chapter):
            page = doc.new_page()
            if p == 0:
                toc.append([1, f"Chapter {i} {title}", doc.page_count])
                page.insert_text((72, 90), f"Chapter {i}", fontsize=20)
                page.insert_text((72, 120), title, fontsize=16)
            body = f"Body text for chapter {i} about {title}. " * 12
            y = 150
            for line in [body[j:j + 76] for j in range(0, len(body), 76)]:
                page.insert_text((72, y), line, fontsize=10)
                y += 14
    if with_outline:
        doc.set_toc(toc)
    data = doc.tobytes()
    doc.close()
    return data


def scanned_pdf():
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page()
    data = doc.tobytes()
    doc.close()
    return data


def test_chapters_come_from_the_pdf_outline():
    chapters, source = parse_book(build_book(with_outline=True))
    assert source == "outline"
    assert [c.title for c in chapters] == TITLES
    assert all(c.content for c in chapters)


def test_chapters_detected_from_headings_without_an_outline():
    chapters, source = parse_book(build_book(with_outline=False))
    assert source == "headings"
    assert len(chapters) == len(TITLES)
    assert all(c.content for c in chapters)


def test_each_chapter_gets_its_own_pages_not_the_whole_book():
    chapters, _ = parse_book(build_book())
    assert "chapter 1" in chapters[0].content.lower()
    assert "chapter 2" not in chapters[0].content.lower()
    assert "chapter 3" in chapters[2].content.lower()


def test_scanned_pdf_is_detected_rather_than_returning_empty_chapters():
    with pytest.raises(ValueError, match="no text layer"):
        parse_book(scanned_pdf())


def test_has_text_layer_distinguishes_real_text_from_a_scan():
    from app.services.pdf_text_service import extract_pages, open_document
    assert has_text_layer(extract_pages(open_document(build_book())))
    assert not has_text_layer(extract_pages(open_document(scanned_pdf())))


# ---------- the route must not call the model for a text PDF ----------


class ExplodingLLM:
    """Any use of this is a test failure: a text-layer PDF must never reach the model."""

    def extract_document(self, *args, **kwargs):
        raise AssertionError("the model was called for a PDF that has a text layer")


def _school_token(client, email):
    return client.post("/auth/signup", json={
        "name": "Kid", "email": email, "password": "password123",
        "education_level": "school", "grade": 6, "academic_year": "2026-27",
    }).json()["access_token"]


def test_preview_uses_the_parser_and_never_the_model(client, monkeypatch):
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'parse1@example.com')}"}

    response = client.post("/books/preview", headers=headers,
                           files={"file": ("ganita.pdf", build_book(), "application/pdf")})
    assert response.status_code == 200, response.text
    body = response.json()
    assert [c["title"] for c in body["chapters"]] == TITLES
    assert body["book_title"] == "ganita"


def test_extract_content_fills_every_chapter_in_one_request(client, monkeypatch):
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'parse2@example.com')}"}
    pdf = build_book()

    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": str(i), "title": t} for i, t in enumerate(TITLES, start=1)],
    }).json()["book_id"]

    response = client.post(f"/books/{book_id}/extract-content", headers=headers,
                           files={"file": ("ganita.pdf", pdf, "application/pdf")})
    assert response.status_code == 200, response.text
    chapters = response.json()["chapters"]
    # The whole book in a single request - no batching, because there is no model call.
    assert all(c["has_content"] for c in chapters), [c["title"] for c in chapters if not c["has_content"]]
    assert all(c["content_chars"] > 100 for c in chapters)


def test_renamed_chapter_still_gets_its_text(client, monkeypatch):
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'parse3@example.com')}"}

    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": "1", "title": "My own title for chapter one"}],
    }).json()["book_id"]

    response = client.post(f"/books/{book_id}/extract-content", headers=headers,
                           files={"file": ("ganita.pdf", build_book(), "application/pdf")})
    assert response.json()["chapters"][0]["has_content"] is True


def test_a_corrupt_pdf_falls_back_instead_of_500ing(client, monkeypatch):
    """A malformed file must degrade to the model path, not crash the upload."""
    class StubLLM:
        def extract_document(self, *args, **kwargs):
            import json
            return json.dumps({
                "book_title": "Recovered", "subject_code": "SCI", "grade": 6,
                "chapters": [{"number": "1", "title": "Chapter One", "summary": "s"}],
            })

    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: StubLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'corrupt@example.com')}"}

    response = client.post("/books/preview", headers=headers,
                           files={"file": ("broken.pdf", b"not really a pdf at all", "application/pdf")})
    assert response.status_code == 200, response.text
    assert response.json()["book_title"] == "Recovered"


def test_pdf_is_stored_with_page_ranges_and_served_back(client, monkeypatch, tmp_path):
    """The book PDF must be kept and served so chapters render as real pages."""
    import app.api.routes.books as books_route
    monkeypatch.setattr(books_route, "BOOK_STORAGE_DIR", tmp_path)
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'store@example.com')}"}
    pdf = build_book()

    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": str(i), "title": t} for i, t in enumerate(TITLES, start=1)],
    }).json()["book_id"]

    detail = client.post(f"/books/{book_id}/extract-content", headers=headers,
                         files={"file": ("ganita.pdf", pdf, "application/pdf")}).json()

    assert detail["has_file"] is True
    assert detail["page_count"] == 10  # 5 chapters x 2 pages

    # every chapter knows which pages it occupies, and they don't overlap
    chapters = detail["chapters"]
    assert all(c["start_page"] is not None and c["end_page"] is not None for c in chapters)
    assert chapters[0]["start_page"] == 0 and chapters[0]["end_page"] == 1
    assert chapters[1]["start_page"] == 2
    for earlier, later in zip(chapters, chapters[1:]):
        assert earlier["end_page"] < later["start_page"], "chapter page ranges must not overlap"

    # and the PDF itself comes back
    response = client.get(f"/books/{book_id}/file", headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content[:4] == b"%PDF"


def test_another_student_cannot_download_your_book(client, monkeypatch, tmp_path):
    import app.api.routes.books as books_route
    monkeypatch.setattr(books_route, "BOOK_STORAGE_DIR", tmp_path)
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    owner = {"Authorization": f"Bearer {_school_token(client, 'owner2@example.com')}"}
    book_id = client.post("/books/confirm", headers=owner, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": "1", "title": TITLES[0]}],
    }).json()["book_id"]
    client.post(f"/books/{book_id}/extract-content", headers=owner,
                files={"file": ("g.pdf", build_book(), "application/pdf")})

    other = {"Authorization": f"Bearer {_school_token(client, 'thief@example.com')}"}
    assert client.get(f"/books/{book_id}/file", headers=other).status_code == 404


def test_missing_file_gives_a_clear_message_not_a_crash(client, monkeypatch):
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'nofile@example.com')}"}
    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "No File", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": "1", "title": "Chapter One"}],
    }).json()["book_id"]

    response = client.get(f"/books/{book_id}/file", headers=headers)
    assert response.status_code == 404
    assert "Re-upload" in response.json()["detail"]


# ---------- real-world PDF defects ----------

def test_junk_outline_is_rejected_not_trusted():
    """A PDF whose only bookmark is a filename must not become one giant chapter."""
    import pymupdf
    from app.services.pdf_text_service import chapters_from_outline
    doc = pymupdf.open(stream=build_book(), filetype="pdf")
    doc.set_toc([[1, "fegp110.pdf", 1]])
    data = doc.tobytes()
    doc.close()

    reopened = pymupdf.open(stream=data, filetype="pdf")
    assert chapters_from_outline(reopened) == [], "a filename bookmark is not a chapter list"
    reopened.close()

    # and the overall parse still recovers the real chapters another way
    chapters, source = parse_book(data)
    assert source != "outline"
    assert len(chapters) == len(TITLES)


def test_out_of_order_chapter_still_gets_only_its_own_pages():
    """Some books place a chapter out of sequence; ranges must follow page order."""
    from app.services.pdf_text_service import ParsedChapter, fill_chapter_content
    pages = [f"page {i}" for i in range(20)]
    chapters = [ParsedChapter("1", "First", 0), ParsedChapter("10", "Tenth", 5), ParsedChapter("2", "Second", 12)]
    chapters.sort(key=lambda c: c.start_page)
    fill_chapter_content(chapters, pages)
    by_number = {c.number: c for c in chapters}
    assert (by_number["1"].start_page, by_number["1"].end_page) == (0, 4)
    assert (by_number["10"].start_page, by_number["10"].end_page) == (5, 11)
    assert (by_number["2"].start_page, by_number["2"].end_page) == (12, 19)


def test_chapters_are_not_matched_by_position_when_numbers_disagree(client, monkeypatch, tmp_path):
    """The bug that showed chapter 1's pages under chapter 2's heading."""
    import app.api.routes.books as books_route
    monkeypatch.setattr(books_route, "BOOK_STORAGE_DIR", tmp_path)
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'mismatch@example.com')}"}

    # stored chapters numbered 1..5, but only chapters 1 and 2 exist in this PDF
    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Partial", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": str(i), "title": f"Stored {i}"} for i in range(1, 6)],
    }).json()["book_id"]

    two_chapter_pdf = build_book()  # has chapters 1..5 by number
    detail = client.post(f"/books/{book_id}/extract-content", headers=headers,
                         files={"file": ("b.pdf", two_chapter_pdf, "application/pdf")}).json()

    # each stored chapter must carry ITS OWN number's pages, never a neighbour's
    for chapter in detail["chapters"]:
        if chapter["start_page"] is None:
            continue
        expected_start = (int(chapter["number"]) - 1) * 2
        assert chapter["start_page"] == expected_start, (
            f"chapter {chapter['number']} got pages starting at {chapter['start_page']}, "
            f"expected {expected_start}"
        )


# ---------- deleting a book ----------

def test_delete_removes_book_chapters_and_stored_file(client, monkeypatch, tmp_path):
    import app.api.routes.books as books_route
    monkeypatch.setattr(books_route, "BOOK_STORAGE_DIR", tmp_path)
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'del1@example.com')}"}

    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": str(i), "title": t} for i, t in enumerate(TITLES, start=1)],
    }).json()["book_id"]
    client.post(f"/books/{book_id}/extract-content", headers=headers,
                files={"file": ("g.pdf", build_book(), "application/pdf")})

    stored = tmp_path / f"book_{book_id}.pdf"
    assert stored.exists(), "the PDF should have been stored"

    assert client.delete(f"/books/{book_id}", headers=headers).status_code == 204
    assert client.get(f"/books/{book_id}", headers=headers).status_code == 404
    assert client.get("/books", headers=headers).json() == []
    assert not stored.exists(), "the stored PDF should be removed too"


def test_deleting_a_book_removes_its_quizzes_and_attempts(client, db_session, monkeypatch, tmp_path):
    """A book with quiz history must delete cleanly, not hit a foreign-key error."""
    import app.api.routes.books as books_route
    from app.models.attempt import QuizAttempt
    from app.models.question import Question
    from app.models.quiz import Quiz
    from app.models.response import QuestionResponse
    from app.models.student import Student
    from app.models.syllabus_topic import SyllabusTopic

    monkeypatch.setattr(books_route, "BOOK_STORAGE_DIR", tmp_path)
    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: ExplodingLLM())
    headers = {"Authorization": f"Bearer {_school_token(client, 'del2@example.com')}"}
    student = db_session.query(Student).filter(Student.email == "del2@example.com").first()

    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": "1", "title": "Patterns"}],
    }).json()["book_id"]

    topic = db_session.query(SyllabusTopic).filter(SyllabusTopic.subject_id == book_id).first()
    quiz = Quiz(subject_id=book_id, type="topic_test", title="Ch1 Quiz")
    db_session.add(quiz); db_session.flush()
    question = Question(quiz_id=quiz.id, topic_id=topic.id, text="2+2?", type="numerical",
                        correct_answer="4", tolerance=0, difficulty="easy")
    db_session.add(question); db_session.flush()
    attempt = QuizAttempt(student_id=student.id, quiz_id=quiz.id, score=100.0)
    db_session.add(attempt); db_session.flush()
    db_session.add(QuestionResponse(attempt_id=attempt.id, question_id=question.id,
                                    student_answer="4", is_correct=True, awarded_fraction=1.0,
                                    pending_review=False))
    db_session.commit()
    # capture ids now: after the delete these instances are gone from the session
    attempt_id, question_id = attempt.id, question.id

    assert client.delete(f"/books/{book_id}", headers=headers).status_code == 204
    assert db_session.query(Quiz).filter(Quiz.subject_id == book_id).count() == 0
    assert db_session.query(QuizAttempt).filter(QuizAttempt.id == attempt_id).count() == 0
    assert db_session.query(Question).filter(Question.id == question_id).count() == 0
    assert db_session.query(QuestionResponse).filter(QuestionResponse.attempt_id == attempt_id).count() == 0


def test_you_cannot_delete_someone_elses_book(client, monkeypatch, tmp_path):
    import app.api.routes.books as books_route
    monkeypatch.setattr(books_route, "BOOK_STORAGE_DIR", tmp_path)
    owner = {"Authorization": f"Bearer {_school_token(client, 'del3@example.com')}"}
    book_id = client.post("/books/confirm", headers=owner, json={
        "book_title": "Private", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": "1", "title": "Ch1"}],
    }).json()["book_id"]

    thief = {"Authorization": f"Bearer {_school_token(client, 'del4@example.com')}"}
    assert client.delete(f"/books/{book_id}", headers=thief).status_code == 404
    assert client.get(f"/books/{book_id}", headers=owner).status_code == 200, "still there for the owner"
