from app.models.attempt import QuizAttempt
from app.models.response import QuestionResponse
from app.services.analytics_service import get_student_analytics
from tests.conftest import signup


def _submit_mcq(db_session, student_id, quiz_id, question_id, is_correct: bool):
    attempt = QuizAttempt(student_id=student_id, quiz_id=quiz_id, score=0)
    db_session.add(attempt)
    db_session.flush()
    db_session.add(
        QuestionResponse(
            attempt_id=attempt.id,
            question_id=question_id,
            student_answer="x",
            is_correct=is_correct,
            pending_review=False,
        )
    )
    db_session.commit()


def _student_id(client, db_session, email):
    token = signup(client, email=email)
    from app.models.student import Student

    student = db_session.query(Student).filter(Student.email == email).first()
    return token, student.id


def test_topic_below_min_answered_is_insufficient_data(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "insufficient@example.com")
    mcq = seeded_quiz["mcq"]

    for _ in range(2):  # below MIN_ANSWERED_FOR_CLASSIFICATION (5)
        _submit_mcq(db_session, student_id, seeded_quiz["quiz"].id, mcq.id, True)

    summary = get_student_analytics(db_session, student_id)
    assert len(summary.topics) == 1
    assert summary.topics[0].classification == "insufficient_data"
    assert summary.weak_topics == []
    assert summary.strong_topics == []


def test_topic_weak_when_accuracy_below_threshold_with_enough_data(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "weak@example.com")
    mcq = seeded_quiz["mcq"]

    for i in range(5):
        _submit_mcq(db_session, student_id, seeded_quiz["quiz"].id, mcq.id, i == 0)  # 1/5 correct = 20%

    summary = get_student_analytics(db_session, student_id)
    assert summary.topics[0].classification == "weak"
    assert summary.topics[0].accuracy_percent == 20.0
    assert len(summary.weak_topics) == 1


def test_topic_strong_when_accuracy_above_threshold_with_enough_data(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "strong@example.com")
    mcq = seeded_quiz["mcq"]

    for _ in range(5):
        _submit_mcq(db_session, student_id, seeded_quiz["quiz"].id, mcq.id, True)  # 100%

    summary = get_student_analytics(db_session, student_id)
    assert summary.topics[0].classification == "strong"
    assert len(summary.strong_topics) == 1


def test_no_attempts_returns_empty_analytics(client, db_session, seeded_quiz):
    token, student_id = _student_id(client, db_session, "empty@example.com")
    summary = get_student_analytics(db_session, student_id)
    assert summary.topics == []
    assert summary.weak_topics == []
    assert summary.strong_topics == []


def test_partial_credit_weights_topic_accuracy_same_as_quiz_score(client, db_session, seeded_quiz):
    """A short-answer response graded with partial credit (awarded_fraction) should
    contribute that fraction to topic accuracy, not count as a flat 0 just because
    is_correct is False - matching how the quiz's own score is computed."""
    token, student_id = _student_id(client, db_session, "partial@example.com")
    mcq = seeded_quiz["mcq"]

    for _ in range(4):
        _submit_mcq(db_session, student_id, seeded_quiz["quiz"].id, mcq.id, True)

    attempt = QuizAttempt(student_id=student_id, quiz_id=seeded_quiz["quiz"].id, score=0)
    db_session.add(attempt)
    db_session.flush()
    db_session.add(
        QuestionResponse(
            attempt_id=attempt.id,
            question_id=mcq.id,
            student_answer="partial",
            is_correct=False,
            pending_review=False,
            awarded_fraction=0.8,
        )
    )
    db_session.commit()

    summary = get_student_analytics(db_session, student_id)
    # 4 full-credit + 1 at 0.8 = 4.8 / 5 = 96%, not 4/5 = 80% (which a binary count would give)
    assert summary.topics[0].correct_count == 4.8
    assert summary.topics[0].accuracy_percent == 96.0


# ---------------- question papers feed analytics ----------------


def _marked_paper(db_session, student_id, subject, topic, score_percent, title="Maths Mid Term"):
    """A paper covering `topic`, marked at the given percentage."""
    from datetime import datetime, timezone

    from app.models.paper_submission import PaperSubmission
    from app.models.question_paper import QuestionPaper

    paper = QuestionPaper(subject_id=subject.id, paper_type="midterm", source="generated",
                          title=title, total_marks=100)
    paper.topics = [topic]
    db_session.add(paper)
    db_session.flush()
    submission = PaperSubmission(
        paper_id=paper.id, student_id=student_id,
        score_percent=score_percent, awarded_marks=score_percent, total_marks=100,
        marked_by="ai", marked_at=datetime.now(timezone.utc),
    )
    db_session.add(submission)
    db_session.commit()
    return paper, submission


def test_a_weak_paper_marks_its_chapters_weak(client, db_session, seeded_quiz):
    from app.services.analytics_service import get_student_analytics

    _marked_paper(db_session, seeded_quiz["student_id"], seeded_quiz["subject"],
                  seeded_quiz["topic"], 45.0)

    summary = get_student_analytics(db_session, seeded_quiz["student_id"])
    weak = {t.topic_id: t for t in summary.weak_topics}
    assert seeded_quiz["topic"].id in weak, "a 45% paper must flag its chapters"
    assert "45%" in (weak[seeded_quiz["topic"].id].weak_from_paper or "")


def test_a_strong_paper_does_not_flag_anything(client, db_session, seeded_quiz):
    from app.services.analytics_service import get_student_analytics

    _marked_paper(db_session, seeded_quiz["student_id"], seeded_quiz["subject"],
                  seeded_quiz["topic"], 85.0)

    summary = get_student_analytics(db_session, seeded_quiz["student_id"])
    assert all(t.weak_from_paper is None for t in summary.topics)


def test_exactly_sixty_percent_is_not_weak(client, db_session, seeded_quiz):
    """The threshold is 'below 60', matching the quiz rule."""
    from app.services.analytics_service import get_student_analytics

    _marked_paper(db_session, seeded_quiz["student_id"], seeded_quiz["subject"],
                  seeded_quiz["topic"], 60.0)
    summary = get_student_analytics(db_session, seeded_quiz["student_id"])
    assert all(t.weak_from_paper is None for t in summary.topics)


def test_the_most_recent_paper_has_the_final_say(client, db_session, seeded_quiz):
    import time

    from app.services.analytics_service import get_student_analytics

    _marked_paper(db_session, seeded_quiz["student_id"], seeded_quiz["subject"],
                  seeded_quiz["topic"], 40.0, title="Older Paper")
    time.sleep(0.01)
    _marked_paper(db_session, seeded_quiz["student_id"], seeded_quiz["subject"],
                  seeded_quiz["topic"], 90.0, title="Newer Paper")

    summary = get_student_analytics(db_session, seeded_quiz["student_id"])
    weak_ids = {t.topic_id for t in summary.weak_topics}
    assert seeded_quiz["topic"].id not in weak_ids, "a later strong paper supersedes an earlier weak one"


def test_recent_paper_scores_are_reported(client, db_session, seeded_quiz):
    from app.services.analytics_service import get_student_analytics

    _marked_paper(db_session, seeded_quiz["student_id"], seeded_quiz["subject"],
                  seeded_quiz["topic"], 72.0, title="Maths End Term")

    summary = get_student_analytics(db_session, seeded_quiz["student_id"])
    assert len(summary.recent_papers) == 1
    recent = summary.recent_papers[0]
    assert recent.paper_title == "Maths End Term"
    assert recent.score_percent == 72.0
    assert recent.marked_by == "ai"


def test_unmarked_submissions_are_not_reported_as_scores(client, db_session, seeded_quiz):
    from app.models.paper_submission import PaperSubmission
    from app.models.question_paper import QuestionPaper
    from app.services.analytics_service import get_student_analytics

    paper = QuestionPaper(subject_id=seeded_quiz["subject"].id, paper_type="midterm",
                          source="generated", title="Unmarked", total_marks=50)
    db_session.add(paper)
    db_session.flush()
    db_session.add(PaperSubmission(paper_id=paper.id, student_id=seeded_quiz["student_id"]))
    db_session.commit()

    summary = get_student_analytics(db_session, seeded_quiz["student_id"])
    assert summary.recent_papers == [], "an unmarked attempt has no score to show"


def test_a_paper_with_no_recorded_chapters_flags_the_whole_subject(client, db_session, seeded_quiz):
    """Papers generated before chapter scoping existed record no chapters. A bad result
    must still surface rather than silently flagging nothing."""
    from datetime import datetime, timezone

    from app.models.paper_submission import PaperSubmission
    from app.models.question_paper import QuestionPaper
    from app.services.analytics_service import get_student_analytics

    paper = QuestionPaper(subject_id=seeded_quiz["subject"].id, paper_type="midterm",
                          source="generated", title="Legacy Paper", total_marks=60)
    db_session.add(paper)
    db_session.flush()
    assert paper.topics == [], "this paper deliberately has no chapter links"
    db_session.add(PaperSubmission(
        paper_id=paper.id, student_id=seeded_quiz["student_id"],
        score_percent=35.0, awarded_marks=21, total_marks=60,
        marked_by="ai", marked_at=datetime.now(timezone.utc),
    ))
    db_session.commit()

    summary = get_student_analytics(db_session, seeded_quiz["student_id"])
    weak_ids = {t.topic_id for t in summary.weak_topics}
    assert seeded_quiz["topic"].id in weak_ids
    flagged = next(t for t in summary.weak_topics if t.topic_id == seeded_quiz["topic"].id)
    assert "35%" in (flagged.weak_from_paper or "")
