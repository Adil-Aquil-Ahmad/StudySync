"""answer sheet submissions and diagram-expecting questions

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-02

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: Union[str, None] = "0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "past_paper_question",
        sa.Column("expects_diagram", sa.Boolean(), nullable=False, server_default="false"),
    )

    op.create_table(
        "paper_submission",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("paper_id", sa.Integer(), sa.ForeignKey("question_paper.id"), nullable=False),
        sa.Column("student_id", sa.Integer(), sa.ForeignKey("student.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_paper_submission_paper_id", "paper_submission", ["paper_id"])
    op.create_index("ix_paper_submission_student_id", "paper_submission", ["student_id"])

    op.create_table(
        "paper_submission_image",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "submission_id", sa.Integer(),
            sa.ForeignKey("paper_submission.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("file_path", sa.String(length=500), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("page_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_paper_submission_image_submission_id", "paper_submission_image", ["submission_id"])


def downgrade() -> None:
    op.drop_index("ix_paper_submission_image_submission_id", table_name="paper_submission_image")
    op.drop_table("paper_submission_image")
    op.drop_index("ix_paper_submission_student_id", table_name="paper_submission")
    op.drop_index("ix_paper_submission_paper_id", table_name="paper_submission")
    op.drop_table("paper_submission")
    op.drop_column("past_paper_question", "expects_diagram")
