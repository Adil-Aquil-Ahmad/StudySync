"""Retrieval-augmented grounding over the student's own material.

Pipeline (design doc §4.3.2):
    source text -> overlapping chunks -> (optional) embeddings -> per-student index
    question -> BM25 keyword scores  +  cosine similarity on embeddings
             -> reciprocal-rank fusion -> top-k passages, cited as [S1], [S2], ...

Sources indexed: book chapters (SyllabusTopic.content), Study Mode documents (one
entry per page, so citations carry page numbers) and imported past papers.

The index is kept in sync lazily: `sync_index` hashes every source and re-chunks only
what changed, so callers never have to remember to index on every write path. It runs
before each retrieval and after each upload. Embedding is slower and network-bound, so
it runs as a background task; until it finishes, keyword scoring alone finds passages.

Everything here is scoped to one student: a chunk can only ever be retrieved by the
student whose material it was cut from.
"""
from __future__ import annotations

import hashlib
import math
import logging
import re
from collections import Counter
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models.document_chunk import DocumentChunk
from app.models.question_paper import QuestionPaper
from app.models.study_document import StudyDocument
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic

logger = logging.getLogger(__name__)

SOURCE_CHAPTER = "chapter"
SOURCE_STUDY_DOCUMENT = "study_document"
SOURCE_PAST_PAPER = "past_paper"

# BM25 parameters (standard defaults).
BM25_K1 = 1.5
BM25_B = 0.75
# Reciprocal-rank-fusion constant: damps the influence of exact rank positions so a
# passage ranked well by both scorers beats one ranked first by only one of them.
RRF_K = 60
# A keyword hit scoring under this fraction of the best keyword hit is noise (it shares
# a common word like "process" and little else), so it is not offered to the model.
MIN_RELATIVE_BM25 = 0.2
# Below this cosine similarity a passage is considered unrelated to the question.
MIN_COSINE = 0.3
# Embeddings of material from one subject sit close together (0.5-0.7 is typical for
# every chapter of a course), so an absolute floor admits everything. Keep only passages
# within this margin of the best semantic match. Starting value - tune on real use.
SEMANTIC_MARGIN = 0.10
# An explicit "chapter 6" in the question outweighs any similarity score.
CHAPTER_REFERENCE_BOOST = 1.0
SNIPPET_CHARS = 240

CHAPTER_REFERENCE = re.compile(r"\b(?:chapter|chap|ch|unit|lesson)\s*\.?\s*-?\s*(\d{1,3})\b", re.IGNORECASE)
WORD_RE = re.compile(r"[a-z0-9]+")
STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "in", "on", "to", "for", "with", "my", "me", "is",
    "are", "was", "were", "be", "what", "how", "why", "when", "which", "who", "can", "you",
    "help", "explain", "from", "please", "give", "about", "this", "that", "it", "do", "does",
    "i", "we", "by", "as", "at", "if", "so", "not", "no", "yes", "tell", "us", "its", "into",
    "all", "any", "some", "have", "has", "had", "will", "would", "should", "could", "there",
    "their", "they", "them", "then", "than", "also", "just", "get", "got", "very", "more",
    "most", "such", "only", "other", "your", "our", "his", "her", "she", "he", "am", "been",
}


# --------------------------------------------------------------------------- chunking


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Split text into ~`size`-character chunks on paragraph/sentence boundaries, each
    starting with the last ~`overlap` characters of the previous one so an explanation
    that straddles a boundary is still whole in at least one chunk."""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]

    # Units no longer than `size`: paragraphs, else sentences, else hard slices.
    units: list[str] = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= size:
            units.append(paragraph)
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
            while len(sentence) > size:
                units.append(sentence[:size])
                sentence = sentence[size:]
            if sentence.strip():
                units.append(sentence.strip())

    chunks: list[str] = []
    current = ""
    for unit in units:
        candidate = f"{current}\n\n{unit}" if current else unit
        if len(candidate) <= size or not current:
            current = candidate
            continue
        chunks.append(current)
        tail = current[-overlap:] if overlap > 0 else ""
        if tail and " " in tail:
            tail = tail[tail.index(" ") + 1 :]  # start the overlap on a word boundary
        current = f"{tail} {unit}".strip() if tail else unit
    if current:
        chunks.append(current)
    return chunks


# --------------------------------------------------------------------------- sources


@dataclass
class _Source:
    source_type: str
    source_id: int
    subject_id: int | None
    title: str
    chapter_number: str | None
    # (page number or None, text) - one entry per page where pages are known.
    parts: list[tuple[int | None, str]] = field(default_factory=list)

    @property
    def digest(self) -> str:
        h = hashlib.sha256()
        h.update(self.title.encode())
        for page, text in self.parts:
            h.update(f"\x00{page}\x00".encode())
            h.update(text.encode())
        return h.hexdigest()


def _chapter_number(module: str | None) -> str | None:
    match = re.search(r"\d+", module or "")
    return match.group(0) if match else None


def _collect_sources(db: Session, student_id: int) -> list[_Source]:
    sources: list[_Source] = []

    topics = (
        db.query(SyllabusTopic)
        .join(Subject, Subject.id == SyllabusTopic.subject_id)
        .filter(Subject.student_id == student_id, SyllabusTopic.content.isnot(None))
        .all()
    )
    for topic in topics:
        if not (topic.content or "").strip():
            continue
        subject_name = topic.subject.name if topic.subject else ""
        label = f"Chapter {topic.module}: {topic.title}" if topic.module else topic.title
        if topic.module and str(topic.module).lower().startswith(("chapter", "unit", "lesson")):
            label = f"{topic.module}: {topic.title}"
        start_page = getattr(topic, "start_page", None)
        sources.append(
            _Source(
                SOURCE_CHAPTER,
                topic.id,
                topic.subject_id,
                f"{subject_name} / {label}" if subject_name else label,
                _chapter_number(topic.module),
                [(start_page + 1 if start_page is not None else None, topic.content)],
            )
        )

    for document in db.query(StudyDocument).filter(StudyDocument.student_id == student_id).all():
        parts = [(i, page) for i, page in enumerate(document.pages or [], start=1) if (page or "").strip()]
        if parts:
            sources.append(_Source(SOURCE_STUDY_DOCUMENT, document.id, None, document.filename, None, parts))

    papers = (
        db.query(QuestionPaper)
        .join(Subject, Subject.id == QuestionPaper.subject_id)
        .filter(Subject.student_id == student_id, QuestionPaper.source == "past")
        .all()
    )
    for paper in papers:
        lines = []
        for q in paper.questions:
            marks = f" [{q.marks:g} marks]" if q.marks else ""
            section = f" ({q.section})" if q.section else ""
            lines.append(f"Q{q.number}{section}{marks}: {q.text}")
        if lines:
            subject = db.get(Subject, paper.subject_id)
            title = f"{subject.name} / {paper.title}" if subject else paper.title
            sources.append(
                _Source(SOURCE_PAST_PAPER, paper.id, paper.subject_id, title, None, [(None, "\n\n".join(lines))])
            )
    return sources


# --------------------------------------------------------------------------- indexing


def sync_index(db: Session, student_id: int) -> dict[str, int]:
    """Bring the student's chunk index in line with their current material.

    Unchanged sources are left alone (their embeddings survive); changed ones are
    re-chunked; sources that no longer exist lose their chunks. Commits."""
    from app.core.config import get_settings

    settings = get_settings()
    sources = {(s.source_type, s.source_id): s for s in _collect_sources(db, student_id)}
    digests = {key: s.digest for key, s in sources.items()}

    indexed: dict[tuple[str, int], set[str]] = {}
    for source_type, source_id, source_hash in (
        db.query(DocumentChunk.source_type, DocumentChunk.source_id, DocumentChunk.source_hash)
        .filter(DocumentChunk.student_id == student_id)
        .distinct()
        .all()
    ):
        indexed.setdefault((source_type, source_id), set()).add(source_hash)

    stats = {"added": 0, "updated": 0, "removed": 0, "unchanged": 0}

    for key in indexed:
        if key not in sources:
            stats["removed"] += 1
            _delete_chunks(db, student_id, key)

    for key, source in sources.items():
        digest = digests[key]
        existing = indexed.get(key)
        if existing == {digest}:
            stats["unchanged"] += 1
            continue
        if existing:
            stats["updated"] += 1
            _delete_chunks(db, student_id, key)
        else:
            stats["added"] += 1
        index = 0
        for page, text in source.parts:
            for piece in chunk_text(text, settings.rag_chunk_chars, settings.rag_chunk_overlap):
                db.add(
                    DocumentChunk(
                        student_id=student_id,
                        subject_id=source.subject_id,
                        source_type=source.source_type,
                        source_id=source.source_id,
                        source_hash=digest,
                        title=source.title[:300],
                        chapter_number=source.chapter_number,
                        page=page,
                        chunk_index=index,
                        text=piece,
                    )
                )
                index += 1

    db.commit()
    return stats


def _delete_chunks(db: Session, student_id: int, key: tuple[str, int]) -> None:
    db.query(DocumentChunk).filter(
        DocumentChunk.student_id == student_id,
        DocumentChunk.source_type == key[0],
        DocumentChunk.source_id == key[1],
    ).delete(synchronize_session=False)


def embed_pending(db: Session, student_id: int, embedder=None, limit: int = 512) -> int:
    """Embed chunks that have no vector from the current model. Returns how many."""
    if embedder is None:
        from app.services.embedding_service import get_embedder

        embedder = get_embedder()
    if embedder is None or not embedder.available:
        return 0

    chunks = (
        db.query(DocumentChunk)
        .filter(
            DocumentChunk.student_id == student_id,
            (DocumentChunk.embedding_model.is_(None)) | (DocumentChunk.embedding_model != embedder.name),
        )
        .order_by(DocumentChunk.id)
        .limit(limit)
        .all()
    )
    done = 0
    batch = 32
    for i in range(0, len(chunks), batch):
        group = chunks[i : i + batch]
        vectors = embedder.embed([f"{c.title}\n{c.text}" for c in group])
        if vectors is None:
            break
        for chunk, vector in zip(group, vectors):
            chunk.embedding = vector
            chunk.embedding_model = embedder.name
        db.commit()
        done += len(group)
    return done


def embed_pending_in_background(student_id: int) -> None:
    """BackgroundTasks entry point: own session, never raises."""
    from app.services.embedding_service import get_embedder

    if get_embedder() is None:
        return
    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        embed_pending(db, student_id)
    except Exception:
        db.rollback()
    finally:
        db.close()


def refresh_after_upload(db: Session, student_id: int, background_tasks=None) -> None:
    """Call after new material is saved: index it now, embed it in the background.
    Never raises - a failed index refresh must not fail the upload that triggered it
    (the next retrieval re-syncs anyway)."""
    try:
        sync_index(db, student_id)
    except Exception:
        db.rollback()
        return
    if background_tasks is not None:
        background_tasks.add_task(embed_pending_in_background, student_id)


def index_status(db: Session, student_id: int) -> dict:
    from app.services.embedding_service import get_embedder

    embedder = get_embedder()
    by_type: Counter[str] = Counter()
    embedded = 0
    total = 0
    for source_type, model in (
        db.query(DocumentChunk.source_type, DocumentChunk.embedding_model)
        .filter(DocumentChunk.student_id == student_id)
        .all()
    ):
        by_type[source_type] += 1
        total += 1
        if embedder is not None and model == embedder.name:
            embedded += 1
    return {
        "total_chunks": total,
        "embedded_chunks": embedded,
        "chunks_by_source": dict(by_type),
        "embedding_model": embedder.name if embedder else None,
        "embedder_available": bool(embedder and embedder.available),
    }


# --------------------------------------------------------------------------- scoring


def tokenize(text: str) -> list[str]:
    tokens = []
    for word in WORD_RE.findall((text or "").lower()):
        if word in STOPWORDS or len(word) < 2:
            continue
        if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]  # crude plural folding: "deadlocks" ~ "deadlock"
        tokens.append(word)
    return tokens


def _bm25_scores(query_tokens: list[str], docs: list[list[str]]) -> list[float]:
    if not query_tokens or not docs:
        return [0.0] * len(docs)
    n = len(docs)
    avg_len = (sum(len(d) for d in docs) / n) or 1.0
    doc_freq: Counter[str] = Counter()
    for d in docs:
        doc_freq.update(set(d))
    unique_query = set(query_tokens)
    scores = []
    for d in docs:
        tf = Counter(d)
        length = len(d)
        score = 0.0
        for term in unique_query:
            f = tf.get(term)
            if not f:
                continue
            idf = math.log(1 + (n - doc_freq[term] + 0.5) / (doc_freq[term] + 0.5))
            score += idf * (f * (BM25_K1 + 1)) / (f + BM25_K1 * (1 - BM25_B + BM25_B * length / avg_len))
        scores.append(score)
    return scores


def _cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


# --------------------------------------------------------------------------- retrieval


@dataclass
class RetrievedPassage:
    chunk_id: int
    source_type: str
    source_id: int
    title: str
    page: int | None
    text: str
    score: float
    matched_by: list[str]

    def as_source(self, label: str) -> dict:
        snippet = re.sub(r"\s+", " ", self.text).strip()
        if len(snippet) > SNIPPET_CHARS:
            snippet = snippet[:SNIPPET_CHARS].rsplit(" ", 1)[0] + "..."
        return {
            "label": label,
            "source_type": self.source_type,
            "source_id": self.source_id,
            "title": self.title,
            "page": self.page,
            "snippet": snippet,
        }


def retrieve(
    db: Session,
    student_id: int,
    question: str,
    k: int | None = None,
    embedder=None,
    sync: bool = True,
) -> list[RetrievedPassage]:
    """Top-k passages from this student's material for the question, best first."""
    from app.core.config import get_settings

    settings = get_settings()
    k = k or settings.rag_top_k
    if sync:
        sync_index(db, student_id)

    chunks = db.query(DocumentChunk).filter(DocumentChunk.student_id == student_id).all()
    if not chunks or not question.strip():
        return []

    fused: dict[int, float] = {}
    matched: dict[int, list[str]] = {}

    def add_ranking(name: str, ranked: list[tuple[float, int]]) -> None:
        for rank, (_score, idx) in enumerate(ranked):
            fused[idx] = fused.get(idx, 0.0) + 1.0 / (RRF_K + rank + 1)
            matched.setdefault(idx, []).append(name)

    # Keyword scoring - always available, catches exact terms, symbols and names.
    bm25 = _bm25_scores(tokenize(question), [tokenize(f"{c.title} {c.text}") for c in chunks])
    best = max(bm25, default=0.0)
    add_ranking(
        "keyword",
        sorted(((s, i) for i, s in enumerate(bm25) if s > 0 and s >= best * MIN_RELATIVE_BM25), reverse=True),
    )

    # Semantic scoring - when this student's chunks carry vectors from the current model.
    if embedder is None:
        from app.services.embedding_service import get_embedder

        embedder = get_embedder()
    if embedder is not None and any(c.embedding_model == embedder.name for c in chunks):
        query_vectors = embedder.embed([question], is_query=True)
        if query_vectors:
            q = query_vectors[0]
            sims = [
                (_cosine(q, c.embedding), i)
                for i, c in enumerate(chunks)
                if c.embedding and c.embedding_model == embedder.name
            ]
            best_sim = max((s for s, _ in sims), default=0.0)
            floor = max(MIN_COSINE, best_sim - SEMANTIC_MARGIN)
            add_ranking("semantic", sorted((s for s in sims if s[0] >= floor), reverse=True))

    # Graph-guided expansion (OKF knowledge graph): a question naming a concept also
    # draws on the chapter that teaches it and the chapters it builds on, even when the
    # question shares few literal words with their text. Fused as one more ranking, so
    # it adds candidates without overriding passages that match directly.
    try:
        from app.services.knowledge_service import topic_weights_for_question

        weights = topic_weights_for_question(db, student_id, set(tokenize(question)))
    except Exception:
        weights = {}
    if weights:
        graph_ranked = sorted(
            (
                (weights[c.source_id] / (1 + c.chunk_index), i)
                for i, c in enumerate(chunks)
                if c.source_type == SOURCE_CHAPTER and c.source_id in weights
            ),
            reverse=True,
        )
        add_ranking("graph", graph_ranked[: k * 2])

    # "Chapter 6" names its target outright: surface that chapter's opening passages
    # even when the rest of the question shares no words with them.
    numbers = {m.group(1) for m in CHAPTER_REFERENCE.finditer(question)}
    if numbers:
        for i, c in enumerate(chunks):
            if c.source_type == SOURCE_CHAPTER and c.chapter_number in numbers:
                fused[i] = fused.get(i, 0.0) + CHAPTER_REFERENCE_BOOST / (1 + c.chunk_index)
                matched.setdefault(i, []).append("chapter_reference")

    ranked = sorted(fused.items(), key=lambda item: (-item[1], chunks[item[0]].id))[:k]
    return [
        RetrievedPassage(
            chunk_id=chunks[i].id,
            source_type=chunks[i].source_type,
            source_id=chunks[i].source_id,
            title=chunks[i].title,
            page=chunks[i].page,
            text=chunks[i].text,
            score=round(score, 5),
            matched_by=matched.get(i, []),
        )
        for i, score in ranked
    ]


def build_rag_context(passages: list[RetrievedPassage], budget: int | None = None) -> tuple[str, list[dict]]:
    """Render passages as labelled prompt context. Returns (prompt text, sources),
    where sources are what the UI shows as citations - only those that fit the budget."""
    if not passages:
        return "", []
    if budget is None:
        from app.core.config import get_settings

        budget = get_settings().rag_context_chars

    blocks = [
        "",
        "RETRIEVED PASSAGES (from the student's own material). Base the answer on these "
        "where they are relevant and cite them inline as [S1], [S2]. If they do not cover "
        "the question, say so briefly and answer from general knowledge.",
    ]
    sources: list[dict] = []
    used = 0
    for passage in passages:
        remaining = budget - used
        if remaining <= 200 and sources:
            break
        text = passage.text if len(passage.text) <= remaining else passage.text[:remaining] + " [...]"
        label = f"S{len(sources) + 1}"
        where = f", page {passage.page}" if passage.page else ""
        blocks.append(f"\n[{label}] {passage.title}{where}\n{text}")
        sources.append(passage.as_source(label))
        used += len(text)
    return "\n".join(blocks), sources


# --------------------------------------------------------------------------- topic material

def material_for_topic(db: Session, student_id: int, topic, budget: int = 8000) -> str:
    """The student's own text for a topic, for writing quiz and paper questions.

    A book chapter carries its text, so that is used directly. A topic imported from a
    syllabus has only a title, so the best-matching passages from everything the student
    has uploaded (books, notes, past papers) stand in. Empty only when the student has no
    material on it at all.
    """
    own = (getattr(topic, "content", None) or "").strip()
    if own:
        return own

    query = " ".join(part for part in (topic.title, getattr(topic, "description", None) or "") if part)
    try:
        passages = retrieve(db, student_id, query, k=8)
    except Exception:  # retrieval is an enrichment; generation still works without it
        logger.warning("Could not retrieve material for topic %s", getattr(topic, "id", "?"), exc_info=True)
        return ""

    parts, used = [], 0
    for passage in passages:
        text = re.sub(r"\s+", " ", passage.text).strip()
        if not text:
            continue
        block = f"[From {passage.title}] {text}"
        if used + len(block) > budget:
            break
        parts.append(block)
        used += len(block)
    return "\n\n".join(parts)
