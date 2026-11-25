"""Answer-sheet submissions. Grading is out of scope: these only prove the images
are stored, scoped to their owner, and readable back."""
import io

import pytest

from tests.conftest import signup


def _png_bytes() -> bytes:
    # Smallest valid PNG; enough to prove bytes round-trip to disk.
    return bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4"
        "890000000a49444154789c6360000002000100ffff03000006000557bfabd400"
        "00000049454e44ae426082"
    )


@pytest.fixture()
def paper(client, db_session, tmp_path, monkeypatch):
    import app.api.routes.question_papers as route
    monkeypatch.setattr(route, "SUBMISSION_STORAGE_DIR", tmp_path)

    from app.models.student import Student
    from app.models.question_paper import PastPaperQuestion, QuestionPaper
    from app.models.subject import Subject

    token = signup(client, email="paper@example.com")
    student = db_session.query(Student).filter(Student.email == "paper@example.com").first()
    subject = Subject(student_id=student.id, course="B.Tech CSE", semester=4, name="Maths", code="MATH")
    db_session.add(subject)
    db_session.flush()
    qp = QuestionPaper(subject_id=subject.id, paper_type="midterm", source="generated",
                       title="Maths Mid Term", total_marks=30)
    db_session.add(qp)
    db_session.flush()
    db_session.add(PastPaperQuestion(paper_id=qp.id, number="1", text="Construct a 7cm line segment.",
                                     marks=3, expects_diagram=True, order=1))
    db_session.commit()
    return {"token": token, "paper_id": qp.id}


def _upload(client, token, paper_id, pages=1):
    files = [("files", (f"page{i}.png", io.BytesIO(_png_bytes()), "image/png")) for i in range(pages)]
    return client.post(
        f"/question-papers/{paper_id}/submissions",
        headers={"Authorization": f"Bearer {token}"},
        files=files,
    )


def test_a_solved_paper_can_be_submitted_as_photos(client, paper):
    response = _upload(client, paper["token"], paper["paper_id"], pages=3)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["paper_id"] == paper["paper_id"]
    assert len(body["images"]) == 3
    assert [i["page_order"] for i in body["images"]] == [1, 2, 3], "page order must be preserved"


def test_submitted_images_are_readable_back(client, paper):
    submission = _upload(client, paper["token"], paper["paper_id"]).json()
    image_id = submission["images"][0]["id"]

    response = client.get(
        f"/question-papers/submissions/images/{image_id}",
        headers={"Authorization": f"Bearer {paper['token']}"},
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:4] == b"\x89PNG", "the stored bytes must be the image we sent"


def test_submissions_are_listed_newest_first(client, paper):
    _upload(client, paper["token"], paper["paper_id"])
    _upload(client, paper["token"], paper["paper_id"], pages=2)

    listed = client.get(
        f"/question-papers/{paper['paper_id']}/submissions",
        headers={"Authorization": f"Bearer {paper['token']}"},
    ).json()
    assert len(listed) == 2
    assert len(listed[0]["images"]) == 2, "most recent submission first"


def test_a_pdf_is_refused_so_nothing_unviewable_is_stored(client, paper):
    response = client.post(
        f"/question-papers/{paper['paper_id']}/submissions",
        headers={"Authorization": f"Bearer {paper['token']}"},
        files=[("files", ("answers.pdf", io.BytesIO(b"%PDF-1.4"), "application/pdf"))],
    )
    assert response.status_code == 415


def test_another_student_cannot_submit_to_or_read_your_paper(client, paper):
    other = signup(client, email="intruder@example.com")
    assert _upload(client, other, paper["paper_id"]).status_code == 404

    mine = _upload(client, paper["token"], paper["paper_id"]).json()
    image_id = mine["images"][0]["id"]
    response = client.get(
        f"/question-papers/submissions/images/{image_id}",
        headers={"Authorization": f"Bearer {other}"},
    )
    assert response.status_code == 404, "one student must not read another's answer sheet"


def test_diagram_questions_are_flagged_on_the_paper(client, paper):
    detail = client.get(
        f"/question-papers/{paper['paper_id']}",
        headers={"Authorization": f"Bearer {paper['token']}"},
    ).json()
    assert detail["questions"][0]["expects_diagram"] is True


# ---------------- marking ----------------

class MarkingLLM:
    """Transcribes pages, then returns marks for them."""

    def __init__(self, marks_json: str):
        self._marks_json = marks_json
        self.transcribe_calls = 0

    def extract_document(self, prompt, file_bytes, mime_type):
        self.transcribe_calls += 1
        # Long enough to clear the reliability floor, as a real answer page would be.
        return (
            "1. To find the length I used the formula perimeter = 2(l + b). "
            "Substituting the given values gives l = 7 cm. "
            "Therefore the required length is 7 cm."
        )

    def generate(self, prompt, context, **kwargs):
        return self._marks_json


@pytest.fixture()
def paper_with_chapters(client, db_session, tmp_path, monkeypatch):
    import app.api.routes.question_papers as route
    monkeypatch.setattr(route, "SUBMISSION_STORAGE_DIR", tmp_path)

    from app.models.question_paper import PastPaperQuestion, QuestionPaper
    from app.models.student import Student
    from app.models.subject import Subject
    from app.models.syllabus_topic import SyllabusTopic

    token = signup(client, email="marking@example.com")
    student = db_session.query(Student).filter(Student.email == "marking@example.com").first()
    subject = Subject(student_id=student.id, course="B.Tech CSE", semester=4, name="Maths", code="MATH")
    db_session.add(subject)
    db_session.flush()
    topic = SyllabusTopic(subject_id=subject.id, title="Lines and Angles", order=1, module="2")
    db_session.add(topic)
    db_session.flush()

    paper = QuestionPaper(subject_id=subject.id, paper_type="midterm", source="generated",
                          title="Maths Mid Term", total_marks=10)
    paper.topics = [topic]
    db_session.add(paper)
    db_session.flush()
    db_session.add(PastPaperQuestion(paper_id=paper.id, number="1", text="Find the length.", marks=10, order=1))
    db_session.commit()
    return {"token": token, "paper": paper, "topic": topic, "student_id": student.id}


def _submit(client, token, paper_id):
    return client.post(
        f"/question-papers/{paper_id}/submissions",
        headers={"Authorization": f"Bearer {token}"},
        files=[("files", ("page1.png", io.BytesIO(_png_bytes()), "image/png"))],
    ).json()


def test_ai_marking_scores_the_attempt(client, paper_with_chapters, monkeypatch):
    ctx = paper_with_chapters
    stub = MarkingLLM('{"marks":[{"number":"1","awarded_marks":9,"comment":"Good method."}],'
                      '"feedback":"Check your units."}')
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: stub)
    submission = _submit(client, ctx["token"], ctx["paper"].id)

    response = client.post(
        f"/question-papers/submissions/{submission['id']}/mark-ai",
        headers={"Authorization": f"Bearer {ctx['token']}"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["awarded_marks"] == 9
    assert body["total_marks"] == 10
    assert body["score_percent"] == 90.0
    assert body["marked_by"] == "ai"
    assert body["feedback"] == "Check your units."
    assert stub.transcribe_calls == 1, "each page is read on its own"


def test_a_strong_score_completes_the_chapters_the_paper_examined(client, db_session, paper_with_chapters, monkeypatch):
    from app.models.progress import StudentTopicProgress
    from app.services import ocr_service

    ctx = paper_with_chapters
    # Clear work is read by OCR, and only an OCR read is trusted to retire a chapter.
    monkeypatch.setattr(
        ocr_service, "read_image",
        lambda data, suffix=".png": ocr_service.OcrResult(
            available=True, confidence=92.0,
            text="1. Perimeter = 2(l + b). 2. Area = 12 x 7 = 84 cm2. Full working shown.",
        ),
    )
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service",
                        lambda: MarkingLLM('{"marks":[{"number":"1","awarded_marks":9}],"feedback":""}'))
    submission = _submit(client, ctx["token"], ctx["paper"].id)
    client.post(f"/question-papers/submissions/{submission['id']}/mark-ai",
                headers={"Authorization": f"Bearer {ctx['token']}"})

    progress = (
        db_session.query(StudentTopicProgress)
        .filter(StudentTopicProgress.topic_id == ctx["topic"].id)
        .first()
    )
    assert progress is not None and progress.status == "completed"


def test_a_weak_score_does_not_complete_anything(client, db_session, paper_with_chapters, monkeypatch):
    from app.models.progress import StudentTopicProgress

    ctx = paper_with_chapters
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service",
                        lambda: MarkingLLM('{"marks":[{"number":"1","awarded_marks":4}],"feedback":""}'))
    submission = _submit(client, ctx["token"], ctx["paper"].id)
    body = client.post(f"/question-papers/submissions/{submission['id']}/mark-ai",
                       headers={"Authorization": f"Bearer {ctx['token']}"}).json()
    assert body["score_percent"] == 40.0

    progress = (
        db_session.query(StudentTopicProgress)
        .filter(StudentTopicProgress.topic_id == ctx["topic"].id)
        .first()
    )
    assert progress is None or progress.status != "completed"


def test_marks_cannot_exceed_the_question_maximum(client, paper_with_chapters, monkeypatch):
    ctx = paper_with_chapters
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service",
                        lambda: MarkingLLM('{"marks":[{"number":"1","awarded_marks":500}],"feedback":""}'))
    submission = _submit(client, ctx["token"], ctx["paper"].id)
    body = client.post(f"/question-papers/submissions/{submission['id']}/mark-ai",
                       headers={"Authorization": f"Bearer {ctx['token']}"}).json()
    assert body["awarded_marks"] == 10, "a question cannot be worth more than its marks"
    assert body["score_percent"] == 100.0


def test_manual_marking_requires_the_parent_code(client, paper_with_chapters):
    ctx = paper_with_chapters
    headers = {"Authorization": f"Bearer {ctx['token']}"}
    client.put("/study-lock/goal", headers=headers,
               json={"required_minutes": 60, "timezone": "UTC", "enforced": True, "unlock_code": "05112005"})
    submission = _submit(client, ctx["token"], ctx["paper"].id)

    wrong = client.post(
        f"/question-papers/submissions/{submission['id']}/mark-manual",
        headers=headers,
        json={"unlock_code": "0000", "marks": [{"number": "1", "awarded_marks": 8}]},
    )
    assert wrong.status_code == 401

    right = client.post(
        f"/question-papers/submissions/{submission['id']}/mark-manual",
        headers=headers,
        json={"unlock_code": "05112005", "marks": [{"number": "1", "awarded_marks": 8, "comment": "Neat."}],
              "feedback": "Well done."},
    )
    assert right.status_code == 200, right.text
    assert right.json()["score_percent"] == 80.0
    assert right.json()["marked_by"] == "manual"


def test_an_attempt_can_be_deleted(client, paper_with_chapters):
    ctx = paper_with_chapters
    headers = {"Authorization": f"Bearer {ctx['token']}"}
    submission = _submit(client, ctx["token"], ctx["paper"].id)

    assert client.delete(f"/question-papers/submissions/{submission['id']}", headers=headers).status_code == 204
    assert client.get(f"/question-papers/{ctx['paper'].id}/submissions", headers=headers).json() == []


def test_you_cannot_delete_or_mark_another_students_attempt(client, paper_with_chapters):
    ctx = paper_with_chapters
    submission = _submit(client, ctx["token"], ctx["paper"].id)
    other = {"Authorization": f"Bearer {signup(client, email='nosy@example.com')}"}

    assert client.delete(f"/question-papers/submissions/{submission['id']}", headers=other).status_code == 404
    assert client.post(f"/question-papers/submissions/{submission['id']}/mark-ai", headers=other).status_code == 404


# ---------------- refusing to mark a bad read ----------------


def test_an_unreadable_answer_sheet_is_not_marked(client, paper_with_chapters, monkeypatch):
    """A wrong score on a child's work is worse than no score - and a high one would
    wrongly complete chapters too."""
    ctx = paper_with_chapters

    class UnreadableLLM:
        def extract_document(self, prompt, file_bytes, mime_type):
            return "(illegible)"

        def generate(self, prompt, context, **kwargs):
            raise AssertionError("marking must not be attempted on an unreadable page")

    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: UnreadableLLM())
    submission = _submit(client, ctx["token"], ctx["paper"].id)

    response = client.post(
        f"/question-papers/submissions/{submission['id']}/mark-ai",
        headers={"Authorization": f"Bearer {ctx['token']}"},
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "photos" in detail or "unreadable" in detail or "Too little" in detail
    assert "manually" in detail, "the student must be told what to do instead"


def test_transcription_reliability_rules():
    from app.services.paper_marking_service import Transcription

    good = Transcription(text="A" * 200, pages_read=2, pages_failed=0, source="ocr")
    assert good.is_reliable and good.problem is None

    nothing_read = Transcription(text="", pages_read=0, pages_failed=2, source="vision")
    assert nothing_read.is_reliable is False
    assert "None of the pages" in nothing_read.problem

    too_short = Transcription(text="tiny", pages_read=2, pages_failed=0, source="ocr")
    assert too_short.is_reliable is False
    assert "Too little text" in too_short.problem

    mostly_illegible = Transcription(
        text=" ".join(["(illegible)"] * 6 + ["word"] * 4) + "A" * 100,
        pages_read=1, pages_failed=0, source="vision",
    )
    assert mostly_illegible.is_reliable is False
    assert "unreadable" in mostly_illegible.problem


def test_ocr_is_preferred_over_the_model_when_it_is_confident(monkeypatch):
    """OCR is far faster on CPU, so a confident OCR read must skip the model."""
    from app.services import ocr_service
    from app.services.paper_marking_service import transcribe_pages

    monkeypatch.setattr(
        ocr_service, "read_image",
        lambda data, suffix=".png": ocr_service.OcrResult(
            available=True, text="A clear printed answer sheet with plenty of text.", confidence=92.0
        ),
    )

    class ExplodingVision:
        def extract_document(self, *args, **kwargs):
            raise AssertionError("the model must not be called when OCR is confident")

    result = transcribe_pages(ExplodingVision(), [(b"img", "image/png")])
    assert result.source == "ocr"
    assert result.pages_read == 1


def test_vision_is_used_when_ocr_is_unsure(monkeypatch):
    from app.services import ocr_service
    from app.services.paper_marking_service import transcribe_pages

    monkeypatch.setattr(
        ocr_service, "read_image",
        lambda data, suffix=".png": ocr_service.OcrResult(available=True, text="scrawl", confidence=20.0),
    )

    class StubVision:
        def extract_document(self, *args, **kwargs):
            return "The handwritten working, read by the vision model, with enough text."

    result = transcribe_pages(StubVision(), [(b"img", "image/png")])
    assert result.source == "vision"
    assert "vision model" in result.text


def test_only_an_ocr_read_may_complete_chapters():
    """A local vision model was measured fabricating content that reads fluently, so a
    vision-sourced transcription must not silently retire a chapter."""
    from app.services.paper_marking_service import Transcription

    ocr = Transcription(text="A" * 200, pages_read=2, pages_failed=0, source="ocr")
    assert ocr.is_reliable and ocr.may_complete_chapters

    vision = Transcription(text="A" * 200, pages_read=2, pages_failed=0, source="vision")
    assert vision.is_reliable, "it is still good enough to mark"
    assert vision.may_complete_chapters is False, "but not good enough to complete chapters"

    mixed = Transcription(text="A" * 200, pages_read=2, pages_failed=0, source="mixed")
    assert mixed.may_complete_chapters is False

    unreliable = Transcription(text="", pages_read=0, pages_failed=2, source="ocr")
    assert unreliable.may_complete_chapters is False


def test_a_vision_marked_paper_does_not_complete_chapters(
    client, db_session, paper_with_chapters, monkeypatch
):
    """End to end: a strong score from a vision read records the score but leaves the
    chapters alone."""
    from app.services import ocr_service

    ctx = paper_with_chapters
    # Force the vision path by making OCR unavailable, as it is on a machine without it.
    monkeypatch.setattr(
        ocr_service, "read_image",
        lambda data, suffix=".png": ocr_service.OcrResult(available=False, error="not installed"),
    )

    class FullMarksLLM:
        def extract_document(self, prompt, file_bytes, mime_type):
            return "1. Perimeter = 2(l + b) and the full working for every question here."

        def generate(self, prompt, context, **kwargs):
            import json
            return json.dumps({
                "marks": [{"number": q.number, "awarded_marks": q.marks, "comment": "ok"}
                          for q in ctx["paper"].questions],
                "feedback": "Excellent.",
            })

    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: FullMarksLLM())
    submission = _submit(client, ctx["token"], ctx["paper"].id)

    response = client.post(
        f"/question-papers/submissions/{submission['id']}/mark-ai",
        headers={"Authorization": f"Bearer {ctx['token']}"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["score_percent"] == 100.0, "the score is still recorded"

    from app.models.progress import StudentTopicProgress

    progress = (
        db_session.query(StudentTopicProgress)
        .filter(StudentTopicProgress.topic_id == ctx["topic"].id)
        .first()
    )
    assert progress is None or progress.status != "completed", (
        "a fabrication-prone read must not retire chapters"
    )
