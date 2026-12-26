import json
import re

from app.models.question_paper import QuestionPaper
from app.models.subject import Subject
from app.schemas.question_paper import ParsedPaperQuestion, ParsedQuestionPaper, QuestionPaperBlueprint
from app.services.document_extraction_service import extract_pdf, parse_question_paper
from app.services.llm_service import LLMService

EXTRACTION_PROMPT_TEMPLATE = """You are extracting a structured question paper from the attached document (PDF or image).
This is a {paper_type_label} exam paper.

Instructions:
1. Propose a short title for this paper, e.g. "{paper_type_label} - <subject/topic hint from the document>".
2. List every question in the paper, in order. For each question capture:
   - "number": the question's label exactly as printed (e.g. "1", "2a", "Q3", "5(b)").
   - "text": the full question text.
   - "marks": the marks allotted to it, as a number, if printed (null if not shown).
   - "section": the section/part name it belongs to, if the paper is divided into sections (e.g. "Section A"),
     otherwise null.
3. If sub-parts of a question share one mark total shown only once, split it across the sub-parts only if each
   sub-part's own marks are separately printed; otherwise keep it as one question entry.
4. Compute "total_marks" as the sum of all question marks if they're printed, otherwise null.


Every question must carry its own answer key, because the answer key is what the marking
step grades against:
   - "expected_answer": the full correct answer, worked through as a student should write
     it. For a calculation, show the steps and the final value with units.
   - "marking_points": the separately credit-worthy points, one per line, each prefixed
     with the marks it earns, e.g. "1 - states the formula" / "2 - substitutes correctly".
     The marks across these points must add up to the question's marks.

Return STRICT JSON only - no markdown code fences, no commentary - matching exactly this shape:
{{
  "title": "string",
  "total_marks": number | null,
  "questions": [
    {{"number": "string", "text": "string", "marks": number | null, "section": "string" | null,
      "expected_answer": "string", "marking_points": "string"}}
  ]
}}"""

GENERATION_PROMPT_TEMPLATE = """You are writing a brand-new {paper_type_label} exam paper for the subject "{subject_name}",
matching the structure and style of the past papers shown below for this exact subject and exam type. Do NOT
reuse the past questions verbatim - write new questions that test the same topics at a similar depth and
marks-weighting, following the same section layout and question count.

SYLLABUS TOPICS FOR THIS SUBJECT:
{topics_block}

PAST PAPERS FOR REFERENCE (pattern only - do not copy questions):
{past_papers_block}


Every question must carry its own answer key, because the answer key is what the marking
step grades against:
   - "expected_answer": the full correct answer, worked through as a student should write
     it. For a calculation, show the steps and the final value with units.
   - "marking_points": the separately credit-worthy points, one per line, each prefixed
     with the marks it earns, e.g. "1 - states the formula" / "2 - substitutes correctly".
     The marks across these points must add up to the question's marks.

Return STRICT JSON only - no markdown code fences, no commentary - matching exactly this shape:
{{
  "title": "string",
  "total_marks": number | null,
  "questions": [
    {{"number": "string", "text": "string", "marks": number | null, "section": "string" | null,
      "expected_answer": "string", "marking_points": "string"}}
  ]
}}"""

PAPER_TYPE_LABELS = {
    "midterm": "Mid Term",
    "endterm": "End Term",
    "unit_test": "Unit Test",
    "half_yearly": "Half Yearly",
    "annual": "Annual",
    "practice": "Practice",
}


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    if match:
        return match.group(1)
    return text


def _parse_json_response(raw: str, error_prefix: str) -> ParsedQuestionPaper:
    cleaned = _strip_code_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{error_prefix}: {exc}") from exc
    return ParsedQuestionPaper.model_validate(data)


def extract_question_paper_from_file(llm: LLMService, file_bytes: bytes, mime_type: str, paper_type: str) -> ParsedQuestionPaper:
    """Pull a paper's questions out of an upload.

    A typed paper carries its numbering and marks as real text, so it is parsed rather
    than inferred. The model handles scans and layouts the parser does not recognise.
    """
    if mime_type == "application/pdf":
        extraction = extract_pdf(file_bytes)
        if extraction.has_text_layer:
            parsed = parse_question_paper(extraction.page_texts)
            if parsed:
                total = sum(q["marks"] for q in parsed if q["marks"] is not None)
                return ParsedQuestionPaper(
                    title=f"{PAPER_TYPE_LABELS[paper_type]} Paper",
                    # Only report a total when every question showed its marks;
                    # a partial sum is worse than none.
                    total_marks=total if all(q["marks"] is not None for q in parsed) else None,
                    questions=[ParsedPaperQuestion(**q) for q in parsed],
                )

    prompt = EXTRACTION_PROMPT_TEMPLATE.format(paper_type_label=PAPER_TYPE_LABELS[paper_type])
    raw = llm.extract_document(prompt, file_bytes, mime_type)
    return _parse_json_response(raw, "Could not parse the extracted question paper as JSON")


def generate_paper_from_pattern(
    llm: LLMService,
    subject: Subject,
    paper_type: str,
    past_papers: list[QuestionPaper],
    topics=None,
    *,
    audience: str = "a student",
    materials: dict[int, str] | None = None,
) -> ParsedQuestionPaper:
    # `topics` is the set of chapters actually in this exam; falling back to the whole
    # subject would put dropped chapters back into the paper.
    selected = subject.topics if topics is None else topics
    # Chapter text (or the student's uploaded material on each chapter) keeps the new paper
    # on what they actually studied; the past papers set only its pattern.
    topics_block = _topics_block_with_content(selected, materials) if selected else "No topics added yet."

    past_papers_blocks = []
    for paper in past_papers:
        lines = [f"Paper: {paper.title} (total marks: {paper.total_marks or 'unknown'})"]
        for q in paper.questions:
            marks_str = f" [{q.marks} marks]" if q.marks is not None else ""
            section_str = f" ({q.section})" if q.section else ""
            lines.append(f"  {q.number}.{section_str} {q.text}{marks_str}")
        past_papers_blocks.append("\n".join(lines))
    past_papers_block = "\n\n".join(past_papers_blocks)

    prompt = GENERATION_PROMPT_TEMPLATE.format(
        paper_type_label=PAPER_TYPE_LABELS[paper_type],
        subject_name=subject.name,
        topics_block=topics_block,
        past_papers_block=past_papers_block,
    )
    prompt = _with_level(prompt, audience)
    raw = llm.generate(prompt, f"You are an experienced examiner writing a question paper for {audience}.")
    return _parse_json_response(raw, "Could not parse the generated question paper as JSON")


BLUEPRINT_PROMPT_TEMPLATE = """You are writing a brand-new {paper_type_label} question paper for "{subject_name}".
There are no past papers to copy from - build the paper strictly to the marking scheme below.

MARKING SCHEME (follow this exactly):
{scheme_block}

TOTAL MARKS: {total_marks:g}
{duration_line}
SYLLABUS CONTENT TO EXAMINE:
{topics_block}
{instructions_block}
Rules:
1. Produce EXACTLY the number of questions requested for each mark value - no more, no fewer.
2. Set each question's "marks" to the mark value it was written for.
3. Group questions of the same mark value into sections ("Section A", "Section B", ...) in ascending
   order of marks, and state the mark value in each question's section name where helpful.
4. Number questions consecutively across the whole paper, starting at "1".
5. Scale the depth of each question to its marks: a 1-mark question is recall or one step, a 3-mark
   question needs a short explanation, a 5-mark question needs a full explanation or derivation, and a
   10-mark question needs an extended answer that draws on several ideas.
6. Spread the questions across the listed syllabus content - do not take them all from one topic.
7. Write questions that can be answered from the content given. Do not invent material outside it.
8. Maths papers lean heavily on figures, so include diagram-based questions where the topic allows
   (geometry, mensuration, data handling, symmetry, constructions). Because the paper is text, express
   them in one of these ways, and never by referring to a picture the student cannot see:
   - Construction: "Using a ruler and compass, construct ..." / "Draw a line segment AB = 7 cm and ..."
   - Described figure: give every measurement in words, e.g. "A rectangle ABCD has AB = 8 cm and BC = 5 cm.
     Draw it and mark the diagonals." The student must be able to redraw the figure from the text alone.
   - Interpretation: supply the data as a small text table, then ask for the bar graph or pictograph.
   - Set "expects_diagram": true for any question whose answer requires drawing. It is false otherwise.


Every question must carry its own answer key, because the answer key is what the marking
step grades against:
   - "expected_answer": the full correct answer, worked through as a student should write
     it. For a calculation, show the steps and the final value with units.
   - "marking_points": the separately credit-worthy points, one per line, each prefixed
     with the marks it earns, e.g. "1 - states the formula" / "2 - substitutes correctly".
     The marks across these points must add up to the question's marks.

Return STRICT JSON only - no markdown code fences, no commentary - matching exactly this shape:
{{
  "title": "string",
  "total_marks": number,
  "questions": [
    {{"number": "string", "text": "string", "marks": number, "section": "string" | null,
      "expects_diagram": true | false, "expected_answer": "string", "marking_points": "string"}}
  ]
}}"""

# How much of each chapter's stored text to show the model. Whole textbook chapters
# are far too long to send in full once several are selected.
CONTENT_EXCERPT_CHARS = 2000


def _topics_block_with_content(topics, materials: dict[int, str] | None = None) -> str:
    """Topic titles plus any stored chapter content, which is what makes generated
    questions specific to the book rather than generic to the topic name."""
    if not topics:
        return "No topics or chapters added yet."
    lines = []
    for topic in topics:
        label = f"- {topic.module + ': ' if topic.module else ''}{topic.title}"
        if topic.description:
            label += f" - {topic.description}"
        lines.append(label)
        text = (materials or {}).get(topic.id) or topic.content
        if text:
            from app.services.quiz_generation_service import sample_chapter_text

            # Sampled from across the chapter: the first 2000 characters of a school
            # textbook chapter are usually its opening story, not the concepts.
            lines.append(f"  Content: {sample_chapter_text(text, CONTENT_EXCERPT_CHARS)}")
    return "\n".join(lines)


def _with_level(prompt: str, audience: str) -> str:
    from app.services.audience import level_rules

    return f"STUDENT LEVEL (this overrides anything below that conflicts with it):\n{level_rules(audience)}\n\n{prompt}"


def generate_paper_from_blueprint(
    llm: LLMService,
    subject: Subject,
    paper_type: str,
    blueprint: QuestionPaperBlueprint,
    topics,
    *,
    audience: str = "a student",
    materials: dict[int, str] | None = None,
) -> ParsedQuestionPaper:
    scheme_block = "\n".join(
        f"- {entry.count} question(s) worth {entry.marks:g} mark(s) each = {entry.subtotal:g} marks"
        for entry in blueprint.scheme
    )
    duration_line = (
        f"DURATION: {blueprint.duration_minutes} minutes\n" if blueprint.duration_minutes else ""
    )
    instructions_block = (
        f"\nADDITIONAL INSTRUCTIONS:\n{blueprint.instructions}\n" if blueprint.instructions else ""
    )

    prompt = BLUEPRINT_PROMPT_TEMPLATE.format(
        paper_type_label=PAPER_TYPE_LABELS[paper_type],
        subject_name=subject.name,
        scheme_block=scheme_block,
        total_marks=blueprint.total_marks,
        duration_line=duration_line,
        topics_block=_topics_block_with_content(topics, materials),
        instructions_block=instructions_block,
    )
    prompt = _with_level(prompt, audience)
    raw = llm.generate(
        prompt, f"You are an experienced examiner writing a question paper for {audience} to a fixed marking scheme."
    )
    return _parse_json_response(raw, "Could not parse the generated question paper as JSON")
