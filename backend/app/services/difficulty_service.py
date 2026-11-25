"""Memory-driven adaptive difficulty (design doc §4.2.3).

Before a quiz is generated, read the student's most recent graded performance on the
topic and choose the easy/medium/hard mix for the new set. A weak attempt makes the
next set easier, so the student rebuilds the foundation instead of failing the same
level twice; a strong one raises it.

This is a deterministic rule over recorded numbers - never the model's choice - so it
can be explained to the student in one sentence.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.models.attempt import QuizAttempt
from app.models.question import Question
from app.models.response import QuestionResponse

LEVELS = ("easy", "medium", "hard")

# (band, lower bound inclusive, mix out of 10 as easy/medium/hard, label)
BANDS: list[tuple[str, float, tuple[int, int, int], str]] = [
    ("raised", 80.0, (1, 4, 5), "harder"),
    ("hold", 60.0, (3, 5, 2), "at the same level"),
    ("slightly_eased", 40.0, (5, 4, 1), "slightly easier"),
    ("eased", 0.0, (7, 3, 0), "easier"),
]
BASELINE_MIX = (4, 4, 2)


@dataclass(frozen=True)
class RecentPerformance:
    accuracy: float  # 0-100, partial credit included
    answered: int


@dataclass(frozen=True)
class DifficultyPlan:
    band: str
    mix: dict[str, int]  # questions per level for this quiz
    reason: str
    basis_accuracy: float | None

    def slots(self) -> list[str]:
        """One difficulty per question, easiest first."""
        return [level for level in LEVELS for _ in range(self.mix[level])]


def recent_topic_performance(db: Session, student_id: int, topic_id: int) -> RecentPerformance | None:
    """Accuracy on this topic in the student's latest completed attempt that has any
    graded answers on it. Answers still awaiting grading are left out, so a pending
    short answer never makes the next quiz easier by mistake."""
    rows = (
        db.query(QuizAttempt.id, QuestionResponse.awarded_fraction)
        .join(QuestionResponse, QuestionResponse.attempt_id == QuizAttempt.id)
        .join(Question, Question.id == QuestionResponse.question_id)
        .filter(
            QuizAttempt.student_id == student_id,
            QuizAttempt.completed_at.isnot(None),
            Question.topic_id == topic_id,
            QuestionResponse.pending_review.is_(False),
            QuestionResponse.awarded_fraction.isnot(None),
        )
        .order_by(QuizAttempt.completed_at.desc(), QuizAttempt.id.desc())
        .all()
    )
    if not rows:
        return None
    latest_attempt = rows[0][0]
    fractions = [fraction for attempt_id, fraction in rows if attempt_id == latest_attempt]
    return RecentPerformance(accuracy=round(sum(fractions) / len(fractions) * 100, 1), answered=len(fractions))


def scale_mix(ratio: tuple[int, int, int], count: int) -> dict[str, int]:
    """Scale a mix out of 10 to `count` questions (largest remainder; ties go to the
    easier level, so rounding never makes a set harder than its band intends)."""
    total = sum(ratio)
    exact = [r * count / total for r in ratio]
    counts = [int(x) for x in exact]
    by_remainder = sorted(range(3), key=lambda i: (-(exact[i] - counts[i]), i))
    for i in by_remainder[: count - sum(counts)]:
        counts[i] += 1
    return dict(zip(LEVELS, counts))


def plan_difficulty(performance: RecentPerformance | None, count: int, topic_title: str = "this topic") -> DifficultyPlan:
    if performance is None:
        return DifficultyPlan(
            band="baseline",
            mix=scale_mix(BASELINE_MIX, count),
            reason=f"No quiz history on {topic_title} yet, so this is a balanced set to find your level.",
            basis_accuracy=None,
        )
    accuracy = performance.accuracy
    for band, lower, ratio, label in BANDS:
        if accuracy >= lower:
            return DifficultyPlan(
                band=band,
                mix=scale_mix(ratio, count),
                reason=f"This set is {label} because you scored {accuracy:g}% on {topic_title} last time.",
                basis_accuracy=accuracy,
            )
    raise AssertionError("unreachable: the lowest band starts at 0")


def plan_for_topic(db: Session, student_id: int, topic_id: int, topic_title: str, count: int) -> DifficultyPlan:
    return plan_difficulty(recent_topic_performance(db, student_id, topic_id), count, topic_title)


def actual_mix(difficulties: list[str]) -> dict[str, int]:
    mix = {level: 0 for level in LEVELS}
    for d in difficulties:
        mix[d if d in mix else "medium"] += 1
    return mix
