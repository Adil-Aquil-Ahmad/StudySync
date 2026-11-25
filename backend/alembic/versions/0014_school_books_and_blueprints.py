"""school grades, books with chapters, chapter content

Revision ID: 0014
Revises: 0013
Create Date: 2026-11-01

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: Union[str, None] = "0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- enrollment: school (grade 6-12) alongside university (course/year/semester) ---
    op.add_column(
        "student_enrollment",
        sa.Column("education_level", sa.String(length=20), nullable=False, server_default="university"),
    )
    op.add_column("student_enrollment", sa.Column("grade", sa.Integer(), nullable=True))
    op.alter_column("student_enrollment", "course", existing_type=sa.String(length=100), nullable=True)
    op.alter_column("student_enrollment", "year", existing_type=sa.Integer(), nullable=True)
    op.alter_column("student_enrollment", "semester", existing_type=sa.Integer(), nullable=True)

    # --- subject: can be a semester subject or a school textbook ---
    op.add_column(
        "subject",
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="subject"),
    )
    op.add_column("subject", sa.Column("grade", sa.Integer(), nullable=True))
    op.alter_column("subject", "course", existing_type=sa.String(length=100), nullable=True)
    op.alter_column("subject", "semester", existing_type=sa.Integer(), nullable=True)
    op.drop_constraint("uq_subject_student_course_semester_code", "subject", type_="unique")
    op.create_unique_constraint(
        "uq_subject_student_scope_code",
        "subject",
        ["student_id", "kind", "course", "semester", "grade", "code"],
    )

    # --- topic: full extracted chapter content ---
    op.add_column("syllabus_topic", sa.Column("content", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("syllabus_topic", "content")

    op.drop_constraint("uq_subject_student_scope_code", "subject", type_="unique")
    op.create_unique_constraint(
        "uq_subject_student_course_semester_code",
        "subject",
        ["student_id", "course", "semester", "code"],
    )
    op.alter_column("subject", "semester", existing_type=sa.Integer(), nullable=False)
    op.alter_column("subject", "course", existing_type=sa.String(length=100), nullable=False)
    op.drop_column("subject", "grade")
    op.drop_column("subject", "kind")

    op.alter_column("student_enrollment", "semester", existing_type=sa.Integer(), nullable=False)
    op.alter_column("student_enrollment", "year", existing_type=sa.Integer(), nullable=False)
    op.alter_column("student_enrollment", "course", existing_type=sa.String(length=100), nullable=False)
    op.drop_column("student_enrollment", "grade")
    op.drop_column("student_enrollment", "education_level")
