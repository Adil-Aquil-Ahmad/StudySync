"""mark answer sheets, and link papers to the chapters they examine

Revision ID: 0020
Revises: 0019
Create Date: 2026-11-02

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: Union[str, None] = "0019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    for column in (
        sa.Column("score_percent", sa.Float(), nullable=True),
        sa.Column("awarded_marks", sa.Float(), nullable=True),
        sa.Column("total_marks", sa.Float(), nullable=True),
        sa.Column("marked_by", sa.String(length=10), nullable=True),
        sa.Column("marked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("feedback", sa.Text(), nullable=True),
    ):
        op.add_column("paper_submission", column)

    op.create_table(
        "paper_question_mark",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "submission_id", sa.Integer(),
            sa.ForeignKey("paper_submission.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("question_id", sa.Integer(), sa.ForeignKey("past_paper_question.id"), nullable=False),
        sa.Column("awarded_marks", sa.Float(), nullable=False, server_default="0"),
        sa.Column("max_marks", sa.Float(), nullable=False, server_default="0"),
        sa.Column("comment", sa.Text(), nullable=True),
    )
    op.create_index("ix_paper_question_mark_submission_id", "paper_question_mark", ["submission_id"])

    op.create_table(
        "question_paper_topic",
        sa.Column(
            "paper_id", sa.Integer(),
            sa.ForeignKey("question_paper.id", ondelete="CASCADE"), primary_key=True,
        ),
        sa.Column(
            "topic_id", sa.Integer(),
            sa.ForeignKey("syllabus_topic.id", ondelete="CASCADE"), primary_key=True,
        ),
    )


def downgrade() -> None:
    op.drop_table("question_paper_topic")
    op.drop_index("ix_paper_question_mark_submission_id", table_name="paper_question_mark")
    op.drop_table("paper_question_mark")
    for name in ("feedback", "marked_at", "marked_by", "total_marks", "awarded_marks", "score_percent"):
        op.drop_column("paper_submission", name)
