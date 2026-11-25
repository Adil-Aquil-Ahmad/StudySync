"""count time spent solving question papers

Revision ID: 0019
Revises: 0018
Create Date: 2026-11-02

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: Union[str, None] = "0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("study_session", sa.Column("paper_seconds", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("study_session_event", sa.Column("paper_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_session_event_paper", "study_session_event", "question_paper", ["paper_id"], ["id"]
    )
    op.create_index("ix_study_session_event_paper_id", "study_session_event", ["paper_id"])


def downgrade() -> None:
    op.drop_index("ix_study_session_event_paper_id", table_name="study_session_event")
    op.drop_constraint("fk_session_event_paper", "study_session_event", type_="foreignkey")
    op.drop_column("study_session_event", "paper_id")
    op.drop_column("study_session", "paper_seconds")
