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

DEFAULT_TYPE_MIX = """- About half "mcq" (multiple choice): include an "options" list of 4 plausible strings, and "correct_answer"
  must be one of those strings, worded exactly as in "options".
- Up to two "numerical": only where the chapter itself works with numbers (measurements, counts, readings,
  simple calculations it teaches). "correct_answer" is that number as a string, and "tolerance" is the
  acceptable margin of error (0 for an exact integer answer). If the chapter has no real numerical work,
  write "mcq" questions instead - never invent a formula to make a numerical question.
- A couple "short_answer": a question requiring a brief written explanation; set "correct_answer" to a
  concise model answer (used as a reference, not exact-matched) and "tolerance" to null.
"""

# The end-of-day test: a short exam paper, mostly written answers, about 30-40 minutes.
PAPER_TYPE_MIX = """This is an end-of-day TEST PAPER, not a quick quiz. It must be tough and take a student who
studied properly at least 30 minutes to answer in full.
- Section A, about a quarter of the questions, "mcq": each needs reasoning or applying the idea, not
  recalling a word. Give an "options" list of 4 plausible strings; "correct_answer" is one of them verbatim.
- Up to two "numerical", only where the chapter itself works with numbers; "tolerance" is the margin.
- Everything else "short_answer", written like exam questions: explain why, compare, give reasons with
  examples, apply the idea to a new situation, describe a process step by step. Each needs 3-6 sentences.
  "correct_answer" is a full model answer listing every key point a marker should look for.
- No question may be answerable from general knowledge alone: each must need this chapter.
"""

GENERATION_PROMPT = """You are writing a {count}-question quiz for {audience} studying the chapter below. Base every
question strictly on this chapter - do not ask about unrelated material.

CHAPTER: {title}
DESCRIPTION: {description}
{content_block}
Level:
{level_rules}

Write exactly {count} questions with a mix of types and difficulties:
{type_mix}- Every "correct_answer" must be supported by the chapter text. Double-check any number you give.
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


# How much chapter text goes into the prompt. A whole chapter (up to ~35k characters) is
# too much for the free-tier fallback models, so the excerpt is sampled from across it.
CONTENT_SAMPLE_CHARS = 8000
CONTENT_SAMPLE_WINDOWS = 4


def sample_chapter_text(content: str | None, budget: int = CONTENT_SAMPLE_CHARS) -> str:
    """Evenly spaced windows from the chapter, so questions cover the whole chapter and
    not just its opening story."""
    text = (content or "").strip()
    if len(text) <= budget:
        return text
    window = budget // CONTENT_SAMPLE_WINDOWS
    step = (len(text) - window) / (CONTENT_SAMPLE_WINDOWS - 1)
    parts = [text[round(i * step): round(i * step) + window].strip() for i in range(CONTENT_SAMPLE_WINDOWS)]
    return "\n[...]\n".join(parts)


def generate_quiz_questions(
    llm: LLMService,
    topic_title: str,
    topic_description: str,
    difficulty_slots: list[str] | None = None,
    *,
    content: str | None = None,
    audience: str = "a student",
    type_mix: str | None = None,
) -> GeneratedQuiz:
    from app.services.audience import level_rules
    from app.core.config import get_settings

    # Shorter quizzes on CPU: every question is output tokens, and output tokens
    # are seconds the student spends waiting.
    count = len(difficulty_slots) if difficulty_slots else get_settings().quiz_question_count
    excerpt = sample_chapter_text(content)
    prompt = GENERATION_PROMPT.format(
        count=count,
        title=topic_title,
        description=topic_description or "No description given.",
        audience=audience,
        level_rules=level_rules(audience),
        content_block=(
            f"\nCHAPTER TEXT (from the student's textbook - write questions answerable from this):\n{excerpt}\n"
            if excerpt
            else ""
        ),
        difficulty_instructions=_difficulty_instructions(difficulty_slots) if difficulty_slots else DEFAULT_DIFFICULTY,
        type_mix=type_mix or DEFAULT_TYPE_MIX,
    )
    raw = llm.generate(prompt, f"You are an experienced teacher writing a quiz for {audience}.")
    cleaned = _strip_code_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the generated quiz as JSON: {exc}") from exc
    quiz = GeneratedQuiz.model_validate(data)
    for question in quiz.questions:
        question.difficulty = (question.difficulty or "medium").strip().lower()
    return quiz
