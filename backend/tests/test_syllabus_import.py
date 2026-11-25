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
