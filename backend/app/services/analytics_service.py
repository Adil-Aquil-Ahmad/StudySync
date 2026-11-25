from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.models.attempt import QuizAttempt
from app.models.question import Question
from app.models.response import QuestionResponse
from app.models.subject import Subject
from app.models.syllabus_topic import SyllabusTopic
from app.models.paper_submission import PaperSubmission
from app.models.syllabus_topic import SyllabusTopic as _SyllabusTopic
from app.models.question_paper import QuestionPaper
from app.schemas.analytics import (
    PAPER_WEAK_THRESHOLD_PERCENT,
    AnalyticsSummary,
    RecentPaperScore,
    TopicAnalytics,
)

WEAK_ACCURACY_THRESHOLD = 60.0
MIN_ANSWERED_FOR_CLASSIFICATION = 5


def get_student_analytics(db: Session, student_id: int) -> AnalyticsSummary:
    rows = (
        db.query(
            SyllabusTopic.id.label("topic_id"),
            SyllabusTopic.title.label("topic_title"),
            Subject.name.label("subject_name"),
            func.count(QuestionResponse.id).label("answered_count"),
            func.sum(
                func.coalesce(
                    QuestionResponse.awarded_fraction,
                    case((QuestionResponse.is_correct.is_(True), 1.0), else_=0.0),
                )
            ).label("correct_count"),
        )
        .join(Question, Question.topic_id == SyllabusTopic.id)
        .join(QuestionResponse, QuestionResponse.question_id == Question.id)
        .join(QuizAttempt, QuizAttempt.id == QuestionResponse.attempt_id)
        .join(Subject, Subject.id == SyllabusTopic.subject_id)
        .filter(QuizAttempt.student_id == student_id, QuestionResponse.pending_review.is_(False))
        .group_by(SyllabusTopic.id, SyllabusTopic.title, Subject.name)
        .all()
    )

    topics: list[TopicAnalytics] = []
    for row in rows:
        answered = row.answered_count
        correct = round(row.correct_count or 0.0, 1)
        accuracy = round((correct / answered * 100), 1) if answered else 0.0

        if answered < MIN_ANSWERED_FOR_CLASSIFICATION:
            classification = "insufficient_data"
        elif accuracy < WEAK_ACCURACY_THRESHOLD:
            classification = "weak"
        else:
            classification = "strong"

        topics.append(
            TopicAnalytics(
                topic_id=row.topic_id,
                topic_title=row.topic_title,
                subject_name=row.subject_name,
                answered_count=answered,
                correct_count=correct,
                accuracy_percent=accuracy,
                classification=classification,
            )
        )

    recent_papers = _recent_paper_scores(db, student_id)
    _apply_paper_weaknesses(db, student_id, topics)

    weak_topics = [t for t in topics if t.classification == "weak"]
    strong_topics = [t for t in topics if t.classification == "strong"]

    return AnalyticsSummary(
        topics=topics,
        weak_topics=weak_topics,
        strong_topics=strong_topics,
        recent_papers=recent_papers,
    )


RECENT_PAPER_LIMIT = 5


def _marked_submissions(db: Session, student_id: int) -> list[tuple[PaperSubmission, QuestionPaper]]:
    return (
        db.query(PaperSubmission, QuestionPaper)
        .join(QuestionPaper, QuestionPaper.id == PaperSubmission.paper_id)
        .filter(
            PaperSubmission.student_id == student_id,
            PaperSubmission.score_percent.isnot(None),
        )
        .order_by(PaperSubmission.marked_at.desc(), PaperSubmission.id.desc())
        .all()
    )


def _recent_paper_scores(db: Session, student_id: int) -> list[RecentPaperScore]:
    return [
        RecentPaperScore(
            submission_id=submission.id,
            paper_id=paper.id,
            paper_title=paper.title,
            paper_type=paper.paper_type,
            score_percent=submission.score_percent or 0.0,
            awarded_marks=submission.awarded_marks,
            total_marks=submission.total_marks,
            marked_by=submission.marked_by,
            marked_at=submission.marked_at,
        )
        for submission, paper in _marked_submissions(db, student_id)[:RECENT_PAPER_LIMIT]
    ]


def _apply_paper_weaknesses(db: Session, student_id: int, topics: list[TopicAnalytics]) -> None:
    """Let marked question papers decide whether their chapters are weak.

    Quiz data alone leaves a chapter at "insufficient_data" until enough questions are
    answered, so a student can sit a whole paper badly and still show no weakness. A
    paper is the stronger evidence, so it overrides the quiz verdict either way - and
    papers are applied oldest first, so the most recent result is the one that stands.
    """
    by_topic = {t.topic_id: t for t in topics}
    # Remember what the quizzes concluded, so a later good paper can hand the chapter
    # back rather than leaving it stuck at whatever a paper said once.
    quiz_verdict = {t.topic_id: t.classification for t in topics}

    for submission, paper in reversed(_marked_submissions(db, student_id)):
        score = submission.score_percent or 0.0
        is_weak = score < PAPER_WEAK_THRESHOLD_PERCENT
        label = f"{paper.title} ({score:g}%)"

        # A paper generated before chapter scoping existed, or generated without a
        # selection, records no chapters. Treat it as covering the whole subject:
        # flagging too broadly only draws attention, whereas flagging nothing hides a
        # bad result entirely.
        examined = paper.topics or (
            db.query(_SyllabusTopic).filter(_SyllabusTopic.subject_id == paper.subject_id).all()
        )

        for topic in examined:
            existing = by_topic.get(topic.id)
            if existing is None:
                if not is_weak:
                    continue  # nothing to report: no quiz history and the paper was fine
                # No quiz history at all, so this chapter would not otherwise appear.
                topics.append(
                    TopicAnalytics(
                        topic_id=topic.id,
                        topic_title=topic.title,
                        subject_name=topic.subject.name if topic.subject else "",
                        answered_count=0,
                        correct_count=0.0,
                        accuracy_percent=0.0,
                        classification="weak",
                        weak_from_paper=label,
                    )
                )
                by_topic[topic.id] = topics[-1]
                quiz_verdict.setdefault(topic.id, "insufficient_data")
                continue

            if is_weak:
                existing.classification = "weak"
                existing.weak_from_paper = label
            else:
                # A good paper clears a weakness an earlier paper reported, handing the
                # chapter back to whatever its quiz history says.
                existing.weak_from_paper = None
                existing.classification = quiz_verdict.get(topic.id, existing.classification)
