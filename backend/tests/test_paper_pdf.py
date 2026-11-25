"""Downloading a question paper as a printable PDF."""
from types import SimpleNamespace

import pymupdf
import pytest

from app.services.paper_pdf_service import (
    build_paper_pdf,
    derive_duration_minutes,
    format_duration,
    _marks_label,
)


def _question(order, number, text, marks, section=None, diagram=False):
    return SimpleNamespace(
        id=order, order=order, number=number, text=text,
        marks=marks, section=section, expects_diagram=diagram,
    )


def _paper(**overrides):
    defaults = dict(
        title="Class 6 Mathematics Mid Term",
        total_marks=20,
        duration_minutes=90,
        questions=[
            _question(1, "1", "What is the perimeter of a closed polygon?", 1, "Section A"),
            _question(2, "2", "Find the area of a 12 cm by 7 cm rectangle.", 3, "Section B"),
            _question(3, "3", "Draw a rectangle and label its sides.", 5, "Section B", diagram=True),
        ],
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


# The embedded font uses typographic ligatures, so extracted text comes back with
# "figure" as "ﬁgure". The page renders correctly; only the extraction needs undoing.
LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}


def _text_of(pdf: bytes) -> str:
    document = pymupdf.open(stream=pdf, filetype="pdf")
    text = "\n".join(page.get_text() for page in document)
    document.close()
    for ligature, plain in LIGATURES.items():
        text = text.replace(ligature, plain)
    return text


def test_the_pdf_carries_the_subject_duration_and_maximum_marks():
    text = _text_of(build_paper_pdf(_paper(), "Mathematics"))

    assert "Mathematics" in text
    assert "Class 6 Mathematics Mid Term" in text
    assert "Time Allowed:" in text and "1 hr 30 min" in text
    assert "Maximum Marks:" in text and "20" in text


def test_every_question_appears_with_its_marks():
    text = _text_of(build_paper_pdf(_paper(), "Mathematics"))

    assert "What is the perimeter of a closed polygon?" in text
    assert "[1 mark]" in text, "a one-mark question reads 'mark', not 'marks'"
    assert "[3 marks]" in text
    assert "[5 marks]" in text


def test_section_headings_are_printed():
    text = _text_of(build_paper_pdf(_paper(), "Mathematics"))
    assert "Section A" in text and "Section B" in text


def test_a_diagram_question_tells_the_student_to_draw():
    text = _text_of(build_paper_pdf(_paper(), "Mathematics"))
    assert "Draw the required figure" in text


def test_a_paper_without_a_stated_duration_prints_a_suggested_one():
    """Papers imported from a PDF never recorded a duration; a blank line would be
    worse than an honest estimate, so it is printed and labelled."""
    text = _text_of(build_paper_pdf(_paper(duration_minutes=None), "Mathematics"))

    assert "45 min" in text, "20 marks at 2 minutes a mark, rounded to a quarter hour"
    assert "(suggested)" in text, "an estimate must be marked as one"


def test_a_stated_duration_is_never_labelled_suggested():
    text = _text_of(build_paper_pdf(_paper(duration_minutes=120), "Mathematics"))
    assert "2 hours" in text
    assert "(suggested)" not in text


def test_a_paper_with_no_marks_at_all_still_renders():
    paper = _paper(total_marks=None, duration_minutes=None,
                   questions=[_question(1, "1", "Define perimeter.", None)])
    text = _text_of(build_paper_pdf(paper, "Mathematics"))

    assert "Define perimeter." in text
    assert "Not specified" in text


def test_a_paper_with_no_questions_still_produces_a_readable_page():
    text = _text_of(build_paper_pdf(_paper(questions=[]), "Mathematics"))
    assert "Mathematics" in text


def test_long_papers_flow_onto_more_pages():
    questions = [
        _question(i, str(i), f"Question number {i}. " + ("Explain in detail. " * 12), 5, "Section A")
        for i in range(1, 31)
    ]
    pdf = build_paper_pdf(_paper(questions=questions), "Mathematics")
    document = pymupdf.open(stream=pdf, filetype="pdf")
    pages = document.page_count
    document.close()

    assert pages > 1, "thirty long questions cannot fit on one page"
    assert "Question number 30." in _text_of(pdf), "nothing may be silently dropped"


def test_html_in_a_question_is_escaped_not_rendered():
    """A question containing angle brackets must print literally."""
    paper = _paper(questions=[_question(1, "1", "Is 5 < 7 and <b>x</b> > 2?", 2)])
    text = _text_of(build_paper_pdf(paper, "Mathematics"))

    assert "<b>x</b>" in text, "markup must be shown, not applied"


@pytest.mark.parametrize(
    "marks,expected",
    [(20, 45), (80, 165), (100, 180), (5, 30), (None, None), (0, None), (-4, None)],
)
def test_duration_is_derived_from_marks_within_sane_bounds(marks, expected):
    assert derive_duration_minutes(marks) == expected


@pytest.mark.parametrize(
    "minutes,expected",
    [(45, "45 min"), (60, "1 hour"), (120, "2 hours"), (90, "1 hr 30 min"), (None, "Not specified")],
)
def test_durations_read_naturally(minutes, expected):
    assert format_duration(minutes) == expected


def test_marks_labels_are_singular_where_they_should_be():
    assert _marks_label(1) == "[1 mark]"
    assert _marks_label(3) == "[3 marks]"
    assert _marks_label(2.5) == "[2.5 marks]"
    assert _marks_label(None) == ""


# ---------------- the download endpoint ----------------


@pytest.fixture
def saved_paper(client, db_session):
    """A paper owned by one student, for the endpoint tests."""
    from tests.conftest import signup
    from app.models.question_paper import PastPaperQuestion, QuestionPaper
    from app.models.student import Student
    from app.models.subject import Subject

    token = signup(client, email="pdf-download@example.com")
    student = db_session.query(Student).filter(Student.email == "pdf-download@example.com").first()
    subject = Subject(
        student_id=student.id, course="Class 6", semester=1, name="Mathematics", code="MATH"
    )
    db_session.add(subject)
    db_session.flush()

    paper = QuestionPaper(
        subject_id=subject.id, paper_type="midterm", source="generated",
        title="Class 6 Mathematics Mid Term", total_marks=20, duration_minutes=90,
    )
    db_session.add(paper)
    db_session.flush()
    db_session.add(
        PastPaperQuestion(
            paper_id=paper.id, number="1", text="Find the perimeter.", marks=20, order=1
        )
    )
    db_session.commit()
    return {"token": token, "paper": paper}


def test_downloading_a_paper_returns_a_pdf_attachment(client, saved_paper):
    ctx = saved_paper
    response = client.get(
        f"/question-papers/{ctx['paper'].id}/pdf",
        headers={"Authorization": f"Bearer {ctx['token']}"},
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["content-disposition"].endswith('.pdf"')
    assert response.content.startswith(b"%PDF"), "the body must be a real PDF"


def test_the_download_filename_comes_from_the_paper_title(client, saved_paper):
    ctx = saved_paper
    response = client.get(
        f"/question-papers/{ctx['paper'].id}/pdf",
        headers={"Authorization": f"Bearer {ctx['token']}"},
    )
    disposition = response.headers["content-disposition"]

    # Spaces and punctuation become hyphens so the file saves cleanly on any system.
    assert " " not in disposition.split("filename=")[1]


def test_another_students_paper_cannot_be_downloaded(client, saved_paper):
    """Papers are scoped to the student who owns the subject."""
    from tests.conftest import signup

    other = signup(client, email="intruder-pdf@example.com")
    response = client.get(
        f"/question-papers/{saved_paper['paper'].id}/pdf",
        headers={"Authorization": f"Bearer {other}"},
    )

    assert response.status_code in (403, 404)


def test_downloading_a_paper_that_does_not_exist_is_a_404(client, saved_paper):
    response = client.get(
        "/question-papers/999999/pdf",
        headers={"Authorization": f"Bearer {saved_paper['token']}"},
    )
    assert response.status_code == 404


def test_the_download_requires_authentication(client, saved_paper):
    response = client.get(f"/question-papers/{saved_paper['paper'].id}/pdf")
    assert response.status_code in (401, 403)
