"""Knowledge graph and its Open Knowledge Format (OKF v0.3) export."""
import io
import json
import posixpath
import re
import zipfile
from datetime import datetime, timezone

import pytest
import yaml

from app.models.knowledge_concept import KnowledgeConcept
from app.models.question_paper import PastPaperQuestion, QuestionPaper
from app.models.student import Student
from app.models.study_document import StudyDocument
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.services import knowledge_service, rag_service
from tests.conftest import signup

RFC3339 = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
LINK = re.compile(r"(?<!\!)\[(?:[^\]\\]|\\.)*\]\(([^)\s]+)\)")

CONCEPTS = {
    "Processes": {"concepts": [
        {"name": "Process", "description": "A program in execution.", "prerequisites": []},
        {"name": "Resource allocation", "description": "Giving processes the resources they request.",
         "prerequisites": ["Process"]},
    ]},
    "Deadlocks": {"concepts": [
        {"name": "Circular wait", "description": "Each process waits for a resource held by the next.",
         "prerequisites": ["Resource allocation", "Graph theory"]},
        {"name": "Banker's algorithm", "description": "Avoids deadlock by checking for a safe state.",
         "prerequisites": ["Circular wait"]},
    ]},
}


@pytest.fixture(autouse=True)
def no_real_embedder(monkeypatch):
    monkeypatch.setattr("app.services.embedding_service.get_embedder", lambda: None)
    # The embedder logs each call through its own DB session, which in tests is the real
    # database; keep test runs out of the Model Analytics data.
    monkeypatch.setattr("app.services.embedding_service._log_call", lambda *a, **k: None)


class ConceptLLM:
    """Answers each chapter's extraction prompt with that chapter's fixture."""

    def __init__(self):
        self.calls = 0

    def generate(self, prompt, context, temperature=None):
        self.calls += 1
        for title, payload in CONCEPTS.items():
            if f": {title}\n" in prompt:
                return "```json\n" + json.dumps(payload) + "\n```"
        raise RuntimeError("no fixture for this chapter")


def _seed(client, db_session, email="kg@example.com"):
    token = signup(client, email=email)
    student = db_session.query(Student).filter(Student.email == email).first()
    subject = Subject(student_id=student.id, course="B.Tech CSE", semester=4, name="Operating Systems", code="OS")
    db_session.add(subject)
    db_session.flush()
    processes = SyllabusTopic(subject_id=subject.id, title="Processes", order=1, module="1",
                              content="A process is a program in execution. The OS allocates CPU time and memory.")
    deadlocks = SyllabusTopic(subject_id=subject.id, title="Deadlocks", order=2, module="2",
                              content="Four conditions must hold at once. The banker's algorithm checks safety.")
    no_text = SyllabusTopic(subject_id=subject.id, title="File Systems", order=3, module="3")
    db_session.add_all([processes, deadlocks, no_text])
    db_session.commit()
    return token, student, subject, processes, deadlocks


def _build_all(client, headers, monkeypatch):
    llm = ConceptLLM()
    monkeypatch.setattr("app.api.routes.knowledge.get_llm_service", lambda: llm)
    response = client.post("/knowledge/build", headers=headers, json={"limit": 5})
    assert response.status_code == 200, response.text
    return response.json(), llm


# ------------------------------------------------------------------ unit


def test_slugify_folds_accents_keeps_hindi_and_avoids_reserved_names():
    assert knowledge_service.slugify("Banker's Algorithm!") == "banker-s-algorithm"
    assert knowledge_service.slugify("Ångström units") == "angstrom-units"
    assert knowledge_service.slugify("index", "concept") == "concept-index"
    # Hindi concepts keep their letters: dropped, every concept in a Hindi chapter
    # would share one slug and the chapter's map could not be stored.
    assert knowledge_service.slugify("गणित", "concept") == "गणित"
    assert knowledge_service.slugify("प्रकृति का चित्रण") == "प्रकृति-का-चित्रण"
    assert knowledge_service.slugify("!!!", "concept") == "concept"


def test_extract_concepts_parses_dedupes_and_drops_self_prerequisites(client, db_session):
    class LLM:
        def generate(self, prompt, context, temperature=None):
            return json.dumps({"concepts": [
                {"name": "Paging", "description": "Splits memory into pages. Extra sentence.", "prerequisites": ["Paging", "Memory"]},
                {"name": "paging", "description": "duplicate", "prerequisites": []},
            ]})

    topic = SyllabusTopic(title="Memory", order=1, content="text")
    concepts = knowledge_service.extract_concepts(LLM(), "OS", topic)
    assert [c.name for c in concepts] == ["Paging"]
    assert concepts[0].description == "Splits memory into pages."
    assert concepts[0].prerequisites == ["Memory"]


def test_extract_concepts_raises_clear_error_on_bad_json():
    class LLM:
        def generate(self, prompt, context, temperature=None):
            return "not json"

    with pytest.raises(ValueError, match="Could not parse"):
        knowledge_service.extract_concepts(LLM(), "OS", SyllabusTopic(title="x", order=1, content="t"))


# ------------------------------------------------------------------ build + graph


def test_build_analyses_only_chapters_with_text_and_is_resumable(client, db_session, monkeypatch):
    token, *_ = _seed(client, db_session)
    headers = {"Authorization": f"Bearer {token}"}
    llm = ConceptLLM()
    monkeypatch.setattr("app.api.routes.knowledge.get_llm_service", lambda: llm)

    first = client.post("/knowledge/build", headers=headers, json={"limit": 1}).json()
    assert [b["title"] for b in first["built"]] == ["Processes"]
    assert first["remaining"] == 1
    second = client.post("/knowledge/build", headers=headers, json={"limit": 1}).json()
    assert [b["title"] for b in second["built"]] == ["Deadlocks"]
    assert second["remaining"] == 0
    third = client.post("/knowledge/build", headers=headers, json={}).json()
    assert third["built"] == [] and llm.calls == 2  # nothing re-analysed


def test_graph_resolves_prerequisites_across_chapters(client, db_session, monkeypatch):
    token, *_ = _seed(client, db_session)
    headers = {"Authorization": f"Bearer {token}"}
    _build_all(client, headers, monkeypatch)

    graph = client.get("/knowledge/graph", headers=headers).json()
    labels = {n["id"]: n["label"] for n in graph["nodes"]}
    builds_on = {(labels[e["from"]], labels[e["to"]]) for e in graph["edges"] if e["kind"] == "builds_on"}
    assert ("Circular wait", "Resource allocation") in builds_on  # crosses chapters
    assert ("Banker's algorithm", "Circular wait") in builds_on
    assert ("Resource allocation", "Process") in builds_on
    assert graph["stats"] == {
        "subjects": 1, "chapters": 3, "chapters_with_text": 2, "chapters_analysed": 2,
        "concepts": 4, "prerequisite_links": 3,
    }


def test_graph_and_export_are_scoped_to_the_student(client, db_session, monkeypatch):
    token, _, subject, *_ = _seed(client, db_session)
    _build_all(client, {"Authorization": f"Bearer {token}"}, monkeypatch)
    other = {"Authorization": f"Bearer {signup(client, email='other@example.com')}"}

    assert client.get("/knowledge/graph", headers=other).json()["stats"]["concepts"] == 0
    assert client.get("/knowledge/graph", params={"subject_id": subject.id}, headers=other).status_code == 404
    assert client.get("/knowledge/export", params={"subject_id": subject.id}, headers=other).status_code == 404


def test_graph_guided_retrieval_pulls_in_prerequisite_chapters(client, db_session, monkeypatch):
    token, student, _, processes, deadlocks = _seed(client, db_session)
    _build_all(client, {"Authorization": f"Bearer {token}"}, monkeypatch)

    # "circular wait" appears in neither chapter's text - only in the concept graph.
    passages = rag_service.retrieve(db_session, student.id, "what is circular wait?")
    by_source = {p.source_id: p for p in passages}
    assert deadlocks.id in by_source and "graph" in by_source[deadlocks.id].matched_by
    assert processes.id in by_source  # it builds on resource allocation, taught there
    assert passages[0].source_id == deadlocks.id


# ------------------------------------------------------------------ OKF export


def _read_bundle(archive: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        names = z.namelist()
        assert all(n.startswith("studysync-okf/") for n in names)
        return {n[len("studysync-okf/"):]: z.read(n).decode() for n in names}


def _split(text: str) -> tuple[dict | None, str]:
    if not text.startswith("---\n"):
        return None, text
    end = text.index("\n---\n", 4)
    front = yaml.safe_load(text[4:end])
    assert isinstance(front, dict)
    return front, text[end + 5:]


def test_okf_bundle_is_conformant(client, db_session, monkeypatch):
    token, student, subject, *_ = _seed(client, db_session)
    headers = {"Authorization": f"Bearer {token}"}
    paper = QuestionPaper(subject_id=subject.id, paper_type="midterm", source="past", title="OS Midterm 2025", total_marks=30)
    db_session.add(paper)
    db_session.flush()
    db_session.add(PastPaperQuestion(paper_id=paper.id, number="2a", text="Explain | circular wait.", marks=5, order=1))
    db_session.add(StudyDocument(student_id=student.id, filename="notes.pdf", mime_type="application/pdf",
                                 page_count=1, pages=["Lecture notes on scheduling."]))
    db_session.commit()
    _build_all(client, headers, monkeypatch)

    response = client.get("/knowledge/export", headers=headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    files = _read_bundle(response.content)

    # Root index: okf_version declared as a quoted string; subdirectory indexes have no frontmatter.
    root_front, _ = _split(files["index.md"])
    assert root_front["okf_version"] == "0.3"
    assert 'okf_version: "0.3"' in files["index.md"] or "okf_version: '0.3'" in files["index.md"]
    for path, text in files.items():
        if path.endswith("index.md") and path != "index.md":
            assert _split(text)[0] is None, path

    concept_files = {p: t for p, t in files.items() if not p.endswith(("index.md", "log.md"))}
    types = {}
    for path, text in concept_files.items():
        front, body = _split(text)
        assert front and isinstance(front.get("type"), str) and front["type"], path  # the one required key
        types[path] = front["type"]
        assert RFC3339.match(front["generated"]["at"]), path
        assert "/" in front["generated"]["by"] and not front["generated"]["by"].startswith("human:")
        assert "verified" not in front  # nothing here was confirmed by a person
        for key in front:
            assert key in {"type", "title", "description", "tags", "sources", "generated", "status", "resource"} \
                or key.startswith("x-studysync-"), (path, key)
        for source in front.get("sources", []):
            assert source["resource"]
            if f"[^{source['id']}]" in body:
                assert f"[^{source['id']}]:" in body  # footnote label = sources[].id
        assert "[[" not in body  # wiki links are not OKF links

    assert sorted(set(types.values())) == ["Chapter", "Concept", "Past Paper", "Reference"]
    assert sum(1 for t in types.values() if t == "Concept") == 4

    # Every markdown link resolves to a file in the bundle.
    for path, text in files.items():
        for target in LINK.findall(text):
            resolved = target[1:] if target.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
            assert resolved in files, f"{path} -> {target}"
    for path, text in concept_files.items():
        front, _ = _split(text)
        for source in front.get("sources", []):
            if source["resource"].startswith("/"):
                assert source["resource"][1:] in files

    # Prerequisite relationships survive as prose + links; the student's mastery rides along.
    circular = next(t for p, t in files.items() if p.endswith("concepts/circular-wait.md"))
    assert "Builds on [Resource allocation](./resource-allocation.md)" in circular
    assert "Builds on Graph theory (not covered in this material)" in circular
    chapter_front, _ = _split(next(t for p, t in files.items() if p.endswith("02-deadlocks.md")))
    assert chapter_front["x-studysync-status"] == "not_started"
    paper_text = next(t for p, t in files.items() if "/papers/" in p)
    assert "Explain \\| circular wait." in paper_text  # table cell escaped


def test_export_subject_only_and_fixed_clock(client, db_session, monkeypatch):
    token, student, subject, *_ = _seed(client, db_session)
    _build_all(client, {"Authorization": f"Bearer {token}"}, monkeypatch)
    archive = knowledge_service.export_okf(
        db_session, student.id, subject.id, now=datetime(2026, 11, 25, 9, 30, tzinfo=timezone.utc)
    )
    files = _read_bundle(archive)
    assert not any(p.startswith("documents/") for p in files)
    root_front, _ = _split(files["index.md"])
    assert root_front["generated"]["at"] == "2026-11-25T09:30:00Z"


def test_later_chapters_are_told_earlier_concepts_so_links_cross_chapters(client, db_session, monkeypatch):
    token, *_ = _seed(client, db_session, email="cross@example.com")
    prompts = []

    class RecordingLLM(ConceptLLM):
        def generate(self, prompt, context, temperature=None):
            prompts.append(prompt)
            return super().generate(prompt, context, temperature)

    monkeypatch.setattr("app.api.routes.knowledge.get_llm_service", lambda: RecordingLLM())
    client.post("/knowledge/build", headers={"Authorization": f"Bearer {token}"}, json={"limit": 5})

    first, second = prompts
    assert "ALREADY INTRODUCED" not in first  # chapter 1 has nothing before it
    assert "- Process\n- Resource allocation" in second
