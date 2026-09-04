import json
import re

from app.schemas.syllabus_import import ExtractedSyllabus
from app.services.llm_service import LLMService

EXTRACTION_PROMPT = """You are extracting a structured course syllabus from the attached document (PDF or image).

Instructions:
1. Identify the subject/course name from the document (usually a title near the top). Also propose a
   short subject code (2-6 uppercase letters/numbers, e.g. "NLP", "DBMS", "OS").
2. Identify the syllabus's module/unit structure (e.g. "Module I", "Unit 1", "Chapter 1"). Handle spelling
   variations or typos in module labels (e.g. "Modulo II" means "Module II").
3. The source text for a module is often a dense, comma-separated run of many granular concepts. Do NOT
   create one topic per concept, and do NOT create a single giant topic for the whole module. Instead,
   cluster the concepts into 3-6 coherent topics a student could reasonably study and be quizzed on as a
   unit. Give each topic a short, clear title (not a list of keywords) and a one-sentence description
   naming the key concepts it covers.
4. Preserve the original module order and the order of topics within each module.

Return STRICT JSON only - no markdown code fences, no commentary - matching exactly this shape:
{
  "subject_name": "string",
  "subject_code": "string",
  "modules": [
    {
      "module_name": "string",
      "topics": [
        {"title": "string", "description": "string"}
      ]
    }
  ]
}"""


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


def extract_syllabus_from_file(llm: LLMService, file_bytes: bytes, mime_type: str) -> ExtractedSyllabus:
    raw = llm.extract_document(EXTRACTION_PROMPT, file_bytes, mime_type)
    cleaned = _strip_code_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the syllabus extraction as JSON: {exc}") from exc
    return ExtractedSyllabus.model_validate(data)
