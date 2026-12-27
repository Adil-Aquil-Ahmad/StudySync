"""The student's knowledge graph, and its export as Open Knowledge Format (OKF v0.3).

Graph:  subject -> chapter -> concept, with "builds on" edges between concepts.
    * Subjects and chapters already exist as application state.
    * Concepts and their prerequisites are extracted from each chapter's text by the
      model, on request, a few chapters at a time (each is one model call).

Uses:
    1. Graph-guided retrieval - a question naming a concept pulls in passages from the
       chapter that teaches it and from the chapters it builds on (see rag_service).
    2. An OKF bundle - a directory of markdown files with YAML frontmatter, one file per
       concept, linked with ordinary markdown links, that any OKF consumer (Google's
       Knowledge Catalog, the reference HTML viewer, another agent) can read.

OKF rules followed (spec v0.3): `type` on every concept file; the concept's id is its
path; `okf_version: "0.3"` in the bundle-root index.md frontmatter; subdirectory index
files carry no frontmatter; provenance in `sources` + `generated: {by, at}` with RFC 3339
date-times; our own keys are prefixed `x-studysync-`; links are plain markdown links
(relationships are untyped in v0.3, so the kind - "Builds on" - is stated in the prose).
Everything here is machine-generated, so no `human:` actor and no `verified` events
are ever claimed.
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone

import yaml
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from app.models.knowledge_concept import KnowledgeConcept
from app.models.progress import StudentTopicProgress
from app.models.question_paper import QuestionPaper
from app.models.study_document import StudyDocument
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic

OKF_VERSION = "0.3"
PRODUCER = "studysync/1.0"
EXTRACTOR = "studysync-concept-extractor/1.0"
EXTENSION_PREFIX = "x-studysync-"
RESERVED_NAMES = {"index", "log"}
MAX_CONCEPTS_PER_CHAPTER = 8
CHAPTER_TEXT_FOR_EXTRACTION = 8000

EXTRACTION_PROMPT = """Read this chapter from a student's textbook and list the key concepts it teaches.

SUBJECT: {subject}
CHAPTER: {chapter}

CHAPTER TEXT:
{text}
{known}
List between 3 and {max_concepts} concepts. For each give:
- "name": the concept's short name as a student would say it (2-6 words).
- "description": ONE sentence saying what it is, based on the chapter text.
- "prerequisites": names of concepts a student must already understand to learn this one -
  other concepts from this list, or earlier foundational concepts. Use [] if none.

Return STRICT JSON only, no markdown fences, no commentary:
{{"concepts": [{{"name": "string", "description": "string", "prerequisites": ["string"]}}]}}"""


class ExtractedConcept(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    prerequisites: list[str] = Field(default_factory=list)


class ExtractedConcepts(BaseModel):
    concepts: list[ExtractedConcept]


# --------------------------------------------------------------------------- helpers


def slugify(text: str, fallback: str = "item") -> str:
    # Accents fold to plain letters ("Café" -> "cafe"); Devanagari has no such form and
    # is kept as it is, or every Hindi concept would end up with the same empty slug.
    folded = "".join(
        ch if "\u0900" <= ch <= "\u097f" else unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
        for ch in (text or "")
    )
    slug = re.sub(r"[^a-z0-9\u0900-\u097f]+", "-", folded.lower()).strip("-")[:80].strip("-")
    if not slug or slug in RESERVED_NAMES:
        slug = f"{fallback}-{slug}" if slug else fallback
    return slug


def _strip_code_fences(text: str) -> str:
    text = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, re.DOTALL)
    return match.group(1) if match else text


def _rfc3339(moment: datetime | None) -> str:
    moment = moment or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _chapter_label(topic: SyllabusTopic) -> str:
    module = (topic.module or "").strip()
    if not module:
        return topic.title
    if module.lower().startswith(("chapter", "unit", "lesson")):
        return f"{module}: {topic.title}"
    return f"Chapter {module}: {topic.title}"


def _first_sentence(text: str | None, limit: int = 240) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    match = re.match(r"(.+?[.!?])(\s|$)", text)
    sentence = match.group(1) if match else text
    return sentence if len(sentence) <= limit else sentence[:limit].rsplit(" ", 1)[0] + "..."


# --------------------------------------------------------------------------- extraction


def extract_concepts(
    llm, subject_name: str, topic: SyllabusTopic, known_concepts: list[str] | None = None
) -> list[ExtractedConcept]:
    known = ""
    if known_concepts:
        # Without this each chapter is read in isolation and never links back to what
        # earlier chapters taught. With it, the model can name those concepts exactly,
        # so the prerequisite resolves to a real node in the graph.
        known = (
            "\nCONCEPTS ALREADY INTRODUCED IN EARLIER CHAPTERS (when one of these is a prerequisite, "
            "use its name exactly as written here; do not list them again as new concepts):\n"
            + "\n".join(f"- {name}" for name in known_concepts[:60])
            + "\n"
        )
    prompt = EXTRACTION_PROMPT.format(
        subject=subject_name,
        chapter=_chapter_label(topic),
        text=(topic.content or "")[:CHAPTER_TEXT_FOR_EXTRACTION],
        known=known,
        max_concepts=MAX_CONCEPTS_PER_CHAPTER,
    )
    raw = llm.generate(prompt, "You map textbook chapters into concept graphs.", temperature=0)
    try:
        parsed = ExtractedConcepts.model_validate(json.loads(_strip_code_fences(raw)))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ValueError(f"Could not parse the extracted concepts: {exc}") from exc

    seen: set[str] = set()
    concepts = []
    for concept in parsed.concepts:
        name = concept.name.strip()
        key = slugify(name, "concept")
        if not name or key in seen:
            continue
        seen.add(key)
        concept.name = name
        concept.description = _first_sentence(concept.description, 400)
        concept.prerequisites = [p.strip() for p in concept.prerequisites if p and p.strip() and p.strip() != name][:6]
        concepts.append(concept)
    return concepts[:MAX_CONCEPTS_PER_CHAPTER]


def store_concepts(db: Session, student_id: int, topic: SyllabusTopic, concepts: list[ExtractedConcept]) -> list[KnowledgeConcept]:
    """Replace this chapter's concepts. Commits."""
    db.query(KnowledgeConcept).filter(KnowledgeConcept.topic_id == topic.id).delete(synchronize_session=False)
    rows = [
        KnowledgeConcept(
            student_id=student_id,
            topic_id=topic.id,
            name=c.name[:200],
            slug=slugify(c.name, "concept"),
            description=c.description or None,
            prerequisite_names=c.prerequisites or None,
        )
        for c in concepts
    ]
    db.add_all(rows)
    db.commit()
    return rows


def _student_topics_with_text(db: Session, student_id: int, subject_id: int | None) -> list[SyllabusTopic]:
    query = (
        db.query(SyllabusTopic)
        .join(Subject, Subject.id == SyllabusTopic.subject_id)
        .filter(Subject.student_id == student_id, SyllabusTopic.content.isnot(None))
    )
    if subject_id is not None:
        query = query.filter(Subject.id == subject_id)
    return [t for t in query.order_by(SyllabusTopic.subject_id, SyllabusTopic.order).all() if (t.content or "").strip()]


@dataclass
class BuildResult:
    built: list[dict] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    remaining: int = 0


def build_pending(db: Session, llm, student_id: int, subject_id: int | None = None, limit: int = 3, rebuild: bool = False) -> BuildResult:
    """Extract concepts for up to `limit` chapters that have text but no concepts yet
    (or all chapters, with `rebuild`). Bounded per request because each chapter is a
    model call; the caller repeats until `remaining` is 0."""
    topics = _student_topics_with_text(db, student_id, subject_id)
    done = {
        row[0]
        for row in db.query(KnowledgeConcept.topic_id).filter(KnowledgeConcept.student_id == student_id).distinct().all()
    }
    pending = topics if rebuild else [t for t in topics if t.id not in done]
    result = BuildResult()
    for topic in pending[:limit]:
        subject = db.get(Subject, topic.subject_id)
        earlier = [
            name
            for (name,) in db.query(KnowledgeConcept.name)
            .join(SyllabusTopic, SyllabusTopic.id == KnowledgeConcept.topic_id)
            .filter(
                KnowledgeConcept.student_id == student_id,
                SyllabusTopic.subject_id == topic.subject_id,
                SyllabusTopic.order < topic.order,
            )
            .order_by(SyllabusTopic.order, KnowledgeConcept.id)
            .all()
        ]
        try:
            concepts = extract_concepts(llm, subject.name if subject else "", topic, earlier)
        except Exception as exc:  # one bad chapter must not cost the others
            result.failures.append(f"{topic.title}: {exc}")
            continue
        rows = store_concepts(db, student_id, topic, concepts)
        result.built.append({"topic_id": topic.id, "title": topic.title, "concepts": [r.name for r in rows]})
    result.remaining = max(len(pending) - limit, 0) + len(result.failures)
    return result


# --------------------------------------------------------------------------- graph


@dataclass
class Graph:
    subjects: dict[int, Subject]
    topics: dict[int, SyllabusTopic]
    concepts: list[KnowledgeConcept]
    # concept id -> ids of the concepts it builds on
    prerequisites: dict[int, list[int]]
    # prerequisite names that matched no concept of this student, per concept id
    unresolved: dict[int, list[str]]


def load_graph(db: Session, student_id: int, subject_id: int | None = None) -> Graph:
    subject_query = db.query(Subject).filter(Subject.student_id == student_id)
    if subject_id is not None:
        subject_query = subject_query.filter(Subject.id == subject_id)
    subjects = {s.id: s for s in subject_query.all()}
    topics = {
        t.id: t
        for t in db.query(SyllabusTopic).filter(SyllabusTopic.subject_id.in_(list(subjects) or [-1])).all()
    }
    concepts = (
        db.query(KnowledgeConcept)
        .filter(KnowledgeConcept.student_id == student_id, KnowledgeConcept.topic_id.in_(list(topics) or [-1]))
        .order_by(KnowledgeConcept.topic_id, KnowledgeConcept.id)
        .all()
    )
    by_slug: dict[str, list[KnowledgeConcept]] = {}
    for c in concepts:
        by_slug.setdefault(c.slug, []).append(c)

    prerequisites: dict[int, list[int]] = {}
    unresolved: dict[int, list[str]] = {}
    for c in concepts:
        subject_of_c = topics[c.topic_id].subject_id
        for name in c.prerequisite_names or []:
            candidates = [o for o in by_slug.get(slugify(name, "concept"), []) if o.id != c.id]
            if not candidates:
                unresolved.setdefault(c.id, []).append(name)
                continue
            # Prefer the same chapter, then the same subject, then the earliest chapter.
            candidates.sort(
                key=lambda o: (
                    o.topic_id != c.topic_id,
                    topics[o.topic_id].subject_id != subject_of_c,
                    topics[o.topic_id].order,
                )
            )
            if candidates[0].id not in prerequisites.get(c.id, []):
                prerequisites.setdefault(c.id, []).append(candidates[0].id)
    return Graph(subjects, topics, concepts, prerequisites, unresolved)


def graph_as_json(graph: Graph) -> dict:
    nodes: list[dict] = []
    edges: list[dict] = []
    for s in graph.subjects.values():
        nodes.append({"id": f"subject:{s.id}", "kind": "subject", "label": s.name})
    for t in graph.topics.values():
        nodes.append({"id": f"chapter:{t.id}", "kind": "chapter", "label": _chapter_label(t), "has_text": bool(t.content)})
        edges.append({"from": f"subject:{t.subject_id}", "to": f"chapter:{t.id}", "kind": "contains"})
    for c in graph.concepts:
        nodes.append({"id": f"concept:{c.id}", "kind": "concept", "label": c.name, "description": c.description})
        edges.append({"from": f"chapter:{c.topic_id}", "to": f"concept:{c.id}", "kind": "teaches"})
        for p in graph.prerequisites.get(c.id, []):
            edges.append({"from": f"concept:{c.id}", "to": f"concept:{p}", "kind": "builds_on"})
    chapters_with_text = [t for t in graph.topics.values() if t.content]
    analysed = {c.topic_id for c in graph.concepts}
    return {
        "nodes": nodes,
        "edges": edges,
        "stats": {
            "subjects": len(graph.subjects),
            "chapters": len(graph.topics),
            "chapters_with_text": len(chapters_with_text),
            "chapters_analysed": len(analysed),
            "concepts": len(graph.concepts),
            "prerequisite_links": sum(len(v) for v in graph.prerequisites.values()),
        },
    }


def topic_weights_for_question(db: Session, student_id: int, question_tokens: set[str]) -> dict[int, float]:
    """Chapters a question points at through the concept graph: the chapter teaching a
    concept the question names (weight 1.0), and the chapters teaching what that concept
    builds on (0.5). Used to expand retrieval beyond literal keyword overlap."""
    from app.services.rag_service import tokenize

    if not question_tokens:
        return {}
    graph = load_graph(db, student_id)
    by_id = {c.id: c for c in graph.concepts}
    weights: dict[int, float] = {}
    for c in graph.concepts:
        name_tokens = set(tokenize(c.name))
        if not name_tokens or not name_tokens <= question_tokens:
            continue
        weights[c.topic_id] = max(weights.get(c.topic_id, 0.0), 1.0)
        for p in graph.prerequisites.get(c.id, []):
            prereq_topic = by_id[p].topic_id
            weights[prereq_topic] = max(weights.get(prereq_topic, 0.0), 0.5)
    return weights


# --------------------------------------------------------------------------- OKF export


def _frontmatter(data: dict) -> str:
    clean = {k: v for k, v in data.items() if v not in (None, "", [], {})}
    return "---\n" + yaml.safe_dump(clean, sort_keys=False, allow_unicode=True, width=1000) + "---\n"


def _md_link_text(text: str) -> str:
    return re.sub(r"([\[\]])", r"\\\1", text)


class _PathAllocator:
    def __init__(self) -> None:
        self._used: set[str] = set()

    def take(self, directory: str, stem: str) -> str:
        candidate, n = stem, 2
        while (f"{directory}/{candidate}" if directory else candidate).lower() in self._used:
            candidate, n = f"{stem}-{n}", n + 1  # no paths that differ only by case
        path = f"{directory}/{candidate}" if directory else candidate
        self._used.add(path.lower())
        return path


def _relative(from_path: str, to_path: str) -> str:
    """Relative link from one bundle file to another (both bundle-relative, with .md)."""
    from_dir = from_path.split("/")[:-1]
    to_parts = to_path.split("/")
    common = 0
    while common < len(from_dir) and common < len(to_parts) - 1 and from_dir[common] == to_parts[common]:
        common += 1
    ups = [".."] * (len(from_dir) - common)
    rel = "/".join(ups + to_parts[common:])
    return rel if ups else f"./{rel}"


def export_okf(db: Session, student_id: int, subject_id: int | None = None, now: datetime | None = None) -> bytes:
    """Build the OKF bundle as a zip archive (bytes)."""
    from app.services.analytics_service import get_student_analytics

    exported_at = _rfc3339(now)
    graph = load_graph(db, student_id, subject_id)
    progress = {
        p.topic_id: p.status
        for p in db.query(StudentTopicProgress).filter(StudentTopicProgress.student_id == student_id).all()
    }
    try:
        mastery = {t.topic_id: t for t in get_student_analytics(db, student_id).topics}
    except Exception:
        mastery = {}

    paths = _PathAllocator()
    files: dict[str, str] = {}
    subject_dir: dict[int, str] = {}
    chapter_path: dict[int, str] = {}
    concept_path: dict[int, str] = {}

    # Allocate every path first so links can be written in any direction.
    for s in sorted(graph.subjects.values(), key=lambda s: s.name.lower()):
        subject_dir[s.id] = paths.take("", slugify(s.name, "subject"))
    for t in sorted(graph.topics.values(), key=lambda t: (t.subject_id, t.order)):
        stem = f"{t.order:02d}-{slugify(t.title, 'chapter')}"
        chapter_path[t.id] = paths.take(subject_dir[t.subject_id], stem) + ".md"
    for c in graph.concepts:
        directory = f"{subject_dir[graph.topics[c.topic_id].subject_id]}/concepts"
        concept_path[c.id] = paths.take(directory, c.slug) + ".md"
    by_id = {c.id: c for c in graph.concepts}
    concepts_by_topic: dict[int, list[KnowledgeConcept]] = {}
    for c in graph.concepts:
        concepts_by_topic.setdefault(c.topic_id, []).append(c)
    needed_by: dict[int, list[int]] = {}
    for c_id, prereqs in graph.prerequisites.items():
        for p in prereqs:
            needed_by.setdefault(p, []).append(c_id)

    # Chapters.
    for t in graph.topics.values():
        path = chapter_path[t.id]
        subject = graph.subjects[t.subject_id]
        m = mastery.get(t.id)
        pages = None
        if getattr(t, "start_page", None) is not None and getattr(t, "end_page", None) is not None:
            pages = f"{t.start_page + 1}-{t.end_page + 1}"
        front = {
            "type": "Chapter",
            "title": _chapter_label(t),
            "description": _first_sentence(t.description) or _first_sentence(t.content) or None,
            "tags": [subject.name],
            "sources": [{
                "id": "chapter-text",
                "title": f"{subject.name}, {_chapter_label(t)}",
                "resource": f"studysync:chapter/{t.id}",
            }] if t.content else None,
            "generated": {"by": PRODUCER, "at": exported_at},
            f"{EXTENSION_PREFIX}pages": pages,
            f"{EXTENSION_PREFIX}status": progress.get(t.id, "not_started"),
            f"{EXTENSION_PREFIX}accuracy": m.accuracy_percent if m and m.answered_count else None,
            f"{EXTENSION_PREFIX}answered": m.answered_count if m else None,
            f"{EXTENSION_PREFIX}classification": m.classification if m else None,
        }
        body = [f"# {_chapter_label(t)}", ""]
        if front["description"]:
            body += [front["description"] + ("[^chapter-text]" if t.content else ""), ""]
        body += [f"Part of [{_md_link_text(subject.name)}]({_relative(path, subject_dir[t.subject_id] + '/index.md')}).", ""]
        if concepts_by_topic.get(t.id):
            body += ["# Concepts", ""]
            for c in concepts_by_topic[t.id]:
                desc = f" - {c.description}" if c.description else ""
                body.append(f"* [{_md_link_text(c.name)}]({_relative(path, concept_path[c.id])}){desc}")
            body.append("")
        if t.content:
            body += [f"[^chapter-text]: {front['sources'][0]['title']}", ""]
        files[path] = _frontmatter(front) + "\n" + "\n".join(body)

    # Concepts.
    for c in graph.concepts:
        path = concept_path[c.id]
        topic = graph.topics[c.topic_id]
        subject = graph.subjects[topic.subject_id]
        front = {
            "type": "Concept",
            "title": c.name,
            "description": c.description,
            "tags": [subject.name, _chapter_label(topic)],
            "sources": [{
                "id": "chapter-text",
                "title": f"{subject.name}, {_chapter_label(topic)}",
                "resource": f"/{chapter_path[topic.id]}",
            }],
            "generated": {"by": EXTRACTOR, "at": _rfc3339(c.created_at)},
            # Machine-extracted and not reviewed by a person yet.
            "status": "draft",
        }
        body = [f"# {c.name}", ""]
        if c.description:
            body += [f"{c.description}[^chapter-text]", ""]
        body += [f"Taught in [{_md_link_text(_chapter_label(topic))}]({_relative(path, chapter_path[topic.id])}).", ""]
        prereqs = graph.prerequisites.get(c.id, [])
        unresolved = graph.unresolved.get(c.id, [])
        if prereqs or unresolved:
            body += ["# Prerequisites", ""]
            for p in prereqs:
                body.append(f"* Builds on [{_md_link_text(by_id[p].name)}]({_relative(path, concept_path[p])})")
            for name in unresolved:
                body.append(f"* Builds on {name} (not covered in this material)")
            body.append("")
        if needed_by.get(c.id):
            body += ["# Needed for", ""]
            for d in needed_by[c.id]:
                body.append(f"* [{_md_link_text(by_id[d].name)}]({_relative(path, concept_path[d])}) builds on this")
            body.append("")
        body += [f"[^chapter-text]: {front['sources'][0]['title']}", ""]
        files[path] = _frontmatter(front) + "\n" + "\n".join(body)

    # Past papers (imported ones are the student's material; generated ones are not).
    papers_by_subject: dict[int, list[tuple[str, QuestionPaper]]] = {}
    papers = db.query(QuestionPaper).filter(
        QuestionPaper.subject_id.in_(list(graph.subjects) or [-1]), QuestionPaper.source == "past"
    ).all()
    for paper in papers:
        path = paths.take(f"{subject_dir[paper.subject_id]}/papers", slugify(paper.title, "paper")) + ".md"
        papers_by_subject.setdefault(paper.subject_id, []).append((path, paper))
        front = {
            "type": "Past Paper",
            "title": paper.title,
            "description": f"{paper.paper_type.title()} paper, {len(paper.questions)} questions"
            + (f", {paper.total_marks:g} marks." if paper.total_marks else "."),
            "tags": [graph.subjects[paper.subject_id].name, paper.paper_type],
            "sources": [{"id": "paper", "title": paper.title, "resource": f"studysync:question-paper/{paper.id}"}],
            "generated": {"by": PRODUCER, "at": exported_at},
        }
        body = [f"# {paper.title}", "", "| No. | Section | Marks | Question |", "|---|---|---|---|"]
        for q in paper.questions:
            text = re.sub(r"\s+", " ", q.text).replace("|", "\\|")
            body.append(f"| {q.number} | {q.section or ''} | {'' if q.marks is None else f'{q.marks:g}'} | {text} |")
        files[path] = _frontmatter(front) + "\n" + "\n".join(body) + "\n"

    # Study Mode documents (only in a whole-bundle export; they belong to no subject).
    document_paths: list[tuple[str, StudyDocument]] = []
    if subject_id is None:
        for document in db.query(StudyDocument).filter(StudyDocument.student_id == student_id).all():
            stem = slugify(re.sub(r"\.pdf$", "", document.filename, flags=re.I), "document")
            path = paths.take("documents", stem) + ".md"
            document_paths.append((path, document))
            first_page = next((p for p in document.pages or [] if (p or "").strip()), "")
            front = {
                "type": "Reference",
                "title": document.filename,
                "description": _first_sentence(first_page) or None,
                "sources": [{"id": "document", "title": document.filename, "resource": f"studysync:study-document/{document.id}"}],
                "generated": {"by": PRODUCER, "at": exported_at},
                f"{EXTENSION_PREFIX}pages": document.page_count,
            }
            files[path] = _frontmatter(front) + f"\n# {document.filename}\n\nUploaded study material, {document.page_count} pages.\n"

    # Subject indexes: no frontmatter below the bundle root (spec §8).
    for s_id, directory in subject_dir.items():
        lines = [f"# {graph.subjects[s_id].name}", "", "## Chapters", ""]
        for t in sorted((t for t in graph.topics.values() if t.subject_id == s_id), key=lambda t: t.order):
            desc = _first_sentence(t.description) or _first_sentence(t.content)
            lines.append(f"* [{_md_link_text(_chapter_label(t))}]({_relative(directory + '/index.md', chapter_path[t.id])})" + (f" - {desc}" if desc else ""))
        if papers_by_subject.get(s_id):
            lines += ["", "## Past papers", ""]
            for path, paper in papers_by_subject[s_id]:
                lines.append(f"* [{_md_link_text(paper.title)}]({_relative(directory + '/index.md', path)})")
        files[f"{directory}/index.md"] = "\n".join(lines) + "\n"

    # Bundle root.
    root_front = {
        "okf_version": OKF_VERSION,
        "title": "StudySync knowledge bundle",
        "description": "A student's syllabus as a knowledge graph: subjects, chapters, the concepts each "
        "teaches and what those concepts build on.",
        "generated": {"by": PRODUCER, "at": exported_at},
    }
    root = ["# StudySync knowledge bundle", "", "## Subjects", ""]
    for s_id, directory in sorted(subject_dir.items(), key=lambda kv: graph.subjects[kv[0]].name.lower()):
        count = sum(1 for t in graph.topics.values() if t.subject_id == s_id)
        root.append(f"* [{_md_link_text(graph.subjects[s_id].name)}](./{directory}/index.md) - {count} chapters")
    if document_paths:
        root += ["", "## Documents", ""]
        root += [f"* [{_md_link_text(d.filename)}](./{p})" for p, d in document_paths]
    files["index.md"] = _frontmatter(root_front) + "\n" + "\n".join(root) + "\n"

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(files):
            archive.writestr(f"studysync-okf/{path}", files[path])
    return buffer.getvalue()
