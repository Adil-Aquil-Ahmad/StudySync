import json
import re

from app.schemas.syllabus_import import ExtractedModule, ExtractedSyllabus, ExtractedTopic
from app.services.document_extraction_service import (
    extract_pdf,
    guess_subject_name,
    parse_syllabus_modules,
    topics_from_module_lines,
)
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


def _subject_code_from(name: str) -> str:
    """A short code from the subject name, e.g. "Computer Networks" -> "CN"."""
    words = [w for w in re.findall(r"[A-Za-z]+", name) if len(w) > 2]
    if not words:
        return "SUB"
    if len(words) == 1:
        return words[0][:4].upper()
    return "".join(w[0] for w in words[:4]).upper()


def extract_syllabus_from_file(llm: LLMService, file_bytes: bytes, mime_type: str) -> ExtractedSyllabus:
    """Read a syllabus into subject, modules and topics.

    A digital PDF carries its module headings as real text, so the structure is parsed
    rather than inferred - no model call and no vision needed. Scans still go to the
    model, which is the only thing that can read them.

    The student reviews and edits the result before it is saved, so a parse that splits
    topics more finely than a model would is corrected in one screen.
    """
    if mime_type == "application/pdf":
        extraction = extract_pdf(file_bytes)
        if extraction.has_text_layer:
            modules = parse_syllabus_modules(extraction.page_texts)
            built = [
                ExtractedModule(
                    module_name=module["module_name"],
                    topics=[ExtractedTopic(title=t) for t in topics_from_module_lines(module["lines"])],
                )
                for module in modules
            ]
            built = [m for m in built if m.topics]
            if built:
                name = guess_subject_name(extraction.page_texts) or "Imported Syllabus"
                return ExtractedSyllabus(
                    subject_name=name,
                    subject_code=_subject_code_from(name),
                    modules=built,
                )

    raw = llm.extract_document(EXTRACTION_PROMPT, file_bytes, mime_type)
    cleaned = _strip_code_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Could not parse the syllabus extraction as JSON: {exc}") from exc
    return ExtractedSyllabus.model_validate(data)
