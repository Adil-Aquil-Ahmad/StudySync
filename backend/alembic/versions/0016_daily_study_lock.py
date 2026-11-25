"""daily study goal and credited progress for the desktop lock

Revision ID: 0016
Revises: 0015
Create Date: 2026-11-01

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0016"
down_revision: Union[str, None] = "0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Reading and mentor work now earn credit, so they need their own buckets.
    op.add_column("study_session", sa.Column("reading_seconds", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("study_session", sa.Column("mentor_seconds", sa.Integer(), nullable=False, server_default="0"))

    op.create_table(
        "daily_study_goal",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("student.id"), nullable=False, unique=True),
        sa.Column("required_minutes", sa.Integer(), nullable=False, server_default="60"),
        sa.Column("unlock_code_hash", sa.String(length=255), nullable=True),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("enforced", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_daily_study_goal_student_id", "daily_study_goal", ["student_id"])

    op.create_table(
        "daily_study_progress",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("student.id"), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("credited_seconds", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("override_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("student_id", "local_date", name="uq_daily_progress_student_date"),
    )
    op.create_index("ix_daily_study_progress_student_id", "daily_study_progress", ["student_id"])
    op.create_index("ix_daily_study_progress_local_date", "daily_study_progress", ["local_date"])


def downgrade() -> None:
    op.drop_index("ix_daily_study_progress_local_date", table_name="daily_study_progress")
    op.drop_index("ix_daily_study_progress_student_id", table_name="daily_study_progress")
    op.drop_table("daily_study_progress")
    op.drop_index("ix_daily_study_goal_student_id", table_name="daily_study_goal")
    op.drop_table("daily_study_goal")
    op.drop_column("study_session", "mentor_seconds")
    op.drop_column("study_session", "reading_seconds")
