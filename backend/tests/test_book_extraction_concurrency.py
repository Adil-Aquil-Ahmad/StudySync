"""Proves a slow blocking LLM call inside the books route no longer freezes the server."""
import threading, time
from app.api.routes import books as books_route


def test_slow_extraction_does_not_block_other_requests(client, db_session, monkeypatch):
    from app.models.student import Student
    r = client.post("/auth/signup", json={
        "name": "Kid", "email": "block@example.com", "password": "password123",
        "education_level": "school", "grade": 6, "academic_year": "2026-27"})
    token = r.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": str(i), "title": f"Chapter {i}"} for i in range(1, 4)],
    }).json()["book_id"]

    class SlowLLM:
        def extract_document(self, prompt, file_bytes, mime_type):
            time.sleep(0.6)          # stands in for a real multi-second model call
            return "Extracted chapter text."

    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: SlowLLM())

    health_latency = []

    def hammer_health():
        time.sleep(0.2)              # while extraction is mid-flight
        start = time.monotonic()
        assert client.get("/health").status_code == 200
        health_latency.append(time.monotonic() - start)

    t = threading.Thread(target=hammer_health)
    t.start()
    resp = client.post(f"/books/{book_id}/extract-content", headers=headers,
                       files={"file": ("b.pdf", b"%PDF-1.4", "application/pdf")})
    t.join()

    assert resp.status_code == 200, resp.text
    # /health must answer promptly even though extraction is still running
    assert health_latency and health_latency[0] < 0.4, f"/health was blocked for {health_latency}"


def test_extraction_is_bounded_and_resumable(client, monkeypatch):
    r = client.post("/auth/signup", json={
        "name": "Kid2", "email": "batch@example.com", "password": "password123",
        "education_level": "school", "grade": 6, "academic_year": "2026-27"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": str(i), "title": f"Chapter {i}"} for i in range(1, 11)],
    }).json()["book_id"]

    class StubLLM:
        def extract_document(self, prompt, file_bytes, mime_type):
            return "Chapter text."

    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: StubLLM())
    files = {"file": ("b.pdf", b"%PDF-1.4", "application/pdf")}

    body = client.post(f"/books/{book_id}/extract-content", headers=headers, files=files).json()
    done = [c for c in body["chapters"] if c["has_content"]]
    assert len(done) == books_route.MAX_CHAPTERS_PER_REQUEST, "one request must not do the whole book"

    for _ in range(10):
        body = client.post(f"/books/{book_id}/extract-content", headers=headers, files=files).json()
        if all(c["has_content"] for c in body["chapters"]):
            break
    assert all(c["has_content"] for c in body["chapters"]), "repeat calls must finish the book"


def test_one_failing_chapter_keeps_the_others(client, monkeypatch):
    r = client.post("/auth/signup", json={
        "name": "Kid3", "email": "partial@example.com", "password": "password123",
        "education_level": "school", "grade": 6, "academic_year": "2026-27"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    book_id = client.post("/books/confirm", headers=headers, json={
        "book_title": "Ganita Prakash", "subject_code": "MATH", "grade": 6,
        "chapters": [{"number": str(i), "title": f"Chapter {i}"} for i in range(1, 4)],
    }).json()["book_id"]

    class FlakyLLM:
        def __init__(self): self.calls = 0
        def extract_document(self, prompt, file_bytes, mime_type):
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("model hiccup")
            return "Chapter text."

    monkeypatch.setattr("app.api.routes.books.get_llm_service", lambda: FlakyLLM())
    body = client.post(f"/books/{book_id}/extract-content", headers=headers,
                       files={"file": ("b.pdf", b"%PDF-1.4", "application/pdf")}).json()
    assert len([c for c in body["chapters"] if c["has_content"]]) == 2, "the good chapters must survive"
