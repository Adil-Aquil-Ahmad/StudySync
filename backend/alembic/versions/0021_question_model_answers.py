"""store a model answer and marking points per question

Marking accuracy depends on it: measured on a local 3B model, grading without a
reference answer could not separate a correct answer from a wrong one.

Revision ID: 0021
Revises: 0020
Create Date: 2026-11-02

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: Union[str, None] = "0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Nullable throughout: papers imported from a PDF have no model answer, and
    # papers generated before this migration keep working without one.
    op.add_column("past_paper_question", sa.Column("expected_answer", sa.Text(), nullable=True))
    op.add_column("past_paper_question", sa.Column("marking_points", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("past_paper_question", "marking_points")
    op.drop_column("past_paper_question", "expected_answer")
