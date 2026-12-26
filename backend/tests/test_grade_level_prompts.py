"""Generated questions must be written for the student's class and from their textbook."""

import json

from app.services.audience import level_rules
from app.services.quiz_generation_service import generate_quiz_questions, sample_chapter_text


class CapturingLLM:
    def __init__(self):
        self.prompt = ""
        self.context = ""

    def generate(self, prompt, context, temperature=None):
        self.prompt, self.context = prompt, context
        return json.dumps(
            {
                "questions": [
                    {"text": "Q", "type": "mcq", "options": ["a", "b", "c", "d"], "correct_answer": "a",
                     "tolerance": None, "difficulty": "easy"}
                ]
            }
        )


def test_quiz_prompt_carries_class_level_and_chapter_text():
    llm = CapturingLLM()
    generate_quiz_questions(
        llm, "Exploring Magnets", "", ["easy"],
        content="A magnet has two poles. Lodestone is a natural magnet.",
        audience="a Class 6 school student",
    )
    assert "a Class 6 school student" in llm.prompt
    assert "Lodestone is a natural magnet." in llm.prompt
    assert "higher classes" in llm.prompt
    assert "university" not in llm.context
    assert "Class 6" in llm.context


def test_quiz_prompt_without_content_still_works():
    llm = CapturingLLM()
    generate_quiz_questions(llm, "Deadlocks", "OS topic", ["easy"])
    assert "CHAPTER TEXT" not in llm.prompt


def test_long_chapter_is_sampled_from_start_middle_and_end():
    text = "START " + ("x" * 20000) + " MIDDLE " + ("y" * 20000) + " END"
    sample = sample_chapter_text(text, budget=4000)
    assert len(sample) < 4100
    assert sample.startswith("START")
    assert sample.rstrip().endswith("END")


def test_short_chapter_is_kept_whole():
    assert sample_chapter_text("short text") == "short text"


def test_school_and_university_rules_differ():
    assert "NCERT" in level_rules("a Class 6 school student")
    assert "NCERT" not in level_rules("a university student taking B.Tech CSE")


# ---------------------------------------------------------------- material for a topic

from types import SimpleNamespace

from app.services import rag_service


def test_topic_with_its_own_text_uses_it(monkeypatch):
    monkeypatch.setattr(rag_service, "retrieve", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no retrieval")))
    topic = SimpleNamespace(id=1, title="Magnets", description=None, content="Chapter text here.")
    assert rag_service.material_for_topic(None, 1, topic) == "Chapter text here."


def test_syllabus_topic_without_text_pulls_uploaded_material(monkeypatch):
    calls = {}

    def fake_retrieve(db, student_id, query, k=None, **kw):
        calls["query"] = query
        return [
            SimpleNamespace(title="OS notes.pdf", text="A deadlock needs  mutual exclusion."),
            SimpleNamespace(title="Midterm 2025", text="Q3: Explain the four Coffman conditions."),
        ]

    monkeypatch.setattr(rag_service, "retrieve", fake_retrieve)
    topic = SimpleNamespace(id=2, title="Deadlocks", description="Unit 3", content=None)
    material = rag_service.material_for_topic(None, 7, topic)
    assert calls["query"] == "Deadlocks Unit 3"
    assert "[From OS notes.pdf] A deadlock needs mutual exclusion." in material
    assert "Coffman" in material


def test_material_respects_budget(monkeypatch):
    monkeypatch.setattr(
        rag_service, "retrieve",
        lambda *a, **k: [SimpleNamespace(title="Book", text="x" * 3000) for _ in range(5)],
    )
    topic = SimpleNamespace(id=3, title="T", description=None, content="")
    assert len(rag_service.material_for_topic(None, 1, topic, budget=7000)) <= 7000


def test_retrieval_failure_falls_back_to_empty(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("index down")

    monkeypatch.setattr(rag_service, "retrieve", boom)
    topic = SimpleNamespace(id=4, title="T", description=None, content=None)
    assert rag_service.material_for_topic(None, 1, topic) == ""
