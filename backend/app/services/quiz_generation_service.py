import json
import re

from app.schemas.quiz_generation import GeneratedQuiz
from app.services.llm_service import LLMService

GENERATION_PROMPT = """You are writing a 10-question quiz for a student studying the topic below. Base every
question strictly on this topic - do not ask about unrelated material.

TOPIC: {title}
DESCRIPTION: {description}

Write exactly 10 questions with a mix of types and difficulties:
- About half "mcq" (multiple choice): include an "options" list of 4 plausible strings, and "correct_answer"
  must be one of those strings, worded exactly as in "options".
- A couple "numerical": a question with a single numeric answer, "correct_answer" is that number as a
  string, and "tolerance" is the acceptable margin of error (0 for an exact integer answer).
- A couple "short_answer": a question requiring a brief written explanation; set "correct_answer" to a
  concise model answer (used as a reference, not exact-matched) and "tolerance" to null.
- Mix "difficulty" across "easy", "medium", "hard".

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


def generate_quiz_questions(llm: LLMService, topic_title: str, topic_description: str) -> GeneratedQuiz:
    prompt = GENERATION_PROMPT.format(title=topic_title, description=topic_description or "No description given.")
    raw = llm.generate(prompt, "You are an exam-writing assistant for a university course.")
    cleaned = _strip_code_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the generated quiz as JSON: {exc}") from exc
    return GeneratedQuiz.model_validate(data)
