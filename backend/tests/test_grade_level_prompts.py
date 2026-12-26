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
