"""Seed sample subjects, topics, and quizzes for local development.

Run from backend/: python -m scripts.seed_data
"""

from app.core.database import SessionLocal
from app.models.question import Question
from app.models.quiz import Quiz
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic


def run() -> None:
    db = SessionLocal()
    try:
        if db.query(Subject).count() > 0:
            print("Subjects already seeded, skipping.")
            return

        dbms = Subject(course="B.Tech CSE", semester=4, name="Database Management Systems", code="DBMS")
        os_subject = Subject(course="B.Tech CSE", semester=4, name="Operating Systems", code="OS")
        db.add_all([dbms, os_subject])
        db.flush()

        normalization = SyllabusTopic(
            subject_id=dbms.id, title="Normalization", order=1, description="1NF, 2NF, 3NF, BCNF"
        )
        transactions = SyllabusTopic(
            subject_id=dbms.id, title="Transactions", order=2, description="ACID properties, concurrency control"
        )
        deadlocks = SyllabusTopic(
            subject_id=os_subject.id, title="Deadlocks", order=1, description="Detection and avoidance"
        )
        scheduling = SyllabusTopic(
            subject_id=os_subject.id, title="Scheduling", order=2, description="CPU scheduling algorithms"
        )
        db.add_all([normalization, transactions, deadlocks, scheduling])
        db.flush()

        dbms_quiz = Quiz(subject_id=dbms.id, type="topic_test", title="DBMS Topic Test")
        db.add(dbms_quiz)
        db.flush()

        db.add_all(
            [
                Question(
                    quiz_id=dbms_quiz.id,
                    topic_id=normalization.id,
                    text="Which normal form removes partial dependency on a composite key?",
                    type="mcq",
                    options=["1NF", "2NF", "3NF", "BCNF"],
                    correct_answer="2NF",
                    difficulty="medium",
                ),
                Question(
                    quiz_id=dbms_quiz.id,
                    topic_id=normalization.id,
                    text="Which normal form removes transitive dependency?",
                    type="mcq",
                    options=["1NF", "2NF", "3NF", "BCNF"],
                    correct_answer="3NF",
                    difficulty="medium",
                ),
                Question(
                    quiz_id=dbms_quiz.id,
                    topic_id=transactions.id,
                    text="How many ACID properties does a transaction have?",
                    type="numerical",
                    options=None,
                    correct_answer="4",
                    tolerance=0,
                    difficulty="easy",
                ),
                Question(
                    quiz_id=dbms_quiz.id,
                    topic_id=transactions.id,
                    text="Explain the difference between optimistic and pessimistic concurrency control.",
                    type="short_answer",
                    options=None,
                    correct_answer="",
                    difficulty="hard",
                ),
            ]
        )

        os_quiz = Quiz(subject_id=os_subject.id, type="topic_test", title="OS Topic Test")
        db.add(os_quiz)
        db.flush()

        db.add_all(
            [
                Question(
                    quiz_id=os_quiz.id,
                    topic_id=deadlocks.id,
                    text="Which of these is NOT one of the four necessary conditions for deadlock?",
                    type="mcq",
                    options=["Mutual exclusion", "Hold and wait", "Preemption", "Circular wait"],
                    correct_answer="Preemption",
                    difficulty="medium",
                ),
                Question(
                    quiz_id=os_quiz.id,
                    topic_id=scheduling.id,
                    text="In Round Robin scheduling with a time quantum of 2 and 3 remaining ready processes, "
                    "how many context switches occur in one full round?",
                    type="numerical",
                    options=None,
                    correct_answer="3",
                    tolerance=0,
                    difficulty="medium",
                ),
            ]
        )

        db.commit()
        print("Seed data inserted.")
    finally:
        db.close()


if __name__ == "__main__":
    run()
