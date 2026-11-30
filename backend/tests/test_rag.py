"""Retrieval (RAG) over the student's own material."""
import re

import pytest

from app.models.document_chunk import DocumentChunk
from app.models.question_paper import PastPaperQuestion, QuestionPaper
from app.models.student import Student
from app.models.study_document import StudyDocument
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.services import rag_service
from app.services.embedding_service import Embedder
from tests.conftest import signup

DEADLOCK_TEXT = (
    "A deadlock is a situation where a set of processes are blocked because each process "
    "is holding a resource and waiting for another resource held by some other process.\n\n"
    "The four necessary conditions are mutual exclusion, hold and wait, no preemption and "
    "circular wait. All four must hold simultaneously for a deadlock to occur."
)
SCHEDULING_TEXT = (
    "CPU scheduling decides which ready process runs next. Round robin gives each process a "
    "fixed time quantum; shortest job first minimises average waiting time."
)
TCP_TEXT = (
    "In stop-and-wait ARQ the sender transmits one frame and starts a timer. If the "
    "acknowledgement does not arrive before the timer expires, the sender retransmits the frame, "
    "because the frame or its acknowledgement may have been lost."
)


@pytest.fixture(autouse=True)
def no_real_embedder(monkeypatch):
    """Keep tests offline: no embedding provider unless a test installs a fake one."""
    monkeypatch.setattr("app.services.embedding_service.get_embedder", lambda: None)
    # The embedder logs each call through its own DB session, which in tests is the real
    # database; keep test runs out of the Model Analytics data.
    monkeypatch.setattr("app.services.embedding_service._log_call", lambda *a, **k: None)


def _student(db_session, email):
    return db_session.query(Student).filter(Student.email == email).first()


def _seed_os_book(db_session, student_id):
    subject = Subject(student_id=student_id, course="B.Tech CSE", semester=4, name="Operating Systems", code="OS")
    db_session.add(subject)
    db_session.flush()
    deadlocks = SyllabusTopic(subject_id=subject.id, title="Deadlocks", order=1, module="3", content=DEADLOCK_TEXT)
    scheduling = SyllabusTopic(subject_id=subject.id, title="Scheduling", order=2, module="2", content=SCHEDULING_TEXT)
    db_session.add_all([deadlocks, scheduling])
    db_session.commit()
    return subject, deadlocks, scheduling


class BagOfWordsEmbedder(Embedder):
    """Deterministic fake: a vector of vocabulary counts, with synonyms folded together so
    it can find a passage that shares no literal keyword with the question."""

    VOCAB = ["deadlock", "resource", "process", "timer", "retransmit", "frame", "schedul", "quantum"]
    SYNONYMS = {"stuck": "deadlock", "frozen": "deadlock", "clock": "timer", "resend": "retransmit"}

    def __init__(self):
        super().__init__()
        self.name = "fake:bow"
        self.calls = 0

    def _embed(self, texts, is_query):
        self.calls += 1
        vectors = []
        for text in texts:
            words = [self.SYNONYMS.get(w, w) for w in re.findall(r"[a-z]+", text.lower())]
            vectors.append([float(sum(1 for w in words if w.startswith(v))) for v in self.VOCAB])
        return vectors


# ------------------------------------------------------------------ chunking


def test_chunk_text_keeps_short_text_whole():
    assert rag_service.chunk_text("short passage", 100, 20) == ["short passage"]
    assert rag_service.chunk_text("   ", 100, 20) == []


def test_chunk_text_splits_long_text_with_overlap():
    paragraphs = [f"Paragraph {i} " + "word " * 40 for i in range(6)]
    chunks = rag_service.chunk_text("\n\n".join(paragraphs), size=500, overlap=80)
    assert len(chunks) > 1
    assert all(len(c) <= 500 + 80 + 5 for c in chunks)
    # consecutive chunks share text, so nothing is cut in half at a boundary
    for prev, nxt in zip(chunks, chunks[1:]):
        assert prev[-30:].split()[-1] in nxt


def test_chunk_text_hard_splits_a_single_huge_sentence():
    chunks = rag_service.chunk_text("x" * 2500, size=1000, overlap=0)
    assert len(chunks) == 3
    assert "".join(chunks) == "x" * 2500


# ------------------------------------------------------------------ indexing


def test_sync_index_adds_updates_and_removes(client, db_session):
    signup(client, email="idx@example.com")
    student = _student(db_session, "idx@example.com")
    subject, deadlocks, _ = _seed_os_book(db_session, student.id)

    first = rag_service.sync_index(db_session, student.id)
    assert first["added"] == 2
    assert rag_service.sync_index(db_session, student.id)["unchanged"] == 2

    deadlocks.content = DEADLOCK_TEXT + "\n\nBanker's algorithm avoids deadlock."
    db_session.commit()
    second = rag_service.sync_index(db_session, student.id)
    assert second["updated"] == 1
    texts = [c.text for c in db_session.query(DocumentChunk).filter_by(source_id=deadlocks.id)]
    assert any("Banker" in t for t in texts)

    deadlock_id = deadlocks.id
    db_session.delete(deadlocks)
    db_session.commit()
    assert rag_service.sync_index(db_session, student.id)["removed"] == 1
    assert db_session.query(DocumentChunk).filter_by(source_id=deadlock_id, source_type="chapter").count() == 0


def test_study_document_pages_and_past_papers_are_indexed(client, db_session):
    signup(client, email="src@example.com")
    student = _student(db_session, "src@example.com")
    subject, *_ = _seed_os_book(db_session, student.id)
    db_session.add(
        StudyDocument(
            student_id=student.id, filename="cn-notes.pdf", mime_type="application/pdf",
            page_count=2, pages=["Intro to networks.", TCP_TEXT],
        )
    )
    paper = QuestionPaper(subject_id=subject.id, paper_type="midterm", source="past", title="OS Midterm 2025")
    generated = QuestionPaper(subject_id=subject.id, paper_type="midterm", source="generated", title="Practice")
    db_session.add_all([paper, generated])
    db_session.flush()
    db_session.add_all([
        PastPaperQuestion(paper_id=paper.id, number="2a", text="State the conditions for deadlock.", marks=5, order=1),
        PastPaperQuestion(paper_id=generated.id, number="1", text="Generated deadlock question", marks=5, order=1),
    ])
    db_session.commit()

    passages = rag_service.retrieve(db_session, student.id, "why does the sender need a timer")
    assert passages[0].source_type == rag_service.SOURCE_STUDY_DOCUMENT
    assert passages[0].page == 2

    sources = {c.source_type for c in db_session.query(DocumentChunk).filter_by(student_id=student.id)}
    assert sources == {"chapter", "study_document", "past_paper"}
    titles = [c.title for c in db_session.query(DocumentChunk).filter_by(source_type="past_paper")]
    assert titles == ["Operating Systems / OS Midterm 2025"]  # generated papers are not material


# ------------------------------------------------------------------ retrieval


def test_keyword_retrieval_ranks_the_relevant_chapter_first(client, db_session):
    signup(client, email="kw@example.com")
    student = _student(db_session, "kw@example.com")
    _, deadlocks, _ = _seed_os_book(db_session, student.id)

    passages = rag_service.retrieve(db_session, student.id, "what is circular wait in deadlocks?")
    assert passages and passages[0].source_id == deadlocks.id
    assert "keyword" in passages[0].matched_by


def test_retrieval_never_crosses_students(client, db_session):
    signup(client, email="a@example.com")
    signup(client, email="b@example.com")
    owner = _student(db_session, "a@example.com")
    other = _student(db_session, "b@example.com")
    _seed_os_book(db_session, owner.id)

    assert rag_service.retrieve(db_session, other.id, "deadlock circular wait") == []


def test_chapter_reference_surfaces_that_chapter(client, db_session):
    signup(client, email="ch@example.com")
    student = _student(db_session, "ch@example.com")
    _, _, scheduling = _seed_os_book(db_session, student.id)

    passages = rag_service.retrieve(db_session, student.id, "help me with chapter 2 exercise")
    assert passages[0].source_id == scheduling.id
    assert "chapter_reference" in passages[0].matched_by


def test_embeddings_find_passages_with_no_shared_keywords(client, db_session):
    signup(client, email="sem@example.com")
    student = _student(db_session, "sem@example.com")
    _, deadlocks, _ = _seed_os_book(db_session, student.id)
    embedder = BagOfWordsEmbedder()

    rag_service.sync_index(db_session, student.id)
    assert rag_service.embed_pending(db_session, student.id, embedder=embedder) == 2

    # "stuck" appears in no chunk; only the embedding connects it to deadlocks
    question = "my programs are all stuck"
    assert rag_service.retrieve(db_session, student.id, question) == []
    passages = rag_service.retrieve(db_session, student.id, question, embedder=embedder)
    assert passages[0].source_id == deadlocks.id
    assert passages[0].matched_by == ["semantic"]


def test_failed_embedder_backs_off_and_keyword_search_still_works(client, db_session):
    signup(client, email="down@example.com")
    student = _student(db_session, "down@example.com")
    _seed_os_book(db_session, student.id)

    class DownEmbedder(BagOfWordsEmbedder):
        def _embed(self, texts, is_query):
            self.calls += 1
            raise ConnectionError("embedding server down")

    embedder = DownEmbedder()
    rag_service.sync_index(db_session, student.id)
    assert rag_service.embed_pending(db_session, student.id, embedder=embedder) == 0
    assert not embedder.available
    assert rag_service.embed_pending(db_session, student.id, embedder=embedder) == 0
    assert embedder.calls == 1  # cooling down, not retrying on every request

    passages = rag_service.retrieve(db_session, student.id, "round robin quantum", embedder=embedder)
    assert passages and "Round robin" in passages[0].text


def test_build_rag_context_labels_and_respects_budget(client, db_session):
    signup(client, email="ctx@example.com")
    student = _student(db_session, "ctx@example.com")
    _seed_os_book(db_session, student.id)
    passages = rag_service.retrieve(db_session, student.id, "deadlock process scheduling")

    context, sources = rag_service.build_rag_context(passages, budget=10_000)
    assert "[S1]" in context and "cite" in context
    assert [s["label"] for s in sources] == [f"S{i}" for i in range(1, len(sources) + 1)]

    tight, tight_sources = rag_service.build_rag_context(passages, budget=100)
    assert len(tight_sources) == 1 and "[...]" in tight


# ------------------------------------------------------------------ API


def test_mentor_reply_is_grounded_and_returns_sources(client, db_session, monkeypatch):
    token = signup(client, email="mentor@example.com")
    student = _student(db_session, "mentor@example.com")
    _seed_os_book(db_session, student.id)
    captured = {}

    class StubLLM:
        def chat(self, messages, context):
            captured["context"] = context
            return "Deadlock needs all four conditions [S1]."

    monkeypatch.setattr("app.api.routes.mentor.get_llm_service", lambda: StubLLM())
    response = client.post(
        "/mentor/messages", headers={"Authorization": f"Bearer {token}"},
        json={"content": "Explain the conditions for deadlock"},
    )
    assert response.status_code == 201, response.text
    assert "hold and wait" in captured["context"]

    reply = response.json()["messages"][-1]
    assert reply["role"] == "assistant"
    assert reply["sources"][0]["label"] == "S1"
    assert reply["sources"][0]["title"] == "Operating Systems / Chapter 3: Deadlocks"

    # sources persist with the message
    history = client.get("/mentor/messages/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert history["messages"][-1]["sources"][0]["source_type"] == "chapter"
    assert history["messages"][0]["sources"] is None  # the student's own message


def test_mentor_still_answers_when_retrieval_fails(client, db_session, monkeypatch):
    token = signup(client, email="fail@example.com")

    def boom(*args, **kwargs):
        raise RuntimeError("index broken")

    class StubLLM:
        def chat(self, messages, context):
            return "Answer without passages."

    monkeypatch.setattr("app.api.routes.mentor.retrieve", boom)
    monkeypatch.setattr("app.api.routes.mentor.get_llm_service", lambda: StubLLM())
    response = client.post(
        "/mentor/messages", headers={"Authorization": f"Bearer {token}"}, json={"content": "hello"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["messages"][-1]["sources"] is None


def test_rag_endpoints(client, db_session):
    token = signup(client, email="api@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    student = _student(db_session, "api@example.com")
    _seed_os_book(db_session, student.id)

    reindex = client.post("/rag/reindex", headers=headers)
    assert reindex.status_code == 200, reindex.text
    assert reindex.json()["added"] == 2
    assert reindex.json()["status"]["total_chunks"] == 2

    hits = client.get("/rag/search", params={"q": "circular wait"}, headers=headers)
    assert hits.status_code == 200
    assert hits.json()[0]["title"].endswith("Deadlocks")

    status = client.get("/rag/status", headers=headers).json()
    assert status["chunks_by_source"] == {"chapter": 2}
    assert status["embedding_model"] is None

    assert client.get("/rag/search", params={"q": "x"}).status_code in (401, 403)


def test_weak_keyword_matches_are_not_offered(client, db_session):
    signup(client, email="noise@example.com")
    student = _student(db_session, "noise@example.com")
    _, deadlocks, scheduling = _seed_os_book(db_session, student.id)

    # "circular wait" is only in Deadlocks; Scheduling shares just the common word "process".
    passages = rag_service.retrieve(db_session, student.id, "what does circular wait mean for a process")
    assert [p.source_id for p in passages] == [deadlocks.id]


def test_semantic_matches_far_below_the_best_are_not_offered(client, db_session):
    signup(client, email="semnoise@example.com")
    student = _student(db_session, "semnoise@example.com")
    _, deadlocks, scheduling = _seed_os_book(db_session, student.id)

    class FixedEmbedder(BagOfWordsEmbedder):
        """Same-subject material: every chunk is fairly similar to every question."""

        def _embed(self, texts, is_query):
            out = []
            for t in texts:
                if is_query:
                    out.append([1.0, 0.0])
                elif "Deadlock" in t:
                    out.append([0.9, 0.44])  # cosine ~0.90
                else:
                    out.append([0.6, 0.8])  # cosine 0.60: above MIN_COSINE, far below the best
            return out

    embedder = FixedEmbedder()
    rag_service.sync_index(db_session, student.id)
    rag_service.embed_pending(db_session, student.id, embedder=embedder)
    passages = rag_service.retrieve(db_session, student.id, "zzz unrelated words", embedder=embedder)
    assert [p.source_id for p in passages] == [deadlocks.id]
