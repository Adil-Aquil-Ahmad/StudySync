"""scope subject to student

Revision ID: 0007
Revises: 0006
Create Date: 2026-09-06

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: Union[str, None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("subject", sa.Column("student_id", sa.Integer(), nullable=True))
    op.execute(
        """
        UPDATE subject
        SET student_id = (
            SELECT student_enrollment.student_id
            FROM student_enrollment
            WHERE student_enrollment.course = subject.course
              AND student_enrollment.semester = subject.semester
            ORDER BY student_enrollment.id
            LIMIT 1
        )
        """
    )
    op.execute("DELETE FROM subject WHERE student_id IS NULL")
    op.alter_column("subject", "student_id", nullable=False)
    op.create_foreign_key(
        "fk_subject_student_id", "subject", "student", ["student_id"], ["id"]
    )
    op.drop_constraint("uq_subject_course_semester_code", "subject", type_="unique")
    op.create_unique_constraint(
        "uq_subject_student_course_semester_code",
        "subject",
        ["student_id", "course", "semester", "code"],
    )


def downgrade() -> None:
    op.drop_constraint("uq_subject_student_course_semester_code", "subject", type_="unique")
    op.create_unique_constraint(
        "uq_subject_course_semester_code", "subject", ["course", "semester", "code"]
    )
    op.drop_constraint("fk_subject_student_id", "subject", type_="foreignkey")
    op.drop_column("subject", "student_id")
