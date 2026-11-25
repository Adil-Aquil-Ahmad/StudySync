import json
import re

from app.schemas.quiz_generation import GeneratedQuiz
from app.services.llm_service import LLMService

DEFAULT_DIFFICULTY = '- Mix "difficulty" across "easy", "medium", "hard".'


def _difficulty_instructions(slots: list[str]) -> str:
    """Pin each question to a difficulty so the model writes to the target mix chosen
    from the student's record, instead of choosing a difficulty of its own."""
    counts = {level: slots.count(level) for level in ("easy", "medium", "hard")}
    lines = [
        f'- Difficulty is REQUIRED, not optional: exactly {counts["easy"]} easy, '
        f'{counts["medium"]} medium and {counts["hard"]} hard. Write them in this order and set '
        '"difficulty" on each to match:'
    ]
    lines += [f"    Question {i}: {level}" for i, level in enumerate(slots, start=1)]
    lines.append(
        "  easy = recall or a one-step application; medium = two or three steps or comparing ideas; "
        "hard = multi-step reasoning, edge cases or combining concepts."
    )
    return "\n".join(lines)

GENERATION_PROMPT = """You are writing a {count}-question quiz for a student studying the topic below. Base every
question strictly on this topic - do not ask about unrelated material.

TOPIC: {title}
DESCRIPTION: {description}

Write exactly {count} questions with a mix of types and difficulties:
- About half "mcq" (multiple choice): include an "options" list of 4 plausible strings, and "correct_answer"
  must be one of those strings, worded exactly as in "options".
- A couple "numerical": a question with a single numeric answer, "correct_answer" is that number as a
  string, and "tolerance" is the acceptable margin of error (0 for an exact integer answer).
- A couple "short_answer": a question requiring a brief written explanation; set "correct_answer" to a
  concise model answer (used as a reference, not exact-matched) and "tolerance" to null.
{difficulty_instructions}

Return STRICT JSON only, no markdown fences, no commentary, matching exactly this shape:
{{
  "questions": [
    {{
      "text": "string",
      "type": "mcq" | "numerical" | "short_answer",
      "options": ["string", "string", "string", "string"] | null,
      "correct_answer": "string",
      "tolerance": number | null,
      "difficulty": "easy" | "medium" | "hard"
    }}
  ]
}}"""


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


def generate_quiz_questions(
    llm: LLMService, topic_title: str, topic_description: str, difficulty_slots: list[str] | None = None
) -> GeneratedQuiz:
    from app.core.config import get_settings

    # Shorter quizzes on CPU: every question is output tokens, and output tokens
    # are seconds the student spends waiting.
    count = len(difficulty_slots) if difficulty_slots else get_settings().quiz_question_count
    prompt = GENERATION_PROMPT.format(
        count=count,
        title=topic_title,
        description=topic_description or "No description given.",
        difficulty_instructions=_difficulty_instructions(difficulty_slots) if difficulty_slots else DEFAULT_DIFFICULTY,
    )
    raw = llm.generate(prompt, "You are an exam-writing assistant for a university course.")
    cleaned = _strip_code_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the generated quiz as JSON: {exc}") from exc
    quiz = GeneratedQuiz.model_validate(data)
    for question in quiz.questions:
        question.difficulty = (question.difficulty or "medium").strip().lower()
    return quiz
