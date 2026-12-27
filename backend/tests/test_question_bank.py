"""The question bank keeps quizzes, the daily lock quiz and papers working when no AI
key does, and the provider chain moves on through every key before giving up."""
import shutil

import pymupdf
import pytest

from app.models.quiz import Quiz
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.services import question_bank_service as bank
from app.services.llm_service import ChainLLMService, LLMService, split_keys
from tests.conftest import signup

CHAPTER_PAGE = """
<html><head><title>Exploring Magnets Class 6 Extra Questions - Site</title></head><body>
<nav><a href="/x">Menu link</a> Question 99. Not a real question?</nav>
<div class="entry-content">
<h1>Exploring Magnets Class 6 Extra Questions</h1>
<h2>Very Short Answer Type Questions</h2>
<p><strong>Question 1.</strong><br>Which materials are attracted to a magnet?</p>
<p><strong>Answer:</strong><br>Iron, nickel and cobalt.</p>
<p><strong>Question 2.</strong><br>Write the name of the natural magnet.</p>
<p><strong>Answer:</strong><br>Lodestone</p>
<p><strong>Question 3.</strong><br>Shade the parts of the figure that are magnetic.</p>
<p><strong>Answer:</strong><br>(see picture)</p>
<h2>Multiple Choice Questions</h2>
<p>Question 1.<br>Like poles of two magnets<br>(a) attract<br>(b) repel<br>(c) do nothing<br>(d) melt</p>
<p>Answer:<br>(b) repel</p>
<p>Question 2.<br>A compass needle points north-south.</p><p>Answer: True</p>
<h2>Short Answer Type Questions</h2>
<p>Question 1.<br>Write these as mixed fractions: (a) \\(\\frac{8}{3}\\) (b) \\(\\frac{12}{7}\\)</p>
<p>Answer:<br>(a) 2\\(\\frac{2}{3}\\) (b) 1\\(\\frac{5}{7}\\)</p>
</div>
<footer>Question 50. Footer noise?</footer>
</body></html>
"""

INDEX_PAGE = """
<html><body><div class="entry-content"><h1>Class 6 Science Extra Questions</h1><ul>
<li><a href="https://example.org/exploring-magnets-class-6-extra-questions/">Exploring Magnets Class 6 Extra Questions</a></li>
<li><a href="https://example.org/beyond-earth-class-6-extra-questions/">Beyond Earth Class 6 Extra Questions</a></li>
<li><a href="https://example.org/class-6-science-chapter-4-hindi/">Exploring Magnets Class 6 Important Questions in Hindi</a></li>
<li><a href="https://example.org/knowing-our-numbers/">Knowing Our Numbers Class 6 Extra Questions</a></li>
</ul></div></body></html>
"""

CHAPTER_TEXT = """4.1 Magnets around us
A magnet attracts iron objects. Magnets are used in many things around us.
Lodestone is a natural magnet that was found long ago. Every magnet has a north pole and a south pole.
The poles of a magnet are where the attraction is strongest. Like poles repel each other while unlike poles attract.
A freely suspended magnet always comes to rest in the north south direction. This property is used in a compass.
Iron, nickel and cobalt are magnetic materials. Plastic, wood and rubber are non-magnetic materials.
A compass is a small magnet used to find directions. Sailors used the compass to find directions at sea.
Let us enhance our learning
1. Which of the following materials are attracted by a magnet: iron nail, plastic scale, cork?
2.
Why does a magnet suspended freely always point in the north south direction?
3. Fill in the blanks: Like poles of two magnets ______ each other.
Keep the curiosity alive
1. How would you find the poles of a magnet whose markings have worn off?
4.2 Making a magnet
This line belongs to the next section and is not a question.
"""


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def test_a_chapter_page_becomes_questions_with_answers_and_types():
    page = bank.page_from_html(CHAPTER_PAGE, "https://example.org/magnets/")
    items = bank.parse_qa_text(page.text, page.url)
    texts = [i.text for i in items]

    assert "Which materials are attracted to a magnet?" in texts
    assert all("Not a real question" not in t and "Footer noise" not in t for t in texts)  # article only
    assert not any("Shade" in t for t in texts)  # needs a picture we do not have

    mcq = next(i for i in items if i.text.startswith("Like poles"))
    assert mcq.type == "mcq" and mcq.options == ["attract", "repel", "do nothing", "melt"] and mcq.answer == "repel"
    true_false = next(i for i in items if "compass needle" in i.text)
    assert true_false.options == ["True", "False"] and true_false.answer == "True"
    fractions = next(i for i in items if "mixed fractions" in i.text)
    assert "8/3" in fractions.text and "2 2/3" in fractions.answer  # a mixed number, not 22/3
    assert fractions.marks == 3.0
    assert next(i for i in items if "natural magnet" in i.text).answer == "Lodestone"


def test_plain_numbered_text_is_parsed_when_it_never_says_question():
    items = bank.parse_qa_text(
        "1. What is a magnet?\nAnswer: A material that attracts iron.\n2. Name a magnetic material.\nAns: Nickel"
    )
    assert [i.answer for i in items] == ["A material that attracts iron.", "Nickel"]


def test_an_index_page_links_each_chapter_and_skips_hindi_and_other_books():
    page = bank.page_from_html(INDEX_PAGE, "https://example.org/class-6-science/")

    class Topic:
        def __init__(self, id, title):
            self.id, self.title = id, title

    topics = [Topic(1, "Exploring Magnets"), Topic(2, "Beyond Earth"), Topic(3, "Materials Around Us")]
    assert bank.chapter_links(page, topics) == {
        1: "https://example.org/exploring-magnets-class-6-extra-questions/",
        2: "https://example.org/beyond-earth-class-6-extra-questions/",
    }


def test_the_books_own_exercises_are_read_from_its_text():
    items = bank.extract_book_questions(CHAPTER_TEXT)
    texts = [i.text for i in items]
    assert len(items) == 4
    assert texts[1].startswith("Why does a magnet suspended freely")  # number on its own line
    assert "How would you find the poles" in texts[3]
    assert not any("next section" in t for t in texts)
    assert all(i.answer is None for i in items)


def test_fill_in_the_blanks_come_from_the_chapter_and_have_one_right_option():
    items = bank.cloze_questions(CHAPTER_TEXT, 4, seed=7)
    assert items
    for item in items:
        assert "_____" in item.text
        assert item.answer in item.options and len(set(item.options)) == 4


def test_keyword_marking_rewards_the_key_facts_not_the_wording():
    reference = "Iron, nickel and cobalt are attracted by a magnet."
    assert bank.keyword_mark(reference, "a magnet pulls iron nickel and cobalt") == 1.0
    assert bank.keyword_mark(reference, "wood and plastic") == 0.0
    assert 0 < bank.keyword_mark(reference, "only iron") < 1
    assert bank.keyword_mark("Lodestone", "lodestone") == 1.0


# ---------------------------------------------------------------------------
# Keys
# ---------------------------------------------------------------------------


class _Provider(LLMService):
    def __init__(self, name, fail=False):
        self.name, self.fail, self.calls = name, fail, 0

    def generate(self, prompt, context, temperature=None):
        self.calls += 1
        if self.fail:
            raise RuntimeError(f"{self.name} quota reached")
        return self.name

    def chat(self, messages, context):
        return self.generate("", "")

    def evaluate_answer(self, question, student_answer):
        return {}

    def extract_document(self, prompt, file_bytes, mime_type):
        return self.generate("", "")


def test_the_chain_moves_through_every_key_and_remembers_the_one_that_worked():
    first, second, third = _Provider("gemini-1", fail=True), _Provider("gemini-2", fail=True), _Provider("groq-1")
    chain = ChainLLMService([("gemini-1", first), ("gemini-2", second), ("groq-1", third)])
    assert chain.generate("p", "c") == "groq-1"
    assert chain.generate("p", "c") == "groq-1"
    assert (first.calls, second.calls, third.calls) == (1, 1, 2)  # dead keys are not retried every time

    third.fail = True
    with pytest.raises(RuntimeError, match="Every AI key failed"):
        chain.generate("p", "c")


def test_keys_from_single_and_list_settings_are_merged_without_repeats():
    assert split_keys("a", "", "b, c", "a,d") == ["a", "b", "c", "d"]


def test_several_keys_build_one_chain(monkeypatch):
    from app.core.config import get_settings
    from app.services import llm_service

    settings = get_settings()
    for name, value in {
        "gemini_api_key": "", "gemini_api_key_2": "", "gemini_api_key_3": "", "gemini_api_keys": "g1,g2",
        "groq_api_key": "", "groq_api_keys": "q1,q2,q3", "local_llm_base_url": "",
    }.items():
        monkeypatch.setattr(settings, name, value)
    service = llm_service._build_llm_service()
    assert isinstance(service, ChainLLMService)
    assert service.names == ["gemini-1", "gemini-2", "groq-1", "groq-2", "groq-3"]


# ---------------------------------------------------------------------------
# Through the API
# ---------------------------------------------------------------------------


def _book(client, db_session, email="bank@example.com"):
    from app.models.student import Student

    token = signup(client, email=email)
    student = db_session.query(Student).filter(Student.email == email).first()
    book = Subject(student_id=student.id, name="Curiosity", code="SCI", kind="book", grade=6)
    db_session.add(book)
    db_session.flush()
    magnets = SyllabusTopic(subject_id=book.id, title="Exploring Magnets", order=1, content=CHAPTER_TEXT)
    earth = SyllabusTopic(subject_id=book.id, title="Beyond Earth", order=2, content="")
    db_session.add_all([magnets, earth])
    db_session.commit()
    return {"Authorization": f"Bearer {token}"}, student, book, magnets, earth


class _DeadAI(LLMService):
    def generate(self, prompt, context, temperature=None):
        raise RuntimeError("Every AI key failed - gemini-1: quota")

    def chat(self, messages, context):
        raise RuntimeError("down")

    def evaluate_answer(self, question, student_answer):
        raise RuntimeError("down")

    def extract_document(self, prompt, file_bytes, mime_type):
        raise RuntimeError("down")


def test_pasted_questions_go_to_the_chosen_chapter_and_are_not_added_twice(client, db_session):
    headers, _student, book, magnets, _earth = _book(client, db_session)
    text = ("Question 1.\nWhat is a magnet?\nAnswer:\nA material that attracts iron.\n"
            "Question 2.\nName a natural magnet.\nAnswer:\nLodestone")
    first = client.post(f"/books/{book.id}/question-bank/text", headers=headers, json={"text": text, "topic_id": magnets.id})
    assert first.status_code == 200, first.text
    assert first.json()[0]["added"] == 2
    again = client.post(f"/books/{book.id}/question-bank/text", headers=headers, json={"text": text, "topic_id": magnets.id})
    assert again.json()[0]["added"] == 0

    summary = client.get(f"/books/{book.id}/question-bank", headers=headers).json()
    assert summary["total"] == 2
    chapter = next(c for c in summary["chapters"] if c["topic_id"] == magnets.id)
    assert chapter["with_answers"] == 2 and chapter["from_text"] == 2
    listed = client.get(f"/books/{book.id}/question-bank/chapters/{magnets.id}", headers=headers).json()
    assert [q["answer"] for q in listed] == ["A material that attracts iron.", "Lodestone"]


def test_a_whole_book_bank_is_split_at_the_chapter_names(client, db_session):
    headers, _student, book, _magnets, _earth = _book(client, db_session, "split@example.com")
    text = (
        "Exploring Magnets\nQuestion 1.\nWhat is a magnet?\nAnswer:\nIt attracts iron.\n"
        "Beyond Earth\nQuestion 1.\nWhat is our galaxy called?\nAnswer:\nThe Milky Way.\n"
    )
    results = client.post(f"/books/{book.id}/question-bank/text", headers=headers, json={"text": text}).json()
    assert {r["chapter"]: r["added"] for r in results} == {"Exploring Magnets": 1, "Beyond Earth": 1}


def test_another_students_book_bank_is_out_of_reach(client, db_session):
    _headers, _student, book, magnets, _earth = _book(client, db_session, "owner@example.com")
    other = {"Authorization": f"Bearer {signup(client, email='other@example.com')}"}
    assert client.get(f"/books/{book.id}/question-bank", headers=other).status_code == 404
    response = client.post(f"/books/{book.id}/question-bank/text", headers=other,
                           json={"text": "Question 1.\nWhat?\nAnswer: x", "topic_id": magnets.id})
    assert response.status_code == 404


def test_an_index_page_imports_every_matching_chapter(client, db_session, monkeypatch):
    headers, _student, book, _magnets, _earth = _book(client, db_session, "index@example.com")
    pages = {
        "https://example.org/class-6-science/": INDEX_PAGE,
        "https://example.org/exploring-magnets-class-6-extra-questions/": CHAPTER_PAGE,
        "https://example.org/beyond-earth-class-6-extra-questions/":
            "<div class='entry-content'><h1>Beyond Earth</h1>Question 1.<br>What is our galaxy?<br>Answer:<br>The Milky Way</div>",
    }
    fetched = []

    def fake_fetch(url):
        fetched.append(url)
        return bank.page_from_html(pages[url], url)

    monkeypatch.setattr(bank, "fetch_page", fake_fetch)
    response = client.post(f"/books/{book.id}/question-bank/url", headers=headers,
                           json={"url": "https://example.org/class-6-science/"})
    assert response.status_code == 200, response.text
    added = {r["chapter"]: r["added"] for r in response.json()}
    assert added["Exploring Magnets"] >= 5 and added["Beyond Earth"] == 1
    assert not any("hindi" in u or "knowing" in u for u in fetched)


def test_addresses_inside_the_network_are_refused():
    with pytest.raises(ValueError, match="inside this network"):
        bank.fetch_page("http://127.0.0.1:8000/admin")
    with pytest.raises(ValueError, match="http"):
        bank.fetch_page("file:///etc/passwd")


def test_quiz_comes_from_the_bank_when_every_key_has_run_out(client, db_session, monkeypatch):
    headers, student, _book_row, magnets, _earth = _book(client, db_session, "offlinequiz@example.com")
    bank.save_items(db_session, student.id, magnets.id, bank.parse_qa_text(bank.page_from_html(CHAPTER_PAGE).text), "web")
    db_session.commit()
    monkeypatch.setattr("app.api.routes.quizzes.get_llm_service", lambda: _DeadAI())

    response = client.post("/quizzes/generate", headers=headers, json={"topic_id": magnets.id})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["difficulty_reason"] == bank.BACKUP_NOTE
    assert len(body["questions"]) >= 4
    quiz = db_session.get(Quiz, body["id"])
    assert all(q.correct_answer for q in quiz.questions)  # everything can be marked offline


def test_quiz_still_fails_clearly_when_there_is_nothing_to_fall_back_on(client, db_session, monkeypatch):
    headers, _student, _book_row, _magnets, earth = _book(client, db_session, "nothing@example.com")
    monkeypatch.setattr("app.api.routes.quizzes.get_llm_service", lambda: _DeadAI())
    response = client.post("/quizzes/generate", headers=headers, json={"topic_id": earth.id})
    assert response.status_code == 503
    assert "question bank" in response.json()["detail"]


def test_paper_comes_from_the_bank_when_every_key_has_run_out(client, db_session, monkeypatch):
    headers, student, book, magnets, _earth = _book(client, db_session, "offlinepaper@example.com")
    bank.add_book_exercises(db_session, student.id, [magnets])
    bank.save_items(db_session, student.id, magnets.id, bank.parse_qa_text(bank.page_from_html(CHAPTER_PAGE).text), "web")
    db_session.commit()
    monkeypatch.setattr("app.api.routes.question_papers.get_llm_service", lambda: _DeadAI())

    response = client.post("/question-papers/generate", headers=headers, json={
        "subject_id": book.id, "paper_type": "unit_test", "topic_ids": [magnets.id],
        "blueprint": {"total_marks": 10, "scheme": [{"marks": 1, "count": 4}, {"marks": 3, "count": 2}]},
    })
    assert response.status_code == 201, response.text
    paper = response.json()
    assert "question bank" in paper["title"]
    assert [q["marks"] for q in paper["questions"]] == [1, 1, 1, 1, 3, 3]


def test_short_answers_are_marked_offline_when_the_ai_is_down(client, db_session, monkeypatch):
    from app.models.attempt import QuizAttempt
    from app.models.question import Question
    from app.models.response import QuestionResponse
    from app.services import answer_grading_service

    _headers, student, book, magnets, _earth = _book(client, db_session, "offlinemark@example.com")
    quiz = Quiz(subject_id=book.id, type="daily_check", title="check")
    db_session.add(quiz)
    db_session.flush()
    question = Question(quiz_id=quiz.id, topic_id=magnets.id, text="Name a natural magnet.", type="short_answer",
                        correct_answer="Lodestone")
    db_session.add(question)
    db_session.flush()
    attempt = QuizAttempt(student_id=student.id, quiz_id=quiz.id)
    db_session.add(attempt)
    db_session.flush()
    db_session.add(QuestionResponse(attempt_id=attempt.id, question_id=question.id, student_answer="lodestone",
                                    pending_review=True))
    db_session.commit()

    monkeypatch.setattr(answer_grading_service, "get_llm_service", lambda: _DeadAI())
    answer_grading_service.grade_pending_responses(attempt.id)
    db_session.expire_all()
    assert db_session.get(QuizAttempt, attempt.id).score == 100.0


# ---------------------------------------------------------------------------
# Books without AI
# ---------------------------------------------------------------------------


def _pdf(pages: list[str], as_images: bool = False) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=13)
    if not as_images:
        return doc.tobytes()
    scanned = pymupdf.open()
    for page in doc:
        picture = page.get_pixmap(dpi=150)
        target = scanned.new_page(width=page.rect.width, height=page.rect.height)
        target.insert_image(target.rect, pixmap=picture)
    return scanned.tobytes()


FILLER = "Magnets attract iron and steel objects placed near them in everyday life. " * 6


def test_a_pdf_without_chapter_headings_becomes_one_chapter():
    from app.services.pdf_text_service import parse_book

    chapters, source = parse_book(_pdf([f"Exploring Magnets\n{FILLER}", FILLER, FILLER]))
    assert source == "whole"
    assert len(chapters) == 1 and chapters[0].end_page == 2


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="Tesseract is not installed")
def test_a_scanned_book_is_read_on_this_machine():
    from app.services.pdf_text_service import parse_book

    pages = [f"Chapter 1 Exploring Magnets\n{FILLER}", FILLER, f"Chapter 2 Beyond Earth\n{FILLER}", FILLER]
    chapters, source = parse_book(_pdf(pages, as_images=True))
    assert source.startswith("ocr-")
    assert [c.number for c in chapters] == ["1", "2"]
    assert "magnets attract iron" in chapters[0].content.lower()


def test_the_daily_lock_quiz_still_opens_when_every_key_has_run_out(client, db_session, monkeypatch):
    from app.models.study_session import StudySessionEvent
    from tests.test_study_lock import _log, _quiz_goal

    headers, student, _book_row, magnets, _earth = _book(client, db_session, "offlinelock@example.com")
    _quiz_goal(client, headers["Authorization"].split()[1])
    _log(db_session, student.id, "book", 10 * 60)
    event = db_session.query(StudySessionEvent).order_by(StudySessionEvent.id.desc()).first()
    event.topic_id = magnets.id
    db_session.commit()

    monkeypatch.setattr("app.services.llm_service.get_llm_service", lambda: _DeadAI())
    response = client.post("/study-lock/quiz", headers=headers)
    assert response.status_code == 201, response.text
    quiz = db_session.get(Quiz, response.json()["quiz_id"])
    assert quiz.type == "daily_check" and len(quiz.questions) >= 3
    assert all(q.type == "mcq" and q.correct_answer in q.options for q in quiz.questions)


def test_hindi_pages_give_questions_answers_choices_and_true_false():
    text = """बहुविकल्पीय प्रश्न (MCQs)
प्रश्न 1. ध्यानचंद का जन्म किस वर्ष हुआ था?
(क) 1904
(ख) 1905
(ग) 1906
(घ) 1907
उत्तर
(क) 1904
अति लघु उत्तरीय प्रश्नोत्तर
प्रश्न 2.
ध्यानचंद ने अपनी चोट का बदला लेने के लिए क्या किया?
उत्तर:
उन्होंने लगातार छह गोल किए।
प्रश्न 3. ध्यानचंद ने बदला गुस्से से लिया।
गलत
प्रश्न 4. खड्गसिंह कौन था? डाकू"""
    items = bank.parse_qa_text(text)
    assert [(i.type, i.answer) for i in items] == [
        ("mcq", "1904"), ("short_answer", "उन्होंने लगातार छह गोल किए।"), ("mcq", "गलत"), ("short_answer", "डाकू"),
    ]
    assert items[0].options == ["1904", "1905", "1906", "1907"] and items[2].options == ["सही", "गलत"]
    assert items[3].text == "खड्गसिंह कौन था?"


def test_different_hindi_questions_are_not_taken_for_duplicates():
    from app.services.question_bank_service import fingerprint

    assert fingerprint("गोल पाठ की विधा क्या है?") != fingerprint("ध्यानचंद कौन थे?")
    assert fingerprint("What is a magnet?") == fingerprint("what is a MAGNET")


def test_a_hindi_books_chapters_match_hindi_link_text():
    from app.services.question_bank_service import WebPage, chapter_links

    class T:
        def __init__(self, id, title):
            self.id, self.title = id, title

    page = WebPage(url="https://example.com/hindi/", title="Malhar", text="", links=[
        ("https://example.com/ch1", "Class 6 Hindi Chapter 1 Extra Questions मातृभूमि"),
        ("https://example.com/ch4", "Chapter 4 हार की जीत (कहानी) Extra Questions"),
        ("https://example.com/sci-hindi", "Exploring Magnets Hindi Medium"),
    ])
    links = chapter_links(page, [T(1, "मातृभूमि"), T(4, "हार की जीत"), T(9, "Exploring Magnets")])
    assert links == {1: "https://example.com/ch1", 4: "https://example.com/ch4"}
