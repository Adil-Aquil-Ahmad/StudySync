"""Content packs: an account's books and prepared material, moved to another machine."""
import json
import zipfile

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.core.database import Base
from app.core.security import hash_password, verify_password
from app.models.bank_question import BankQuestion
from app.models.knowledge_concept import KnowledgeConcept
from app.models.question import Question
from app.models.question_paper import PastPaperQuestion, QuestionPaper
from app.models.quiz import Quiz
from app.models.student import Student
from app.models.study_lock import DailyStudyGoal
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.services import pack_service


def _fresh_machine():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _prepared_account(db, tmp_path):
    student = Student(name="Test Kid", email="kid@example.com", password_hash=hash_password("secret-pass"))
    other = Student(name="Someone else", email="other@example.com", password_hash=hash_password("x"))
    db.add_all([student, other])
    db.flush()
    db.add(DailyStudyGoal(student_id=student.id, required_minutes=45, unlock_code_hash="mac-pin"))
    pdf = tmp_path / "science.pdf"
    pdf.write_bytes(b"%PDF-1.4 pretend book")
    book = Subject(student_id=student.id, name="Curiosity", code="SCI", kind="book", grade=6, file_path=str(pdf))
    skipped = Subject(student_id=student.id, name="Old split", code="BOOK", kind="book", grade=8)
    theirs = Subject(student_id=other.id, name="Not mine", code="X", kind="book", grade=6)
    db.add_all([book, skipped, theirs])
    db.flush()
    magnets = SyllabusTopic(subject_id=book.id, title="Exploring Magnets", order=1, content="Magnets attract iron.")
    old = SyllabusTopic(subject_id=skipped.id, title="Wrong chapter", order=1, content="x")
    db.add_all([magnets, old])
    db.flush()
    db.add(BankQuestion(student_id=student.id, topic_id=magnets.id, source="web", text="What do magnets attract?",
                        type="short_answer", answer="Iron", marks=1, fingerprint="f1"))
    db.add(KnowledgeConcept(student_id=student.id, topic_id=magnets.id, name="Magnetic poles", slug="magnetic-poles",
                            prerequisite_names=["Magnet"]))
    quiz = Quiz(subject_id=book.id, type="practice", title="Magnets quiz")
    db.add(quiz)
    db.flush()
    db.add(Question(quiz_id=quiz.id, topic_id=magnets.id, text="Which metal sticks to a magnet?", type="mcq",
                    options=["Iron", "Wood"], correct_answer="Iron", difficulty="easy"))
    paper = QuestionPaper(subject_id=book.id, paper_type="mock", source="generated", title="Mid-term (30 marks)", total_marks=30)
    paper.topics.append(magnets)
    db.add(paper)
    db.flush()
    db.add(PastPaperQuestion(paper_id=paper.id, number="1", text="Explain magnetic poles.", marks=3))
    db.commit()
    return student, skipped


def test_a_pack_carries_the_books_bank_quizzes_papers_and_concepts(db_session, tmp_path):
    student, skipped = _prepared_account(db_session, tmp_path)
    pack = tmp_path / "class6.studysync-pack"
    manifest = pack_service.export_pack(db_session, "kid@example.com", pack, skip_subjects={skipped.id})

    assert [b["name"] for b in manifest["books"]] == ["Curiosity"]
    assert manifest["counts"] == {"chapters": 1, "bank_questions": 1, "quizzes": 1, "quiz_questions": 1,
                                  "papers": 1, "concepts": 1}
    with zipfile.ZipFile(pack) as z:
        data = json.loads(z.read("data.json"))
        assert len(z.namelist()) == 3  # manifest, data, one book
    assert all(s["student_id"] == student.id for s in data["subject"])  # nobody else's books

    laptop = _fresh_machine()
    lock = {"unlock_code_hash": "laptop-pin", "required_minutes": 90, "timezone": "Asia/Kolkata"}
    result = pack_service.import_pack(laptop, pack, tmp_path / "laptop-books", desktop_lock=lock)

    kid = laptop.query(Student).one()
    assert result.created_account and kid.email == "kid@example.com"
    assert verify_password("secret-pass", kid.password_hash)  # signs in with the same password
    book = laptop.query(Subject).one()
    assert book.file_path.endswith(f"book_{book.id}.pdf")
    assert open(book.file_path, "rb").read() == b"%PDF-1.4 pretend book"
    topic = laptop.query(SyllabusTopic).one()
    assert topic.subject_id == book.id
    assert laptop.query(BankQuestion).one().topic_id == topic.id
    assert laptop.query(KnowledgeConcept).one().prerequisite_names == ["Magnet"]
    assert laptop.query(Question).one().quiz_id == laptop.query(Quiz).one().id
    paper = laptop.query(QuestionPaper).one()
    assert [t.id for t in paper.topics] == [topic.id]
    assert laptop.query(PastPaperQuestion).one().paper_id == paper.id
    goal = laptop.query(DailyStudyGoal).one()
    assert (goal.unlock_code_hash, goal.required_minutes) == ("laptop-pin", 90)  # this machine's parent PIN


def test_loading_a_pack_twice_adds_nothing_the_second_time(db_session, tmp_path):
    _prepared_account(db_session, tmp_path)
    pack = tmp_path / "p.studysync-pack"
    pack_service.export_pack(db_session, "kid@example.com", pack)

    laptop = _fresh_machine()
    pack_service.import_pack(laptop, pack, tmp_path / "books")
    again = pack_service.import_pack(laptop, pack, tmp_path / "books")

    assert not again.created_account
    assert sorted(again.skipped_books) == ["Curiosity", "Old split"]
    assert laptop.query(Subject).count() == 2
    assert laptop.query(BankQuestion).count() == 1
    assert laptop.query(Question).count() == 1


def test_only_the_desktop_shell_can_load_a_pack(client, db_session, tmp_path, monkeypatch):
    from app.core.config import get_settings

    _prepared_account(db_session, tmp_path)
    pack = tmp_path / "p.studysync-pack"
    pack_service.export_pack(db_session, "kid@example.com", pack)
    body = {"path": str(pack)}

    assert client.post("/packs/import", json=body).status_code == 403  # not a desktop install
    monkeypatch.setattr(get_settings(), "studysync_desktop_token", "shell-secret")
    assert client.post("/packs/import", json=body, headers={"X-StudySync-Desktop": "guess"}).status_code == 403

    ok = {"X-StudySync-Desktop": "shell-secret"}
    assert client.post("/packs/inspect", json=body, headers=ok).json()["books"][0]["name"] == "Curiosity"
    assert client.post("/packs/import", json={"path": str(tmp_path / "nope.studysync-pack")}, headers=ok).status_code == 404
    result = client.post("/packs/import", json=body, headers=ok).json()
    assert result["email"] == "kid@example.com" and result["skipped_books"] == ["Curiosity", "Old split"]


def _enroll(db, student, grade, active, year="2026-27"):
    from app.models.enrollment import StudentEnrollment

    db.add(StudentEnrollment(student_id=student.id, education_level="school", grade=grade,
                             academic_year=year, active=active))
    db.commit()


def test_a_next_class_pack_moves_the_student_up_and_keeps_the_old_books(db_session, tmp_path):
    from app.models.enrollment import StudentEnrollment

    # The laptop: the student in Class 6 with his Class 6 book.
    student, _ = _prepared_account(db_session, tmp_path)
    _enroll(db_session, student, 6, True)
    six = tmp_path / "six.studysync-pack"
    pack_service.export_pack(db_session, "kid@example.com", six)
    laptop = _fresh_machine()
    pack_service.import_pack(laptop, six, tmp_path / "books")

    # The Mac, a year later: moved to Class 7, with a Class 7 book added.
    from app.services import enrollment_service

    enrollment_service.move_to(db_session, student.id, grade=7)
    db_session.add(Subject(student_id=student.id, name="Curiosity 7", code="SCI", kind="book", grade=7))
    db_session.commit()
    seven = tmp_path / "seven.studysync-pack"
    pack_service.export_pack(db_session, "kid@example.com", seven)

    result = pack_service.import_pack(laptop, seven, tmp_path / "books")
    assert result.moved_to == "Class 7"
    kid = laptop.query(Student).one()
    active = laptop.query(StudentEnrollment).filter_by(student_id=kid.id, active=True).all()
    assert [(e.grade, e.academic_year) for e in active] == [(7, "2027-28")]
    assert sorted(s.name for s in laptop.query(Subject)) == ["Curiosity", "Curiosity 7", "Old split"]

    # Loading the old Class 6 pack again never moves him back down.
    again = pack_service.import_pack(laptop, six, tmp_path / "books")
    assert again.moved_to is None
    assert laptop.query(StudentEnrollment).filter_by(active=True).one().grade == 7


def test_moving_up_a_semester_from_settings_keeps_history(client, db_session):
    from tests.conftest import signup

    token = signup(client, email="mover@example.com")  # B.Tech, year 2, semester 4
    headers = {"Authorization": f"Bearer {token}"}

    moved = client.post("/students/me/class", json={"year": 3, "semester": 5}, headers=headers)
    assert moved.status_code == 200, moved.text
    enrollments = moved.json()["enrollments"]
    active = [e for e in enrollments if e["active"]]
    assert [(e["course"], e["year"], e["semester"], e["academic_year"]) for e in active] == [
        ("B.Tech CSE", 3, 5, "2027-28")
    ]
    assert len(enrollments) == 2  # the old semester is kept, inactive
    # Asking for the class you are already in changes nothing.
    again = client.post("/students/me/class", json={"year": 3, "semester": 5}, headers=headers).json()
    assert len(again["enrollments"]) == 2
