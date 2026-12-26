import json

import pytest

from app.schemas.syllabus_import import ExtractedSyllabus
from app.services.llm_service import LLMService
from app.services.syllabus_import_service import extract_syllabus_from_file
from tests.conftest import signup

SAMPLE_EXTRACTION = {
    "subject_name": "Natural Language Processing",
    "subject_code": "NLP",
    "modules": [
        {
            "module_name": "Module I",
            "topics": [
                {"title": "Introduction to NLP", "description": "Need, applications, challenges."},
                {"title": "Text Preprocessing", "description": "Tokenization, stemming, lemmatization."},
            ],
        },
        {
            "module_name": "Module II",
            "topics": [{"title": "Word Embeddings", "description": "Word2Vec, GloVe."}],
        },
    ],
}


class StubLLMService(LLMService):
    def __init__(self, response_text: str):
        self.response_text = response_text
        self.received_prompt = None
        self.received_mime_type = None

    def generate(self, prompt: str, context: str, **kwargs) -> str:
        raise NotImplementedError

    def chat(self, messages, context: str) -> str:
        raise NotImplementedError

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        self.received_prompt = prompt
        self.received_mime_type = mime_type
        return self.response_text


def test_extract_syllabus_parses_clean_json():
    llm = StubLLMService(json.dumps(SAMPLE_EXTRACTION))
    result = extract_syllabus_from_file(llm, b"fake-pdf-bytes", "application/pdf")
    assert isinstance(result, ExtractedSyllabus)
    assert result.subject_name == "Natural Language Processing"
    assert len(result.modules) == 2
    assert llm.received_mime_type == "application/pdf"


def test_extract_syllabus_strips_markdown_code_fences():
    fenced = f"```json\n{json.dumps(SAMPLE_EXTRACTION)}\n```"
    llm = StubLLMService(fenced)
    result = extract_syllabus_from_file(llm, b"fake-image-bytes", "image/png")
    assert result.subject_code == "NLP"


def test_extract_syllabus_raises_clear_error_on_invalid_json():
    llm = StubLLMService("not valid json at all")
    with pytest.raises(ValueError, match="Could not parse"):
        extract_syllabus_from_file(llm, b"bytes", "application/pdf")


def test_preview_route_returns_extracted_structure(client, monkeypatch):
    stub = StubLLMService(json.dumps(SAMPLE_EXTRACTION))
    monkeypatch.setattr("app.api.routes.syllabus_import.get_llm_service", lambda: stub)

    token = signup(client)
    response = client.post(
        "/syllabus/import/preview",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("syllabus.pdf", b"fake-bytes", "application/pdf")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["subject_code"] == "NLP"
    assert len(body["modules"]) == 2


def test_preview_route_rejects_unsupported_file_type(client):
    token = signup(client)
    response = client.post(
        "/syllabus/import/preview",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": ("syllabus.txt", b"plain text", "text/plain")},
    )
    assert response.status_code == 415


def test_confirm_route_creates_subject_and_topics(client, db_session):
    token = signup(client)
    payload = SAMPLE_EXTRACTION

    response = client.post(
        "/syllabus/import/confirm", headers={"Authorization": f"Bearer {token}"}, json=payload
    )
    assert response.status_code == 201
    body = response.json()
    assert body["topics_created"] == 3

    from app.models.subject import Subject
    from app.models.syllabus_topic import SyllabusTopic

    subject = db_session.query(Subject).filter(Subject.code == "NLP").first()
    assert subject is not None
    assert subject.name == "Natural Language Processing"

    topics = db_session.query(SyllabusTopic).filter(SyllabusTopic.subject_id == subject.id).all()
    assert len(topics) == 3
    assert {t.module for t in topics} == {"Module I", "Module II"}


def test_confirm_route_reuses_existing_subject_on_second_import(client, db_session):
    token = signup(client)
    headers = {"Authorization": f"Bearer {token}"}

    client.post("/syllabus/import/confirm", headers=headers, json=SAMPLE_EXTRACTION)
    second_payload = {
        "subject_name": "Natural Language Processing",
        "subject_code": "NLP",
        "modules": [
            {"module_name": "Module III", "topics": [{"title": "Transformers", "description": "BERT, GPT."}]}
        ],
    }
    response = client.post("/syllabus/import/confirm", headers=headers, json=second_payload)
    assert response.status_code == 201

    from app.models.subject import Subject

    subjects = db_session.query(Subject).filter(Subject.code == "NLP").all()
    assert len(subjects) == 1  # reused, not duplicated
    assert len(subjects[0].topics) == 4  # 3 from first import + 1 from second


# ---------------- a whole textbook uploaded as the syllabus ----------------

def _textbook_pdf(pages_per_chapter: int = 14) -> bytes:
    """A 3-chapter, 42+ page book with a preface, numbered sections, a wrapped heading
    and a caption under a heading - the cases that broke the syllabus parser."""
    import pymupdf

    doc = pymupdf.open()
    front = doc.new_page()
    front.insert_text((72, 72), "Textbook of Science for Grade 6", fontsize=20)
    preface = doc.new_page()
    preface.insert_text((72, 72), "Foreword\nChapter 1, titled 'Magnets', provides a\nholistic view of science.")
    chapters = [
        ("Exploring Magnets", ["1.1 Poles of Magnet", "1.2 How to Test Different Materials", "of a Magnet?"]),
        ("Measuring Length", ["2.1 Standard Units", "2.2 Our Solar System", "The Sun"]),
        ("Water", ["3.1 States of Water", "3.2 Cooling Effect"]),
    ]
    toc = []
    for number, (title, lines) in enumerate(chapters, start=1):
        first = doc.new_page()
        first.insert_text((72, 60), title, fontsize=24)
        first.insert_text((72, 120), "\n".join(lines + ["Body text that runs the full width of the page here."]))
        toc.append([1, title, doc.page_count])
        for _ in range(pages_per_chapter - 1):
            # Enough text per page that the book reads as digital, not as a scan.
            filler = "\n".join(f"Paragraph {k} of chapter {number} explains the idea further." for k in range(12))
            doc.new_page().insert_text((72, 72), filler)
    doc.set_toc(toc)
    data = doc.tobytes()
    doc.close()
    return data


def test_textbook_becomes_chapters_with_their_sections():
    result = extract_syllabus_from_file(None, _textbook_pdf(), "application/pdf")

    assert [m.module_name for m in result.modules] == [
        "Chapter 1: Exploring Magnets", "Chapter 2: Measuring Length", "Chapter 3: Water",
    ]
    topics = {m.module_name: [t.title for t in m.topics] for m in result.modules}
    assert topics["Chapter 1: Exploring Magnets"] == [
        "Poles of Magnet", "How to Test Different Materials of a Magnet?",  # wrapped heading joined
    ]
    assert topics["Chapter 2: Measuring Length"] == ["Standard Units", "Our Solar System"]  # caption left out
    assert result.subject_code == "SCI"
    assert not any("Foreword" in m.module_name or "titled" in m.module_name for m in result.modules)


def test_short_document_still_uses_the_syllabus_parser():
    from app.services import syllabus_import_service as service

    # Under the textbook page count, the book path must not even be tried.
    assert service._syllabus_from_textbook(_textbook_pdf(pages_per_chapter=2), ["page"] * 8) is None
