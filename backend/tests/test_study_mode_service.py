import pytest

from app.services.llm_service import LLMService
from app.services.study_mode_service import (
    build_explain_context,
    build_explain_prompt,
    explain_selection,
    extract_pages,
)


class StubLLMService(LLMService):
    def __init__(self, extract_response: str = "", chat_response: str = ""):
        self.extract_response = extract_response
        self.chat_response = chat_response
        self.received_messages = None

    def generate(self, prompt: str, context: str, **kwargs) -> str:
        raise NotImplementedError

    def chat(self, messages, context: str) -> str:
        self.received_messages = messages
        return self.chat_response

    def evaluate_answer(self, question: str, student_answer: str) -> dict:
        raise NotImplementedError

    def extract_document(self, prompt: str, file_bytes: bytes, mime_type: str) -> str:
        return self.extract_response


def test_extract_pages_splits_on_page_markers():
    raw = "=== PAGE 1 ===\nFirst page text.\n=== PAGE 2 ===\nSecond page text."
    llm = StubLLMService(extract_response=raw)
    pages = extract_pages(llm, b"bytes", "application/pdf")
    assert pages == ["First page text.", "Second page text."]


def test_extract_pages_raises_when_nothing_extracted():
    llm = StubLLMService(extract_response="   ")
    with pytest.raises(ValueError, match="Could not extract"):
        extract_pages(llm, b"bytes", "application/pdf")


def test_build_explain_context_uses_full_document_when_small():
    pages = [f"Page {i} text" for i in range(1, 4)]  # 3 pages, below threshold
    context = build_explain_context(pages, page_number=1)
    assert "Page 1:" in context
    assert "Page 2:" in context
    assert "Page 3:" in context


def test_build_explain_context_uses_adjacent_pages_only_when_large():
    pages = [f"Page {i} text" for i in range(1, 11)]  # 10 pages, above threshold
    context = build_explain_context(pages, page_number=5)
    assert "Page 4:" in context
    assert "Page 5:" in context
    assert "Page 6:" in context
    assert "Page 1:" not in context
    assert "Page 10:" not in context


def test_build_explain_prompt_first_call_includes_document_context():
    pages = ["Some page text about mitochondria."]
    prompt = build_explain_prompt(pages, page_number=1, selected_text="mitochondria", question=None)
    assert "DOCUMENT CONTEXT" in prompt
    assert "mitochondria" in prompt


def test_build_explain_prompt_follow_up_omits_document_context_dump():
    pages = ["Some page text."]
    prompt = build_explain_prompt(pages, page_number=1, selected_text="ATP", question="Why does that matter?")
    assert "DOCUMENT CONTEXT" not in prompt
    assert "Why does that matter?" in prompt


def test_explain_selection_passes_conversation_history_to_chat():
    llm = StubLLMService(chat_response="It matters because...")
    prior_conversation = [
        {"role": "user", "content": "earlier prompt"},
        {"role": "assistant", "content": "earlier answer"},
    ]
    answer, prompt_used = explain_selection(
        llm, ["page text"], 1, "ATP", "Why does that matter?", prior_conversation
    )
    assert answer == "It matters because..."
    assert llm.received_messages[0] == prior_conversation[0]
    assert llm.received_messages[1] == prior_conversation[1]
    assert llm.received_messages[2]["content"] == prompt_used
