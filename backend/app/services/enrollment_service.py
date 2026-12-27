"""A student's class (school) or year and semester (university), and moving up.

Moving up never edits the old enrollment: it becomes inactive history and a new one
becomes active, so earlier books, marks and quizzes stay tied to the class they were
made in. A student has exactly one active enrollment.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.enrollment import StudentEnrollment


def active(db: Session, student_id: int) -> StudentEnrollment | None:
    return (
        db.query(StudentEnrollment)
        .filter(StudentEnrollment.student_id == student_id, StudentEnrollment.active.is_(True))
        .order_by(StudentEnrollment.id.desc())
        .first()
    )


def _rank(level: str | None, grade: int | None, year: int | None, semester: int | None) -> tuple:
    if level == "school":
        return (0, grade or 0, 0)
    return (1, year or 0, semester or 0)


def is_ahead(new: dict, current: StudentEnrollment | None) -> bool:
    """Whether `new` (enrollment fields) is a later class or semester than `current`."""
    if current is None:
        return True
    if (new.get("education_level") or "university") != current.education_level:
        return True  # a different kind of study replaces the old one
    if new.get("education_level") != "school" and (new.get("course") or "") != (current.course or ""):
        return True
    return _rank(new.get("education_level"), new.get("grade"), new.get("year"), new.get("semester")) > _rank(
        current.education_level, current.grade, current.year, current.semester
    )


def same_class(fields: dict, enrollment: StudentEnrollment) -> bool:
    keys = ("education_level", "grade", "course", "year", "semester")
    return all((fields.get(k) or None) == (getattr(enrollment, k) or None) for k in keys)


def next_academic_year(academic_year: str | None) -> str:
    """'2026-27' -> '2027-28'. Anything else is kept as it is."""
    try:
        start = int((academic_year or "").split("-")[0])
    except ValueError:
        return academic_year or ""
    return f"{start + 1}-{str(start + 2)[-2:]}"


def move_to(
    db: Session,
    student_id: int,
    grade: int | None = None,
    year: int | None = None,
    semester: int | None = None,
    academic_year: str | None = None,
) -> StudentEnrollment:
    """Make a new active enrollment from the current one with the given changes."""
    current = active(db, student_id)
    level = current.education_level if current else ("school" if grade else "university")
    fields = {
        "education_level": level,
        "grade": grade if level == "school" else None,
        "course": current.course if current else None,
        "year": (year if year is not None else (current.year if current else None)) if level != "school" else None,
        "semester": (semester if semester is not None else (current.semester if current else None))
        if level != "school" else None,
    }
    if level == "school" and not fields["grade"]:
        raise ValueError("Choose a class.")
    if current is not None and same_class(fields, current):
        return current

    for enrollment in db.query(StudentEnrollment).filter_by(student_id=student_id, active=True):
        enrollment.active = False
    new = StudentEnrollment(
        student_id=student_id,
        academic_year=academic_year or next_academic_year(current.academic_year if current else None),
        active=True,
        **fields,
    )
    db.add(new)
    db.commit()
    db.refresh(new)
    return new
