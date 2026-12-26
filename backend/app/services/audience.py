"""Who a generated question is for, so the model writes to the student's level.

Without this, prompts only named the topic, and a Class 6 science chapter could come back
with university physics (solenoid fields, flux density) when a fallback model filled the gap.
"""

from sqlalchemy.orm import Session

from app.models.enrollment import StudentEnrollment
from app.models.subject import Subject


def describe_audience(db: Session, student_id: int, subject: Subject | None = None) -> str:
    """A short phrase such as "a Class 6 school student" for use in prompts.

    The subject's own grade wins (a book is uploaded for a specific class); otherwise the
    student's active enrollment decides.
    """
    if subject is not None and subject.grade:
        return f"a Class {subject.grade} school student"
    if subject is not None and subject.course:
        semester = f", semester {subject.semester}" if subject.semester else ""
        return f"a university student taking {subject.course}{semester}"

    enrollment = (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == student_id, StudentEnrollment.active.is_(True))
        .first()
    )
    if enrollment is not None and enrollment.education_level == "school" and enrollment.grade:
        return f"a Class {enrollment.grade} school student"
    if enrollment is not None and enrollment.course:
        semester = f", semester {enrollment.semester}" if enrollment.semester else ""
        return f"a university student taking {enrollment.course}{semester}"
    return "a student"


def level_rules(audience: str) -> str:
    """Prompt rules that keep questions at the student's level."""
    if "school student" in audience:
        return (
            f"- Write for {audience}. Use the vocabulary, sentence length and depth of that class's "
            "textbook (NCERT/CBSE standard). Short, clear sentences.\n"
            "- Only use facts, terms, activities, examples and units that appear in the chapter text "
            "given. Do NOT bring in formulas, constants or concepts from higher classes.\n"
            "- \"hard\" means hard FOR THIS CLASS (applying an idea from the chapter to a new everyday "
            "situation, or linking two ideas from it) - never higher-level content."
        )
    return (
        f"- Write for {audience}, at the depth of the course material given.\n"
        "- Ask only about what the given content covers."
    )
