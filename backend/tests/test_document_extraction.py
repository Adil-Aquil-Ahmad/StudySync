"""Deterministic extraction. These run with no model and no network."""
import pymupdf
import pytest

from app.services.document_extraction_service import (
    extract_pdf,
    parse_question_paper,
    parse_syllabus_modules,
)


def _pdf(pages: list[str], with_image: bool = False) -> bytes:
    doc = pymupdf.open()
    for body in pages:
        page = doc.new_page()
        y = 60
        for line in body.splitlines():
            page.insert_text((60, y), line, fontsize=11)
            y += 16
        if with_image:
            # A 1x1 pixmap stands in for a diagram on the page.
            pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 1, 1))
            page.insert_image(pymupdf.Rect(400, 60, 440, 100), pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


PAPER = """Section A (1 Mark Questions)
1. What is a line segment? [1]
2. Define a ray. [1]
3. Name the point of intersection. [1]
Section B (3 Marks Questions)
4. Explain the difference between a line and a ray. (3 marks)
5. Draw a rectangle ABCD with AB = 8 cm. (3 marks)
"""


def test_a_digital_pdf_is_read_without_a_model():
    extraction = extract_pdf(_pdf([PAPER]))
    assert extraction.has_text_layer is True
    assert "line segment" in extraction.page_texts[0]


def test_a_scan_is_detected_so_the_caller_can_fall_back():
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page()
    data = doc.tobytes()
    doc.close()

    extraction = extract_pdf(data)
    assert extraction.has_text_layer is False


def test_a_corrupt_file_returns_empty_rather_than_raising():
    extraction = extract_pdf(b"not a pdf at all")
    assert extraction.pages == []
    assert extraction.has_text_layer is False


def test_figures_are_kept_even_when_the_text_reads_fine():
    """A maths page is often text plus a diagram; the diagram still needs vision."""
    extraction = extract_pdf(_pdf([PAPER], with_image=True))
    assert extraction.has_text_layer is True
    assert extraction.pages_with_figures == [1], "the figure must not be discarded"


# ---------------- question papers ----------------


def test_questions_numbers_marks_and_sections_are_recovered():
    questions = parse_question_paper([PAPER])
    assert [q["number"] for q in questions] == ["1", "2", "3", "4", "5"]
    assert questions[0]["marks"] == 1
    assert questions[3]["marks"] == 3
    assert "Section A" in questions[0]["section"]
    assert "Section B" in questions[3]["section"]


def test_the_marks_annotation_is_stripped_from_the_question_text():
    questions = parse_question_paper([PAPER])
    assert "[1]" not in questions[0]["text"]
    assert "marks" not in questions[3]["text"].lower()


def test_a_wrapped_question_keeps_its_continuation_lines():
    pages = [
        "1. Explain why mathematicians search\n"
        "for patterns and not only for answers. [3]\n"
        "2. Define a ray. [1]\n"
        "3. Define a point. [1]\n"
    ]
    questions = parse_question_paper(pages)
    assert "not only for answers" in questions[0]["text"]
    assert questions[0]["marks"] == 3


def test_ordinary_prose_is_not_mistaken_for_a_paper():
    """Two numbered lines in a textbook must not become a question paper."""
    assert parse_question_paper(["1. Introduction\nSome prose here.\n2. Method\nMore prose."]) == []


# ---------------- syllabus ----------------


def test_syllabus_modules_are_grouped_under_their_headings():
    modules = parse_syllabus_modules([
        "Module 1: Introduction\nSets and relations\nFunctions\n"
        "Unit II Algebra\nMatrices\nDeterminants\n"
    ])
    assert len(modules) == 2
    assert modules[0]["module_name"].startswith("Module 1")
    assert "Sets and relations" in modules[0]["lines"]
    assert modules[1]["module_name"].startswith("Unit II")


def test_a_document_with_no_modules_yields_nothing():
    assert parse_syllabus_modules(["Just some prose with no headings at all."]) == []


# ---------------- the routes must not call the model for digital PDFs ----------------


class ExplodingLLM:
    """Any use is a failure: a text-layer PDF must never reach the model."""

    def extract_document(self, *args, **kwargs):
        raise AssertionError("the model was called for a PDF that has a text layer")

    def generate(self, *args, **kwargs):
        raise AssertionError("the model was called for a PDF that has a text layer")


def test_study_mode_reads_a_digital_pdf_without_the_model():
    from app.services.study_mode_service import extract_pages

    pages = extract_pages(ExplodingLLM(), _pdf(["Page one text here.", "Page two text here."]), "application/pdf")
    assert len(pages) == 2
    assert "Page one" in pages[0]


def test_study_mode_falls_back_to_the_model_for_a_scan():
    from app.services.study_mode_service import extract_pages

    class StubLLM:
        def extract_document(self, prompt, file_bytes, mime_type):
            return "=== PAGE 1 ===\nscanned text"

    doc = pymupdf.open()
    doc.new_page()
    scan = doc.tobytes()
    doc.close()

    pages = extract_pages(StubLLM(), scan, "application/pdf")
    assert pages == ["scanned text"]


def test_paper_extraction_parses_a_digital_paper_without_the_model():
    from app.services.question_paper_service import extract_question_paper_from_file

    parsed = extract_question_paper_from_file(ExplodingLLM(), _pdf([PAPER]), "application/pdf", "midterm")
    assert len(parsed.questions) == 5
    assert parsed.questions[0].number == "1"
    assert parsed.questions[3].marks == 3
    assert parsed.total_marks == 9, "1+1+1+3+3 when every question shows its marks"


def test_paper_total_is_omitted_when_some_marks_are_missing():
    from app.services.question_paper_service import extract_question_paper_from_file

    pages = ["1. First question [2]\n2. Second question\n3. Third question [4]\n"]
    parsed = extract_question_paper_from_file(ExplodingLLM(), _pdf(pages), "application/pdf", "midterm")
    assert parsed.total_marks is None, "a partial sum would be misleading"


# ---------------- syllabus import ----------------

SYLLABUS_PDF = """Computer Networks
Module 1: Physical Layer
Signals and transmission media
Encoding and modulation
Module 2: Data Link Layer
Framing, error detection, flow control
"""


def test_a_digital_syllabus_is_parsed_without_the_model():
    from app.services.syllabus_import_service import extract_syllabus_from_file

    result = extract_syllabus_from_file(ExplodingLLM(), _pdf([SYLLABUS_PDF]), "application/pdf")
    assert result.subject_name == "Computer Networks"
    assert result.subject_code == "CN"
    assert [m.module_name for m in result.modules] == ["Module 1: Physical Layer", "Module 2: Data Link Layer"]
    assert "Signals and transmission media" in [t.title for t in result.modules[0].topics]


def test_a_single_dense_line_is_split_into_topics():
    from app.services.document_extraction_service import topics_from_module_lines

    topics = topics_from_module_lines(["Framing, error detection, flow control, sliding window"])
    assert topics == ["Framing", "error detection", "flow control", "sliding window"]


def test_separate_lines_are_kept_as_written():
    from app.services.document_extraction_service import topics_from_module_lines

    topics = topics_from_module_lines(["Signals and media", "Encoding and modulation"])
    assert topics == ["Signals and media", "Encoding and modulation"]


def test_duplicate_topics_are_removed():
    from app.services.document_extraction_service import topics_from_module_lines

    assert topics_from_module_lines(["Framing", "framing", "Encoding"]) == ["Framing", "Encoding"]


def test_a_scanned_syllabus_still_goes_to_the_model():
    from app.services.syllabus_import_service import extract_syllabus_from_file

    class StubLLM:
        def extract_document(self, prompt, file_bytes, mime_type):
            import json
            return json.dumps({
                "subject_name": "Scanned Subject", "subject_code": "SS",
                "modules": [{"module_name": "Module 1", "topics": [{"title": "T", "description": ""}]}],
            })

    doc = pymupdf.open()
    doc.new_page()
    scan = doc.tobytes()
    doc.close()

    result = extract_syllabus_from_file(StubLLM(), scan, "application/pdf")
    assert result.subject_name == "Scanned Subject"
